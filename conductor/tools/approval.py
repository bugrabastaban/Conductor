"""Authorization for sensitive calls, resolved from trusted application state."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, JsonValue, ValidationError

from conductor.schemas import (
    Approval,
    ApprovalDecision,
    ApprovalLevel,
    ApprovalStatus,
    ApprovalTrigger,
    Plan,
)


def plan_declares_tool(plan: Plan | None, subtask_id: str | None, tool: str) -> bool:
    if plan is None:
        return False
    return any(
        sub.id == subtask_id and f"tool:{tool}" in {entry.strip() for entry in sub.inputs}
        for sub in plan.subtasks
    )


@dataclass(frozen=True)
class ApprovalKey:
    task_id: str
    subtask_id: str
    tool: str
    arguments_hash: str
    occurrence: str | None = None
    approval_id: str | None = None


class ApprovalRequired(Exception):
    def __init__(self, key: ApprovalKey, arguments: dict[str, JsonValue]) -> None:
        super().__init__("A recorded approval is required for this tool call.")
        self.key = key
        self.arguments = arguments


class ApprovalSource(Protocol):
    def for_subtask(self, task_id: str, subtask_id: str) -> Iterable[Approval]: ...


def arguments_hash(arguments: BaseModel) -> str:
    canonical = json.dumps(
        arguments.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def approved_call(
    source: ApprovalSource | None, key: ApprovalKey, input_schema: type[BaseModel]
) -> str | None:
    if source is None or not key.approval_id or not key.occurrence:
        return None
    for record in source.for_subtask(key.task_id, key.subtask_id):
        if (
            record.task_id != key.task_id
            or record.subtask_id != key.subtask_id
            or record.status != ApprovalStatus.RESOLVED
            or record.resolved_at is None
            or record.trigger != ApprovalTrigger.SENSITIVE_TOOL
            or record.level != ApprovalLevel.APPROVE_ACTION
            or record.decision not in (ApprovalDecision.APPROVE, ApprovalDecision.MODIFY)
        ):
            continue
        proposal = record.proposed_action
        if not isinstance(proposal, dict) or proposal.get("tool") != key.tool:
            continue
        if record.id != key.approval_id or proposal.get("occurrence") != key.occurrence:
            continue
        try:
            proposed = input_schema.model_validate(proposal.get("arguments"))
            authorized = (
                input_schema.model_validate(record.payload)
                if record.decision == ApprovalDecision.MODIFY
                else proposed
            )
            if arguments_hash(authorized) == key.arguments_hash:
                return record.id
        except (ValidationError, ValueError, TypeError):
            continue
    return None
