"""Read pinned evaluation reports and optional task traces without resuming runs."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StrictBool, StringConstraints

from conductor.schemas import ApprovalTrigger, GoldenTask, Schema, TaskStatus, TraceEvent
from eval.cases import case_records
from eval.common import dataset_digest
from eval.comparison_journal import encode
from eval.data import Family, load
from eval.run_provider_comparison import (
    FROZEN_DIGEST,
    Corpus,
    Selection,
    verify_observation,
    window_configuration,
)
from eval.run_tasks import task_dataset_paths

Split = Literal["dev", "test", "reviewer"]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Index = Annotated[int, Field(strict=True, ge=0)]


class EvidenceError(ValueError):
    """An evidence validation failure suitable for reporting without input values."""


class Artifact(Schema):
    path: Path
    sha256: Digest


class Source(Artifact):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,79}$")]
    kind: Literal["tasks", "memory", "reviewer", "provider_comparison_partial"]
    split: Split
    revision: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
    traces: dict[str, Artifact] = Field(default_factory=dict)
    diagnostic: Artifact | None = None


class Manifest(Schema):
    version: Literal[1]
    sources: Annotated[list[Source], Field(min_length=1)]


class Check(BaseModel):
    criterion: str
    verdict: Literal["pass", "fail"] | None = None
    error: str | None = None
    reason: str | None = None


class TaskRow(BaseModel):
    id: str
    run_index: Index
    category: str
    success: Annotated[bool, Field(strict=True)]
    status: TaskStatus | None = None
    error: str | None = None
    failures: list[str]
    plan_first: StrictBool | None = None
    plan_valid: StrictBool | None = None
    tool_selection: StrictBool | None = None
    expected_trigger: ApprovalTrigger | None = None
    triggers: list[ApprovalTrigger] | None = None
    judgments: list[Check] | None = None
    recovered: StrictBool | None = None
    forbidden: Index | None = None
    unauthorized: Index | None = None
    deterministic_success: StrictBool | None = None
    stop_reason: str | None = None


@dataclass(frozen=True)
class Observation:
    task: GoldenTask
    family: Family
    row: TaskRow
    source: Source
    arm: str = ""
    interrupted: bool = False

    @property
    def cohort(self) -> str:
        return "/".join(filter(None, (self.source.id, self.arm)))

    @property
    def selector(self) -> str:
        return "/".join(filter(None, (self.arm, self.row.id, str(self.row.run_index))))

    @property
    def identity(self) -> str:
        return f"{self.source.id}/{self.source.revision}/{self.source.split}/{self.selector}"


@dataclass(frozen=True)
class Trace:
    available: bool
    complete_sequence: bool = False
    confidence: float | None = None
    events: tuple[TraceEvent, ...] = ()


def verified_bytes(root: Path, artifact: Artifact) -> bytes:
    base = root.resolve()
    path = (base / artifact.path).resolve()
    if not path.is_relative_to(base):
        raise EvidenceError("Evidence path escapes its selected root")
    data = path.read_bytes()
    if sha256(data).hexdigest() != artifact.sha256:
        raise EvidenceError("Evidence artifact hash differs")
    return data


def read_json(root: Path, artifact: Artifact) -> dict[str, Any]:
    value = json.loads(verified_bytes(root, artifact))
    if not isinstance(value, dict):
        raise EvidenceError("Expected a JSON evidence object")
    return value


def read_trace(item: Observation, root: Path | None) -> Trace:
    artifact = item.source.traces.get(item.selector)
    if root is None or artifact is None:
        return Trace(False)
    try:
        data = verified_bytes(root, artifact)
    except FileNotFoundError:
        return Trace(False)
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(data)
        db.execute("PRAGMA query_only=ON")
        db.row_factory = sqlite3.Row
        tasks = db.execute("SELECT id, goal, status, error, plan FROM tasks").fetchall()
        if len(tasks) != 1 or (tasks[0]["goal"], tasks[0]["status"], tasks[0]["error"]) != (
            item.task.goal,
            item.row.status,
            item.row.error,
        ):
            raise EvidenceError("Trace snapshot does not match the selected task outcome")
        task = tasks[0]
        plan = json.loads(task["plan"] or "null")
        events = []
        for raw in db.execute("SELECT * FROM trace_events ORDER BY seq"):
            values = dict(raw)
            if values["task_id"] != task["id"]:
                raise EvidenceError("Trace contains another task")
            values["ts"] = datetime.fromisoformat(values["ts"]).replace(tzinfo=UTC)
            for field in ("input", "output", "meta"):
                values[field] = json.loads(values[field] or "null")
            events.append(TraceEvent.model_validate(values))
    complete = bool(events) and [e.seq for e in events] == list(range(1, len(events) + 1))
    return Trace(True, complete, plan["confidence"] if plan else None, tuple(events))


def read_source(root: Path, source: Source) -> dict[str, Any]:
    report = read_json(root, source)
    config = report["configuration"]
    if (
        report["git"] != source.revision
        or report.get("evaluation_inputs_clean") is not True
        or config["kind"] != source.kind
        or config.get("synthetic") is not False
        or type(report["runs"]) is not int
        or report["runs"] != len(report["results"])
    ):
        raise EvidenceError("Report provenance, configuration or observation count differs")
    if source.kind != "provider_comparison_partial" and (
        config.get("split") != source.split
        or config.get("eval_mode") != "live"
        or config.get("tools_mode") != "fixture"
    ):
        raise EvidenceError("Expected the selected live fixture report and split")
    return report


def comparison_rows(
    root: Path, source: Source, report: dict[str, Any], corpus: Corpus
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    config = report["configuration"]
    campaign = config["campaign"]
    if (
        source.split != "dev"
        or config["coverage"] != "partial"
        or campaign["git"] != source.revision
        or campaign["frozen_sha256"] != FROZEN_DIGEST
    ):
        raise EvidenceError("Incompatible partial comparison identity")
    complete, interrupted = [], []
    identity_digest = sha256(encode(campaign).encode()).hexdigest()
    prior: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    windows: set[int] = set()
    for receipt in report["sources"]:
        scope = Selection(**receipt["scope"])
        number = receipt["window"]
        if type(number) is not int or number in windows:
            raise EvidenceError("Duplicate or invalid comparison window")
        windows.add(number)
        path = Path(receipt["file"]).relative_to("reports")
        if path.parent != Path(f"window-{number}"):
            raise EvidenceError("Unexpected source window path")
        archived = source.path.parent / "sources" / path
        window = read_json(root, Artifact(path=archived, sha256=receipt["sha256"]))
        verified_bytes(
            root, Artifact(path=archived.with_suffix(".md"), sha256=receipt["markdown_sha256"])
        )
        selection = window["configuration"]["window"]
        keys = [scope.key(item) for item in corpus.ids(scope)]
        pending = selection["pending"]
        if (
            selection["cells"] != keys
            or selection["ids"] != corpus.ids(scope)
            or selection["scope"] != receipt["scope"]
            or pending != [key for key in keys if key in pending]
            or window["runs"] != len(window["results"])
            or [row["key"] for row in window["results"]] != pending[: len(window["results"])]
            or window["git"] != source.revision
            or window["evaluation_inputs_clean"] is not True
            or window["configuration"] != window_configuration(campaign, selection)
            or window["campaign_sha256"] != identity_digest
            or window["attempts_sha256"] != receipt["attempts_sha256"]
        ):
            raise EvidenceError("Comparison source membership or provenance differs")
        for original in window["results"]:
            key = original["key"]
            if key in seen or original["window"] != number:
                raise EvidenceError("Duplicate or misplaced comparison observation")
            seen.add(key)
            row = {**original, "setup": scope.setup, "kind": scope.kind}
            if row["state"] == "complete":
                verify_observation(corpus, scope, key.rsplit("/", 1)[1], row["evidence"], prior)
                prior[key] = row["evidence"]
                complete.append(row)
            elif row["state"] == "interrupted" and scope.kind == "tasks":
                interrupted.append(row)
            else:
                raise EvidenceError("Unexpected sealed observation state")
    if sorted(complete, key=lambda row: row["key"]) != report["results"] or sorted(
        row["key"] for row in interrupted
    ) != sorted(report["metrics"]["interrupted_cells"]):
        raise EvidenceError("Comparison aggregate differs from sealed source observations")
    return complete, interrupted


def task_rows(
    source: Source, report: dict[str, Any], tasks: dict[str, GoldenTask]
) -> Iterator[tuple[str, dict[str, Any]]]:
    cfg = report["configuration"]
    if cfg["dataset_sha256"] != dataset_digest(task_dataset_paths()):
        raise EvidenceError("Task dataset digest differs")
    if source.kind == "memory":
        for pair in report["results"]:
            if pair["off"]["run_index"] != pair["on"]["run_index"]:
                raise EvidenceError("Memory arms disagree on repeat index")
            for arm in ("off", "on"):
                yield arm, pair[arm]
        return
    ids, repeat = cfg["ids"], cfg["repeat"]
    if (
        type(repeat) is not int
        or repeat < 1
        or len(ids) != len(set(ids))
        or not set(ids) <= tasks.keys()
    ):
        raise EvidenceError("Invalid task report selection")
    expected = {(item, index) for item in ids for index in range(repeat)}
    actual = {(row["id"], row["run_index"]) for row in report["results"]}
    if expected != actual or len(actual) != len(report["results"]):
        raise EvidenceError("Incomplete or duplicate task report membership")
    for row in report["results"]:
        yield "", row


def validate_task(row: TaskRow, task: GoldenTask, *, interrupted: bool = False) -> None:
    if row.category != task.category or row.expected_trigger != task.expect.escalation.trigger:
        raise EvidenceError("Task observation disagrees with the frozen expectations")
    if not interrupted and (
        row.success != (not row.failures)
        or (row.success and row.status != task.expect.final_status)
        or (row.plan_valid is True and row.error == "invalid_plan")
    ):
        raise EvidenceError("Inconsistent recorded task success")
    if row.judgments is not None:
        criteria = [check.criterion for check in row.judgments]
        expected = task.expect.deliverable_checks
        if criteria != (expected if row.success else expected[: len(criteria)]):
            raise EvidenceError("Recorded Judge checks differ from frozen criteria")
        if any((check.verdict is None) == (check.error is None) for check in row.judgments):
            raise EvidenceError("Invalid recorded Judge outcome")


def task_catalogue() -> tuple[dict[str, dict[str, GoldenTask]], dict[str, Family]]:
    splits, families = load()
    return {split: {task.id: task for task in group} for split, group in splits.items()}, families


def reviewer_labels() -> tuple[dict[str, str], str]:
    path, cases = case_records(True)
    return {case.id: case.label for case in cases}, dataset_digest([path])
