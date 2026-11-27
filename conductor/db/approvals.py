"""Durable human decisions and their minimal, redacted trace events."""

import hashlib
import json
from datetime import UTC
from typing import Literal

from pydantic import Field, JsonValue
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from conductor.agents import REVIEWER_REQUIREMENTS_VERSIONS
from conductor.agents.plan_validation import validate_plan
from conductor.db.models import ApprovalRow, TaskRow, TraceEventRow
from conductor.db.tasks import Tasks
from conductor.graph.report import report_content
from conductor.graph.state import State
from conductor.schemas import (
    Approval,
    ApprovalContext,
    ApprovalDecision,
    ApprovalStatus,
    ApprovalTrigger,
    Memory,
    Schema,
    TraceStatus,
    TraceType,
)
from conductor.tools.approval import plan_declares_tool
from conductor.tools.schemas import SendEmailInput
from conductor.tools.workspace import MAX_FILE_BYTES
from conductor.trace.redaction import safe_trace


class Resolution(Schema):
    decision: ApprovalDecision
    payload: JsonValue = None
    note: str | None = Field(default=None, max_length=2000)


class Intent(Schema):
    task_id: str
    subtask_id: str | None = None
    trigger: ApprovalTrigger
    occurrence: str
    proposal: JsonValue
    reasoning: str

    @property
    def id(self) -> str:
        identity = [self.task_id, self.subtask_id, self.trigger, self.occurrence]
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def snapshot(row: ApprovalRow) -> Approval:
    data = {k: getattr(row, k) for k in Approval.model_fields}
    for key in ("created_at", "resolved_at"):
        if data[key] and data[key].tzinfo is None:
            data[key] = data[key].replace(tzinfo=UTC)
    return Approval.model_validate(data)


class AlreadyResolved(Exception):
    pass


class Approvals:
    def __init__(self, tasks: Tasks, max_subtasks: int) -> None:
        self.tasks, self.max_subtasks = tasks, max_subtasks

    def get(self, key: str) -> Approval:
        with self.tasks.sessions() as session:
            row = session.get(ApprovalRow, key)
            if row is None:
                raise KeyError(key)
            return snapshot(row)

    def find(
        self, status: ApprovalStatus | None = None, task_id: str | None = None
    ) -> list[Approval]:
        query = select(ApprovalRow)
        if status:
            query = query.where(ApprovalRow.status == status)
        if task_id:
            query = query.where(ApprovalRow.task_id == task_id)
        with self.tasks.sessions() as session:
            return [
                snapshot(row)
                for row in session.scalars(query.order_by(ApprovalRow.created_at, ApprovalRow.id))
            ]

    def for_subtask(self, task_id: str, subtask_id: str) -> list[Approval]:
        return [
            record
            for record in self.find(ApprovalStatus.RESOLVED, task_id)
            if record.subtask_id == subtask_id
        ]

    def _event(
        self,
        session: Session,
        row: ApprovalRow,
        kind: Literal["approval_requested", "approval_resolved"],
    ) -> None:
        trace_type = TraceType(kind)
        status = TraceStatus.ESCALATED if row.status == "pending" else TraceStatus.OK
        parent = session.scalar(
            select(TraceEventRow.id)
            .where(TraceEventRow.task_id == row.task_id, TraceEventRow.type == "task_created")
            .order_by(TraceEventRow.seq)
            .limit(1)
        )
        self.tasks.trace.append(
            session,
            self.tasks.event(
                row.task_id,
                trace_type,
                row.trigger,
                status,
                parent_id=parent,
                meta={
                    "approval_id": row.id,
                    "subtask_id": row.subtask_id,
                    "level": row.level,
                    "decision": row.decision,
                },
            ),
            operation=f"approval:{row.id}:{kind}",
        )

    def create(
        self,
        session: Session,
        intent: Intent,
        context: ApprovalContext,
        related: list[Memory] | None = None,
    ) -> None:
        session.execute(select(TaskRow.id).where(TaskRow.id == intent.task_id).with_for_update())
        if session.get(ApprovalRow, intent.id) is not None:
            return
        if intent.trigger == ApprovalTrigger.SENSITIVE_TOOL and not self._sensitive_eligible(
            context, intent.subtask_id, intent.proposal
        ):
            raise ValueError("sensitive_action_out_of_scope")
        notify = intent.trigger == "budget_exceeded"
        now = self.tasks.clock.now()
        row = ApprovalRow(
            id=intent.id,
            task_id=intent.task_id,
            subtask_id=intent.subtask_id,
            level="notify"
            if notify
            else "approve_plan"
            if intent.trigger == "low_plan_confidence"
            else "approve_action",
            trigger=intent.trigger,
            status="resolved" if notify else "pending",
            created_at=now,
            resolved_at=now if notify else None,
            context=context.model_dump(mode="json"),
            proposed_action=intent.proposal,
            reasoning=intent.reasoning,
            related_memories=[m.model_dump(mode="json") for m in related or ()],
        )
        session.add(row)
        self._event(session, row, "approval_requested")
        if notify:
            self._event(session, row, "approval_resolved")

    @staticmethod
    def _sensitive_eligible(
        context: ApprovalContext, subtask_id: str | None, proposal: JsonValue
    ) -> bool:
        tool = proposal.get("tool") if isinstance(proposal, dict) else None
        return isinstance(tool, str) and plan_declares_tool(context.plan, subtask_id, tool)

    def materialize(self, state: State, elapsed: float, *, waiting: bool) -> None:
        key = state["task_id"]
        with self.tasks.sessions.begin() as session:
            row = session.get(TaskRow, key)
            assert row is not None
            for raw in state["intents"]:
                intent = Intent.model_validate(raw)
                subtask = (
                    next((s for s in state["plan"].subtasks if s.id == intent.subtask_id), None)
                    if state.get("plan")
                    else None
                )
                outcome = state.get("outcomes", {}).get(intent.subtask_id or "")
                extra: dict[str, JsonValue] = {}
                if intent.trigger == ApprovalTrigger.REPEATED_SUBTASK_FAILURE and outcome:
                    prior_attempts = {
                        record.attempt: record.evidence
                        # Each resumed work record includes the earlier calls for its attempt.
                        # Select the most complete record once, without duplicating gate evidence.
                        for work_key, record in sorted(
                            state.get("history", {}).items(),
                            key=lambda item: (
                                item[1].attempt,
                                item[1].result.tool_calls_used,
                                len(item[1].evidence),
                            ),
                        )
                        if work_key.startswith(f"{intent.subtask_id}:")
                        and work_key.endswith(":work")
                        and record.attempt < outcome.attempt
                    }
                    history = [entry for evidence in prior_attempts.values() for entry in evidence]
                    extra["prior_evidence"] = [
                        safe_trace({**entry, "input": None}) for entry in history[-12:]
                    ]
                if intent.trigger == ApprovalTrigger.LOW_REVIEW_SCORE:
                    extra["writer_prompt_version"] = state.get("writer_prompt_version", "v1")
                    if "reviewer_prompt_version" in state:
                        extra["reviewer_prompt_version"] = state["reviewer_prompt_version"]
                context = ApprovalContext(
                    goal=state["goal"],
                    plan=state.get("plan"),
                    completed_subtasks=[
                        {"id": k, "result": o.result.model_dump(mode="json")}
                        for k, o in state.get("outcomes", {}).items()
                        if o.status == "done"
                    ],
                    step={
                        "subtask_id": intent.subtask_id,
                        "occurrence": intent.occurrence,
                        "trigger": intent.trigger,
                        "subtask": subtask.model_dump(mode="json") if subtask else None,
                        "attempt": outcome.attempt if outcome else None,
                        "review": outcome.review.model_dump(mode="json")
                        if outcome and outcome.review
                        else None,
                        "evidence": [entry for entry in outcome.evidence] if outcome else [],
                        **extra,
                    },
                )
                self.create(
                    session,
                    intent,
                    context,
                    [m for m in state.get("memories", []) if isinstance(m, Memory)],
                )
            if waiting:
                pending = session.scalar(
                    select(ApprovalRow.id)
                    .where(ApprovalRow.task_id == key, ApprovalRow.status == "pending")
                    .limit(1)
                )
                row.duration_ms = elapsed
                status = "awaiting_approval" if pending else "queued"
                if row.status != status:
                    row.status = status
                    self.tasks.trace.status(session, key, status)

    def resolve(self, key: str, body: Resolution) -> Approval:
        with self.tasks.sessions.begin() as session:
            row = session.get(ApprovalRow, key)
            if row is None:
                raise KeyError(key)
            if row.status != "pending":
                raise AlreadyResolved
            if (
                row.trigger == ApprovalTrigger.SENSITIVE_TOOL
                and body.decision != ApprovalDecision.REJECT
                and not self._sensitive_eligible(
                    ApprovalContext.model_validate(row.context), row.subtask_id, row.proposed_action
                )
            ):
                raise ValueError("sensitive_action_out_of_scope")
            payload = body.payload
            if body.decision == "modify":
                if row.trigger == "low_plan_confidence":
                    plan = validate_plan(json.dumps(payload), max_subtasks=self.max_subtasks).plan
                    if plan is None:
                        raise ValueError
                    payload = plan.model_dump(mode="json")
                elif row.trigger == "sensitive_tool":
                    payload = SendEmailInput.model_validate(payload).model_dump(mode="json")
                    if len(json.dumps(payload, ensure_ascii=False).encode()) > MAX_FILE_BYTES:
                        raise ValueError
                elif (
                    not isinstance(payload, str)
                    or not payload.strip()
                    or len(payload.encode())
                    > (2000 if row.trigger == "repeated_subtask_failure" else MAX_FILE_BYTES)
                ):
                    raise ValueError
                elif row.trigger == "low_review_score" and isinstance(payload, str):
                    context = ApprovalContext.model_validate(row.context)
                    plan = context.plan
                    version = (
                        context.step.get("writer_prompt_version")
                        if isinstance(context.step, dict)
                        else None
                    )
                    writer_version = (
                        version if isinstance(version, str) and version in ("v2", "v3") else "v1"
                    )
                    reviewer_version = (
                        context.step.get("reviewer_prompt_version")
                        if isinstance(context.step, dict)
                        else None
                    )
                    if (
                        not isinstance(reviewer_version, str)
                        or reviewer_version not in REVIEWER_REQUIREMENTS_VERSIONS
                    ):
                        reviewer_version = None
                    if (
                        plan
                        and any(
                            sub.id == row.subtask_id and sub.specialist == "writer"
                            for sub in plan.subtasks
                        )
                        and len(report_content(payload, writer_version, reviewer_version).encode())
                        > MAX_FILE_BYTES
                    ):
                        raise ValueError
            elif payload is not None:
                raise ValueError
            # Lock the parent to serialize resolution of distinct siblings as well.
            session.execute(select(TaskRow.id).where(TaskRow.id == row.task_id).with_for_update())
            won = session.scalar(
                update(ApprovalRow)
                .where(ApprovalRow.id == key, ApprovalRow.status == "pending")
                .values(
                    status="resolved",
                    decision=body.decision,
                    payload=payload,
                    note=body.note,
                    resolved_at=self.tasks.clock.now(),
                )
                .returning(ApprovalRow.id)
            )
            if won is None:
                raise AlreadyResolved
            session.refresh(row)
            self._event(session, row, "approval_resolved")
            if not session.scalar(
                select(ApprovalRow.id)
                .where(ApprovalRow.task_id == row.task_id, ApprovalRow.status == "pending")
                .limit(1)
            ):
                queued = session.scalar(
                    update(TaskRow)
                    .where(TaskRow.id == row.task_id, TaskRow.status == "awaiting_approval")
                    .values(status="queued")
                    .returning(TaskRow.id)
                )
                if queued is not None:
                    self.tasks.trace.status(session, row.task_id, "queued")
            return snapshot(row)
