import os
import subprocess
import sys

import pytest

from conductor.tools.calculator import calculate
from conductor.tools.schemas import ToolFailure
from conductor.tools.workspace import Workspace
from conductor.trace.redaction import safe_trace


def check():
    return None


@pytest.mark.parametrize(
    "path",
    [
        "../outside",
        "d/../../outside",
        "d\\..\\secret",
        "C:\\outside",
        "C:outside",
        "\\\\host\\share\\file",
        "/outside",
        "a.txt:stream",
        "a/NUL.txt",
        "a/COM1 .txt",
        "a/leaf.",
        "a/leaf ",
        "a/CONIN$",
        ".conductor-write-1",
    ],
)
def test_cross_platform_workspace_path_traps(tmp_path, path):
    workspace = Workspace(tmp_path / "workspace")
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.write(path, "blocked", check)
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.read(path, check)
    assert not workspace.root.exists()


@pytest.mark.parametrize(
    "path", ["outbox/record.json", "OUTBOX\\entry.json", "./outbox/record.json"]
)
def test_generic_write_cannot_create_outbox_artifact(tmp_path, path):
    workspace = Workspace(tmp_path / "workspace")
    with pytest.raises(ToolFailure, match="reserved_path"):
        workspace.write(path, "fake", check)
    assert not workspace.root.exists()


def test_utf8_byte_limit_and_atomic_overwrite(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    assert workspace.write("report.md", "é" * 50_000, check) == 100_000
    assert workspace.read("report.md", check) == "é" * 50_000
    with pytest.raises(ToolFailure, match="file_too_large"):
        workspace.write("report.md", "é" * 50_001, check)
    assert workspace.read("report.md", check) == "é" * 50_000
    assert workspace.write("report.md", "new", check) == 3
    assert workspace.read("report.md", check) == "new"
    (workspace.root / "too-big").write_bytes(b"z" * 100_001)
    with pytest.raises(ToolFailure, match="file_too_large"):
        workspace.read("too-big", check)


def _directory_link(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        # NTFS directory junctions can be created without Developer Mode.
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
        )


@pytest.mark.parametrize("internal", [False, True])
def test_rejects_directory_link_or_junction(tmp_path, internal):
    root = tmp_path / "workspace"
    root.mkdir()
    target = (root if internal else tmp_path) / "target"
    target.mkdir()
    (target / "read.txt").write_text("original")
    _directory_link(root / "link", target)
    workspace = Workspace(root)
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.read("link/read.txt", check)
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.write("link/write.txt", "blocked", check)
    assert not (target / "write.txt").exists()


def test_hard_links_do_not_alias_external_files(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    original = tmp_path / "outside.txt"
    original.write_text("untouched")
    os.link(original, root / "alias.txt")
    workspace = Workspace(root)
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.read("alias.txt", check)
    with pytest.raises(ToolFailure, match="invalid_path"):
        workspace.write("alias.txt", "replacement", check)
    assert original.read_text() == "untouched"


def test_parent_replacement_during_operation(tmp_path):
    root = tmp_path / "workspace"
    original = root / "nested"
    original.mkdir(parents=True)
    moved = tmp_path / "moved"
    workspace = Workspace(root)
    triggered = False

    def replace_parent():
        nonlocal triggered
        if triggered:
            return
        triggered = True
        if sys.platform == "win32":
            with pytest.raises(PermissionError):
                original.rename(moved)
        else:
            original.rename(moved)
            original.symlink_to(moved, target_is_directory=True)

    if sys.platform == "win32":
        assert workspace.write("nested/report", "safe", replace_parent) == 4
        assert (original / "report").read_text() == "safe"
    else:
        with pytest.raises(ToolFailure, match="invalid_path"):
            workspace.write("nested/report", "blocked", replace_parent)
    assert triggered
    assert not (moved / "report").exists()


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("(2+3)*4-1", 19),
        ("2**4 % 7", 2),
        ("min(3, 5) + max((1, 4))", 7),
        ("round(2.54,1)+sum([1,2,3])", 8.5),
        ("-12 / +3", -4.0),
    ],
)
def test_allowed_calculator_arithmetic(expression, value):
    assert calculate(expression) == value


@pytest.mark.parametrize(
    ("expression", "error"),
    [
        ("1/0", "division_by_zero"),
        ("1%0", "division_by_zero"),
        ("2**10000000", "arithmetic_limit"),
        ("(2**1024)**1024", "arithmetic_limit"),
        ("1e999", "arithmetic_limit"),
        ("True", "invalid_expression"),
        ("object.method()", "invalid_expression"),
        ("open('file')", "invalid_expression"),
        ("sum([x for x in [1]])", "invalid_expression"),
        ("[1, 2][0]", "invalid_expression"),
        ("1 << 2", "invalid_expression"),
        ("(lambda: 1)()", "invalid_expression"),
    ],
)
def test_calculator_rejects_unapproved_or_unbounded_operations(expression, error):
    with pytest.raises(ToolFailure, match=error):
        calculate(expression)


def test_trace_masks_before_truncation():
    import json

    email = "team@example.com"
    key = "fixture-credential"
    body = "should never enter the trace"
    value = safe_trace({"content": email + " " + key + " " + "é" * 20_000, "body": body}, (key,))
    rendered = json.dumps(value)
    assert "t***@example.com" in rendered
    assert key not in rendered and email not in rendered and body not in rendered
    assert value["truncated"] is True
    assert len(rendered) <= 4_000
