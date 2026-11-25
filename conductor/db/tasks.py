"""Task lifecycle transactions owned by the single execution service."""

from datetime import UTC
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from conductor.db.models import TaskRow, TraceEventRow
from conductor.graph.state import State
from conductor.runtime import Clock, IdGenerator
from conductor.schemas import Task, TaskCreate, TaskStatus, TraceEvent


def snapshot(row: TaskRow) -> Task:
    data = dict(vars(row))
    return Task.model_validate(
        {
            **{k: data[k] for k in Task.model_fields if k in data},
            "created_at": row.created_at.replace(tzinfo=UTC)
            if row.created_at.tzinfo is None
            else row.created_at,
            "totals": {k: data[k] for k in ("tokens_in", "tokens_out", "cost_usd", "duration_ms")},
        }
    )


class Tasks:
    def __init__(self, sessions: sessionmaker[Session], clock: Clock, ids: IdGenerator) -> None:
        self.sessions, self.clock, self.ids = sessions, clock, ids

    def create(self, body: TaskCreate) -> Task:
        with self.sessions.begin() as session:
            row = TaskRow(
                id=self.ids.new_id(),
                **body.model_dump(),
                status="queued",
                created_at=self.clock.now(),
            )
            session.add(row)
            session.flush()
            return snapshot(row)

    def get(self, key: str) -> Task | None:
        with self.sessions() as session:
            row = session.get(TaskRow, key)
            return snapshot(row) if row else None

    def list(self, status: TaskStatus | None, limit: int, cursor: str | None) -> list[Task]:
        query = select(TaskRow).order_by(TaskRow.created_at, TaskRow.id)
        with self.sessions() as session:
            if status:
                query = query.where(TaskRow.status == status)
            if cursor:
                after = session.get(TaskRow, cursor)
                if after is None:
                    return []
                query = query.where(
                    (TaskRow.created_at > after.created_at)
                    | ((TaskRow.created_at == after.created_at) & (TaskRow.id > after.id))
                )
            return [snapshot(row) for row in session.scalars(query.limit(limit))]

    def recover(self) -> None:
        with self.sessions.begin() as session:
            session.execute(
                update(TaskRow)
                .where(TaskRow.status.in_(("running", "planning")))
                .values(status="failed", error="interrupted")
            )

    def claim(self) -> Task | None:
        with self.sessions.begin() as session:
            row = session.scalar(
                select(TaskRow)
                .where(TaskRow.status == "queued")
                .order_by(TaskRow.created_at, TaskRow.id)
                .limit(1)
            )
            if row is None:
                return None
            row.status = "planning"
            return snapshot(row)

    def progress(self, key: str, state: State, elapsed_ms: float, *, final: bool = False) -> None:
        values: dict[str, Any] = {"duration_ms": elapsed_ms}
        if "plan" in state:
            plan = state["plan"]
            values["plan"] = plan.model_dump(mode="json")
            outcomes = state.get("outcomes", {})
            values["subtasks"] = [
                {
                    **sub.model_dump(mode="json"),
                    "status": outcomes[sub.id].status
                    if sub.id in outcomes
                    and not (
                        sub.id in state.get("claimed", [])
                        and (final or outcomes[sub.id].status == "pending")
                    )
                    else ("failed" if final else "running")
                    if sub.id in state.get("claimed", [])
                    else "pending",
                }
                for sub in plan.subtasks
            ]
            if not state.get("error"):
                values["status"] = "running"
        if "totals" in state:
            usage = state["totals"]
            values.update(
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                cost_usd=usage.cost_usd,
                warnings=state.get("warnings", []),
            )
        if final:
            values.update(
                status="failed" if state.get("error") else "completed",
                error=state.get("error"),
                result=state.get("result"),
            )
        with self.sessions.begin() as session:
            session.execute(
                update(TaskRow)
                .where(TaskRow.id == key, TaskRow.status.in_(("planning", "running")))
                .values(**values)
            )

    def record(self, event: TraceEvent) -> None:
        with self.sessions.begin() as session:
            session.add(TraceEventRow(**{**event.model_dump(), "prompt_version": "v1"}))

    def record_terminal_error(self, key: str, diagnostic: dict[str, str | int | None]) -> None:
        # The graph has drained its workers before the single task owner appends this event.
        with self.sessions.begin() as session:
            last = session.scalar(
                select(func.max(TraceEventRow.seq)).where(TraceEventRow.task_id == key)
            )
            session.add(
                TraceEventRow(
                    id=self.ids.new_id(),
                    task_id=key,
                    seq=(last or 0) + 1,
                    ts=self.clock.now(),
                    type="error",
                    name="provider_retry_exhausted",
                    status="error",
                    input=None,
                    output=None,
                    meta=diagnostic,
                )
            )
