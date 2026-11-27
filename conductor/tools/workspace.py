"""Bounded UTF-8 operations confined to a workspace."""

import ctypes
import errno
import os
import stat
import sys
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from itertools import count
from pathlib import Path, PureWindowsPath

from conductor.tools.schemas import ToolFailure

MAX_FILE_BYTES = 100_000
REPARSE_POINT = 0x400
DIRECTORY_ATTRIBUTE = 0x10
TEMP_PREFIX = ".conductor-write-"
WINDOWS_DEVICES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"{prefix}{n}" for prefix in ("com", "lpt") for n in "0123456789¹²³"),
}


def _components(relative: str) -> list[str]:
    path = relative.replace("\\", "/")
    components = path.split("/")
    if path.startswith("/") or PureWindowsPath(path).drive:
        raise ToolFailure("invalid_path", "Path must be relative to the workspace.")
    result = [part for part in components if part and part != "."]
    if not result or any(
        part == ".."
        or part.endswith((" ", "."))
        or part.casefold().startswith(TEMP_PREFIX)
        or PureWindowsPath(part).is_reserved()
        or part.split(".", 1)[0].rstrip(" ").casefold() in WINDOWS_DEVICES
        or any(ord(char) < 32 or char in ':<>"|?*' for char in part)
        for part in result
    ):
        raise ToolFailure("invalid_path", "Path contains a forbidden component.")
    return result


def _linked(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & REPARSE_POINT
    )


def _regular(info: os.stat_result) -> None:
    if _linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ToolFailure("invalid_path", "Workspace files must be regular and unlinked.")


if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes

    class _Attributes(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("tag", wintypes.DWORD)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _create_file = _kernel.CreateFileW
    _create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _create_file.restype = wintypes.HANDLE
    _file_info = _kernel.GetFileInformationByHandleEx
    _file_info.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _file_info.restype = wintypes.BOOL
    _close_handle = _kernel.CloseHandle
    _close_handle.argtypes = [wintypes.HANDLE]
    _close_handle.restype = wintypes.BOOL
    _final_path = _kernel.GetFinalPathNameByHandleW
    _final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    _final_path.restype = wintypes.DWORD
    _invalid_handle = ctypes.c_void_p(-1).value

    def _windows_handle(path: Path, *, directory: bool) -> int:
        # Deny delete sharing while the handle is open. Inspect a reparse point itself.
        # Attribute-only access does not participate in Windows sharing checks.
        access = 0x81 if directory else 0x80000000
        flags = 0x00200000 | 0x02000000
        raw = _create_file(str(path), access, 0x1 | 0x2, None, 3, flags, None)
        if raw == _invalid_handle or raw is None:
            raise ctypes.WinError(ctypes.get_last_error())
        handle = int(raw)
        try:
            info = _Attributes()
            if not _file_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if (
                info.attributes & REPARSE_POINT
                or bool(info.attributes & DIRECTORY_ATTRIBUTE) != directory
            ):
                raise ToolFailure(
                    "invalid_path", "Workspace paths cannot use links or reparse points."
                )
        except BaseException:
            _close_handle(handle)
            raise
        return handle

    def _verify_windows_name(handle: int, expected: Path) -> None:
        buffer = ctypes.create_unicode_buffer(32_768)
        length = _final_path(handle, buffer, len(buffer), 0)
        if not length or length >= len(buffer):
            raise ToolFailure("workspace_io", "Could not verify the workspace directory handle.")
        actual = buffer.value
        if actual.startswith("\\\\?\\UNC\\"):
            actual = "\\\\" + actual[8:]
        elif actual.startswith("\\\\?\\"):
            actual = actual[4:]
        if os.path.normcase(actual) != os.path.normcase(str(expected)):
            raise ToolFailure(
                "invalid_path", "Workspace directory does not match its configured path."
            )

    @contextmanager
    def _windows_parents(root: Path, parts: list[str], create: bool) -> Iterator[Path]:
        current = root.parent
        with ExitStack() as stack:
            anchor = _windows_handle(current, directory=True)
            stack.callback(_close_handle, anchor)
            _verify_windows_name(anchor, current)
            for component in [root.name, *parts]:
                current /= component
                try:
                    handle = _windows_handle(current, directory=True)
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        current.mkdir()
                    except FileExistsError:
                        pass
                    handle = _windows_handle(current, directory=True)
                stack.callback(_close_handle, handle)
                _verify_windows_name(handle, current)
            yield current

    def _windows_reader(path: Path) -> int:
        handle = _windows_handle(path, directory=False)
        try:
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            _close_handle(handle)
            raise


@contextmanager
def _posix_parents(root: Path, parts: list[str], create: bool) -> Iterator[int]:
    flags = os.O_RDONLY | int(getattr(os, "O_DIRECTORY")) | int(getattr(os, "O_NOFOLLOW"))
    with ExitStack() as stack:
        parent = os.open(root.anchor, flags)
        stack.callback(os.close, parent)
        for index, component in enumerate([*root.parts[1:], *parts]):
            try:
                directory = os.open(component, flags, dir_fd=parent)
            except FileNotFoundError:
                if not create or index < len(root.parts) - 2:
                    raise
                try:
                    os.mkdir(component, dir_fd=parent)
                except FileExistsError:
                    pass
                directory = os.open(component, flags, dir_fd=parent)
            stack.callback(os.close, directory)
            parent = directory
        yield parent


@contextmanager
def _parents(root: Path, parts: list[str], create: bool) -> Iterator[Path | int]:
    if sys.platform == "win32":
        with _windows_parents(root, parts, create) as path:
            yield path
    elif sys.platform.startswith("linux"):
        with _posix_parents(root, parts, create) as descriptor:
            yield descriptor
    else:
        raise ToolFailure("unsupported_platform", "Workspace access requires Linux or Windows.")


def _stat(parent: Path | int, leaf: str) -> os.stat_result:
    if sys.platform == "win32" and isinstance(parent, Path):
        # lstat can resolve non-name-surrogate reparse points on Windows.
        fd = _windows_reader(parent / leaf)
        try:
            return os.fstat(fd)
        finally:
            os.close(fd)
    assert isinstance(parent, int)
    return os.stat(leaf, dir_fd=parent, follow_symlinks=False)


def _verify_parent(root: Path, parts: list[str], parent: Path | int) -> None:
    if isinstance(parent, int):
        # Preserve the pinned descriptor, but detect a path moved since it was opened.
        try:
            with _posix_parents(root, parts, False) as current:
                if os.path.samestat(os.fstat(current), os.fstat(parent)):
                    return
        except OSError:
            pass
        raise ToolFailure("invalid_path", "Workspace directory changed during the operation.")


def _file_failure(error: OSError) -> ToolFailure:
    if isinstance(error, FileNotFoundError):
        return ToolFailure("file_not_found", "Workspace file does not exist.")
    if error.errno in (errno.ELOOP, errno.ENOTDIR, errno.EISDIR):
        return ToolFailure("invalid_path", "Path contains a link or an invalid file type.")
    return ToolFailure("workspace_io", "Workspace operation failed.")


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = Path(os.path.abspath(root))
        if self.root == self.root.parent:
            raise ValueError("The workspace cannot be a filesystem root")
        self._staging_ids = count(1)

    def read(self, relative: str, check_deadline: Callable[[], None]) -> str:
        *parts, leaf = _components(relative)
        try:
            with _parents(self.root, parts, False) as parent:
                _regular(_stat(parent, leaf))
                check_deadline()
                _verify_parent(self.root, parts, parent)
                if sys.platform == "win32" and isinstance(parent, Path):
                    fd = _windows_reader(parent / leaf)
                else:
                    assert isinstance(parent, int)
                    flags = (
                        os.O_RDONLY
                        | int(getattr(os, "O_NOFOLLOW"))
                        | int(getattr(os, "O_NONBLOCK"))
                    )
                    fd = os.open(leaf, flags, dir_fd=parent)
                with os.fdopen(fd, "rb") as stream:
                    _regular(os.fstat(stream.fileno()))
                    _verify_parent(self.root, parts, parent)
                    content = stream.read(MAX_FILE_BYTES + 1)
                check_deadline()
                if len(content) > MAX_FILE_BYTES:
                    raise ToolFailure("file_too_large", "Workspace file exceeds 100 KB.")
                return content.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolFailure("invalid_encoding", "Workspace file must be UTF-8.") from None
        except OSError as error:
            raise _file_failure(error) from None

    def write(self, relative: str, content: str, check_deadline: Callable[[], None]) -> int:
        parts = _components(relative)
        if parts[0].casefold() == "outbox":
            raise ToolFailure("reserved_path", "Workspace outbox writes require the email tool.")
        return self._write(parts, content, check_deadline)

    @property
    def outbox_workspace(self) -> "Workspace":
        return self

    def _write_outbox(self, name: str, content: str, check_deadline: Callable[[], None]) -> str:
        parts = _components(name)
        if len(parts) != 1:
            raise ValueError("Expected a single outbox filename")
        try:
            self._write(["outbox", *parts], content, check_deadline, exclusive=True)
        except FileExistsError:
            if self.read(f"outbox/{parts[0]}", check_deadline) != content:
                raise ToolFailure(
                    "outbox_conflict",
                    "Existing simulated artifact differs from the approved content.",
                ) from None
        return f"outbox/{parts[0]}"

    def _write(
        self,
        components: list[str],
        content: str,
        check_deadline: Callable[[], None],
        *,
        exclusive: bool = False,
    ) -> int:
        try:
            data = content.encode("utf-8")
        except UnicodeEncodeError:
            raise ToolFailure("invalid_encoding", "Workspace content must be UTF-8.") from None
        if len(data) > MAX_FILE_BYTES:
            raise ToolFailure("file_too_large", "Workspace content exceeds 100 KB.")
        *parts, leaf = components
        try:
            with _parents(self.root, parts, True) as parent:
                self._check_overwrite(parent, leaf)
                check_deadline()
                _verify_parent(self.root, parts, parent)
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                for _ in range(64):
                    stage = f"{TEMP_PREFIX}{next(self._staging_ids)}"
                    source: str | Path = parent / stage if isinstance(parent, Path) else stage
                    directory = parent if isinstance(parent, int) else None
                    try:
                        fd = os.open(source, flags, 0o600, dir_fd=directory)
                    except FileExistsError:
                        continue
                    break
                else:
                    raise ToolFailure(
                        "workspace_io", "Could not allocate a workspace staging file."
                    )
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        if exclusive:
                            stream.flush()
                            os.fsync(stream.fileno())
                    self._check_overwrite(parent, leaf)
                    check_deadline()
                    _verify_parent(self.root, parts, parent)
                    destination: str | Path = parent / leaf if isinstance(parent, Path) else leaf
                    if exclusive and isinstance(parent, int):
                        # Linux renameat2 publishes atomically without replacing any existing entry.
                        rename = ctypes.CDLL(None, use_errno=True).renameat2
                        if rename(parent, os.fsencode(source), parent, os.fsencode(destination), 1):
                            err = ctypes.get_errno()
                            raise OSError(err, os.strerror(err))
                        os.fsync(parent)
                    elif exclusive:
                        os.rename(source, destination)  # Windows refuses an existing destination.
                    else:
                        os.replace(source, destination, src_dir_fd=directory, dst_dir_fd=directory)
                finally:
                    try:
                        os.unlink(source, dir_fd=directory)
                    except FileNotFoundError:
                        pass
            return len(data)
        except FileExistsError:
            if exclusive:
                raise
            raise ToolFailure("workspace_io", "Destination already exists.") from None
        except OSError as error:
            raise _file_failure(error) from None

    @staticmethod
    def _check_overwrite(parent: Path | int, leaf: str) -> None:
        try:
            info = _stat(parent, leaf)
        except FileNotFoundError:
            return
        _regular(info)
