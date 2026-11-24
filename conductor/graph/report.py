"""Apply the task deadline and public-report privacy rules before workspace commits."""

from collections.abc import Callable
from pathlib import Path

from conductor.tools.workspace import Workspace
from conductor.trace.redaction import EMAIL


class TaskWorkspace(Workspace):
    def __init__(self, root: Path, check: Callable[[], None]) -> None:
        super().__init__(root)
        self.check = check

    def write(self, relative: str, content: str, check_deadline: Callable[[], None]) -> int:
        def check() -> None:
            self.check()
            check_deadline()

        if Path(relative).as_posix().casefold() == "report.md" and content.strip():
            content = EMAIL.sub(lambda m: f"{m[1] or ''}***@{m[2]}", content)
            content = (
                content.rstrip()
                + "\n\n<!-- Conductor prompt versions: supervisor, researcher, analyst, writer: v1 -->\n"
            )
        return super().write(relative, content, check)
