"""Apply the task deadline and public-report privacy rules before workspace commits."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path

from conductor.agents import (
    RESEARCHER_PROMPT_VERSION,
    REVIEWER_REQUIREMENTS_VERSIONS,
    WRITER_PROMPT_VERSION,
)
from conductor.tools.schemas import ToolFailure
from conductor.tools.workspace import Workspace, _components
from conductor.trace.redaction import EMAIL


class TaskWorkspace(Workspace):
    def __init__(self, root: Path, check: Callable[[], None]) -> None:
        super().__init__(root)
        self.check = check
        self._receipt: ContextVar[str | None] = ContextVar("report_write_receipt", default=None)
        self._draft: ContextVar[str | None] = ContextVar("writer_draft", default=None)
        self._writer_version = ContextVar("writer_version", default=WRITER_PROMPT_VERSION)
        self._reviewer_version: ContextVar[str | None] = ContextVar(
            "reviewer_version", default=None
        )

    @contextmanager
    def attempt(
        self,
        subtask: str,
        number: int,
        *,
        human: bool = False,
        writer_version: str = WRITER_PROMPT_VERSION,
        reviewer_version: str | None = None,
    ) -> Iterator[None]:
        token = self._draft.set(f"drafts/{subtask}-{number}{'-human' if human else ''}.md")
        receipt = self._receipt.set(None)
        version = self._writer_version.set(writer_version)
        review_version = self._reviewer_version.set(reviewer_version)
        try:
            yield
        finally:
            self._reviewer_version.reset(review_version)
            self._writer_version.reset(version)
            self._receipt.reset(receipt)
            self._draft.reset(token)

    @property
    def report_receipt(self) -> str | None:
        return self._receipt.get()

    def _path(self, relative: str) -> str:
        parts = _components(relative)
        if parts[0].casefold() == "drafts" or any("~" in part for part in parts):
            raise ToolFailure("reserved_path", "Review drafts are private.")
        if parts[0].casefold() == "report.md" and relative != "report.md":
            raise ToolFailure("reserved_path", "Use the canonical report path.")
        return relative

    def read(self, relative: str, check_deadline: Callable[[], None]) -> str:
        path = self._path(relative)
        if path == "report.md" and (draft := self._draft.get()):
            try:
                return super().read(draft, check_deadline)
            except ToolFailure as error:
                if error.result.error != "file_not_found":
                    raise
        return super().read(path, check_deadline)

    @property
    def outbox_workspace(self) -> Workspace:
        return Workspace(self.root.parent)

    def _write_outbox(self, name: str, content: str, check_deadline: Callable[[], None]) -> str:
        self.check()
        return self.outbox_workspace._write_outbox(name, content, check_deadline)

    def candidate(self, subtask: str, number: int, expected: str, *, human: bool = False) -> str:
        data = super().read(f"drafts/{subtask}-{number}{'-human' if human else ''}.md", self.check)
        if not data.strip() or sha256(data.encode()).hexdigest() != expected:
            raise ToolFailure("report_unverified", "Report draft differs from its write receipt.")
        return data

    def publish(self, subtask: str, number: int, expected: str, *, human: bool = False) -> None:
        content = self.candidate(subtask, number, expected, human=human)
        super().write("report.md", content, self.check)
        if super().read("report.md", self.check) != content:
            raise ToolFailure(
                "report_unverified", "Published report differs from reviewed content."
            )

    def verified_report(self, expected: str) -> str:
        # Read the published report even from inside a Writer attempt with a private draft.
        content = super().read("report.md", self.check)
        if not content.strip() or sha256(content.encode()).hexdigest() != expected:
            raise ToolFailure("report_unverified", "Published report differs from its receipt.")
        return content

    def write(self, relative: str, content: str, check_deadline: Callable[[], None]) -> int:
        def check() -> None:
            self.check()
            check_deadline()

        path = self._path(relative)
        if path == "report.md":
            draft = self._draft.get()
            if draft is None or not content.strip():
                raise ToolFailure("invalid_report", "A non-empty report requires a Writer attempt.")
            path = draft
            content = report_content(
                content, self._writer_version.get(), self._reviewer_version.get()
            )
        written = super().write(path, content, check)
        if relative == "report.md":
            self._receipt.set(sha256(content.encode("utf-8")).hexdigest())
        return written


def report_content(
    content: str, writer_version: str = WRITER_PROMPT_VERSION, reviewer_version: str | None = None
) -> str:
    content = EMAIL.sub(lambda m: f"{m[1] or ''}***@{m[2]}", content)
    versions = (
        "supervisor, analyst, writer, reviewer: v1"
        if writer_version == "v1"
        else f"writer: {writer_version}; supervisor, analyst, reviewer: v1"
    )
    if writer_version == "v3":
        versions = (
            f"writer: v3; supervisor: v2; reviewer: {reviewer_version}; analyst: v1"
            if reviewer_version in REVIEWER_REQUIREMENTS_VERSIONS
            else "writer: v3; supervisor, reviewer: v2; analyst: v1"
        )
    return (
        content.rstrip()
        + f"\n\n<!-- Conductor prompt versions: researcher: {RESEARCHER_PROMPT_VERSION}; {versions} -->\n"
    )
