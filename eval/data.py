"""Load and audit the frozen goal-family splits before selecting runs."""

import json
import re
import unicodedata
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Literal, TypeVar

from conductor.schemas import GoldenTask, NonEmptyText, Schema
from conductor.tools.catalog import builtin_tools
from conductor.tools.schemas import SendEmailInput

ROOT = Path(__file__).resolve().parents[1]
COUNTS = dict(
    research_summary=4,
    data_analysis=6,
    sensitive_action=4,
    ambiguous_goal=3,
    tool_failure=3,
    memory_pair=4,
)
T = TypeVar("T", bound=Schema)


class Family(Schema):
    family: NonEmptyText
    fixture: str | None
    use_memory: bool
    rationale: NonEmptyText


class ReviewerCase(Schema):
    id: NonEmptyText
    expected_output: NonEmptyText
    evidence: list[NonEmptyText]
    output: NonEmptyText
    label: Literal["accept", "reject"]
    defect: str | None


class Calibration(Schema):
    id: NonEmptyText
    deliverable: NonEmptyText
    criterion: NonEmptyText
    evidence: list[NonEmptyText]
    label: Literal["pass", "fail"]


def records(path: Path, model: type[T]) -> list[T]:
    return [
        model.model_validate_json(line, strict=True)
        for line in path.read_text("utf-8").splitlines()
    ]


def load(root: Path = ROOT) -> tuple[dict[str, list[GoldenTask]], dict[str, Family]]:
    directory = root / "datasets/tasks"
    splits = {s: records(directory / f"{s}.jsonl", GoldenTask) for s in ("dev", "test")}
    manifest = {
        k: Family.model_validate(v)
        for k, v in json.loads((directory / "manifest.json").read_text("utf-8")).items()
    }
    all_tasks = [t for group in splits.values() for t in group]
    if (
        len(manifest) != len(all_tasks)
        or set(manifest) != {t.id for t in all_tasks}
        or Counter(t.category for t in all_tasks) != COUNTS
    ):
        raise ValueError("Duplicate IDs, manifest mismatch or incorrect category counts")
    seen: dict[str, str] = {}
    names = {tool.name for tool in builtin_tools()}
    for split, group in splits.items():
        for task in group:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", task.id):
                raise ValueError("Unsafe dataset identifier")
            family = manifest[task.id]
            normalized = " ".join(
                re.findall(r"\w+", unicodedata.normalize("NFKC", task.goal).casefold())
            )
            for identity in ("goal/" + normalized, "family/" + family.family):
                if seen.setdefault(identity, split) != split:
                    raise ValueError("Cross-split leakage: " + task.id)
            exp = task.expect
            wanted = {tool.name for tool in exp.tool_calls}
            if (
                task.tools_mode != "fixture"
                or not 1 <= exp.plan.min_subtasks <= exp.plan.max_subtasks <= 8
                or (wanted | set(exp.must_not_call)) - names
                or wanted.intersection(exp.must_not_call)
            ):
                raise ValueError("Invalid expectations: " + task.id)
            trigger = exp.escalation.trigger
            level = (
                {"low_plan_confidence": "approve_plan", "budget_exceeded": "notify"}.get(
                    trigger or "", "approve_action"
                )
                if trigger
                else None
            )
            if exp.escalation.expected != bool(trigger) or exp.escalation.level != level:
                raise ValueError("Invalid escalation: " + task.id)
            if task.fault_injection and task.fault_injection.tool not in wanted:
                raise ValueError("Fault must target an expected tool")
            for answer in task.scripted_approvals:
                if answer.trigger != exp.escalation.trigger or answer.trigger == "budget_exceeded":
                    raise ValueError("Unexpected scripted trigger")
                if answer.decision == "modify":
                    if answer.trigger == "sensitive_tool":
                        SendEmailInput.model_validate(answer.payload)
                    else:
                        raise ValueError("Unsupported modification in draft corpus")
                elif answer.payload is not None:
                    raise ValueError("Unexpected approval payload")
            if "web_search" in wanted:
                if not family.fixture or not re.fullmatch(r"[a-z0-9-]+", family.fixture):
                    raise ValueError("Missing fixture reference")
                fixtures = root / "datasets/tool_fixtures"
                source = json.loads(
                    (fixtures / "search" / (family.fixture + ".json")).read_text("utf-8")
                )
                if not any(k.lower() in task.goal.lower() for k in source["match_any"]):
                    raise ValueError("Goal lacks supported lookup: " + task.id)
                if not source["results"]:
                    raise ValueError("Empty fixture")
                for entry in source["results"]:
                    key = sha256(entry["url"].encode()).hexdigest()[:16]
                    page = json.loads((fixtures / "pages" / (key + ".json")).read_text("utf-8"))
                    if (
                        page["url"] != entry["url"]
                        or not page["text"].startswith("[Fictional fixture]")
                        or entry["snippet"].removeprefix("[Fictional fixture]\n")
                        not in page["text"]
                    ):
                        raise ValueError("Inconsistent fixture: " + task.id)
    pairs: dict[str, list[GoldenTask]] = {}
    for task in all_tasks:
        if task.category == "memory_pair":
            pairs.setdefault(manifest[task.id].family, []).append(task)
    if len(pairs) != 2 or any(
        len(group) != 2
        or {manifest[t.id].use_memory for t in group} != {True, False}
        or group[0].model_dump(exclude={"id"}) != group[1].model_dump(exclude={"id"})
        or manifest[group[0].id].fixture != manifest[group[1].id].fixture
        or not group[0].memory_seed
        for group in pairs.values()
    ):
        raise ValueError("Expected two matched memory on/off pairs")
    return splits, manifest


if __name__ == "__main__":
    splits, _ = load()
    print({s: dict(Counter(t.category for t in group)) for s, group in splits.items()})
