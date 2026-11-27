"""Task lifecycle transactions owned by the single execution service."""

import builtins
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from pydantic import JsonValue
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from conductor.db.models import (
    ActiveSegmentRow,
    ApprovalRow,
    MemoryWriteRow,
    TaskEventRow,
    TaskRow,
    TraceEventRow,
)
from conductor.graph.state import State
from conductor.runtime import Clock, IdGenerator
from conductor.schemas import (
    Task,
    TaskCreate,
    TaskStatus,
    TraceEvent,
    TraceStatus,
    TraceType,
)
from conductor.trace.recorder import DatabaseTraceRecorder, trace_snapshot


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
    def __init__(
        self,
        sessions: sessionmaker[Session],
        clock: Clock,
        ids: IdGenerator,
        secrets: Sequence[str] = (),
    ) -> None:
        self.sessions, self.clock, self.ids = sessions, clock, ids
        self.trace = DatabaseTraceRecorder(sessions, secrets)

    def event(
        self,
        key: str,
        kind: TraceType,
        name: str,
        status: TraceStatus = TraceStatus.OK,
        *,
        parent_id: str | None = None,
        **values: Any,
    ) -> TraceEvent:
        data = {
            "id": self.ids.new_id(),
            "task_id": key,
            "seq": 0,
            "ts": self.clock.now(),
            "type": kind,
            "name": name,
            "status": status,
            "parent_id": parent_id,
            "input": None,
            "output": None,
            "meta": {},
            "latency_ms": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_usd": 0,
            **values,
        }
        return TraceEvent.model_validate(data)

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
            self.trace.append(
                session,
                self.event(
                    row.id, TraceType.TASK_CREATED, "task_created", input={"goal": body.goal}
                ),
            )
            self.trace.status(session, row.id, row.status)
            return snapshot(row)

    def get(self, key: str) -> Task | None:
        with self.sessions() as session:
            row = session.get(TaskRow, key)
            return snapshot(row) if row else None

    def list(
        self, status: TaskStatus | None, limit: int, cursor: str | None
    ) -> builtins.list[Task]:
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
            rows = session.scalars(
                select(TaskRow)
                .where(TaskRow.status.in_(("running", "planning")))
                .order_by(TaskRow.id)
                .with_for_update()
            ).all()
            for row in rows:
                row.status = "failed"
                row.error = "interrupted"
                self._terminal(session, row.id, row.status, row.error)

    def claim(self) -> Task | None:
        with self.sessions.begin() as session:
            row = session.scalar(
                select(TaskRow)
                .where(TaskRow.status == "queued")
                .order_by(TaskRow.created_at, TaskRow.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return None
            session.merge(
                ActiveSegmentRow(
                    task_id=row.id, started_at=self.clock.now(), prior_ms=row.duration_ms
                )
            )
            row.status = "planning"
            self.trace.status(session, row.id, row.status)
            return snapshot(row)

    def progress(
        self,
        key: str,
        state: State,
        elapsed_ms: float,
        *,
        final: bool = False,
        queue_memory: bool = False,
    ) -> None:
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
                status="rejected"
                if state.get("rejected")
                else "failed"
                if state.get("error")
                else "completed",
                error=state.get("error"),
                result=state.get("result"),
            )
        with self.sessions.begin() as session:
            previous = session.scalar(
                select(TaskRow.status).where(TaskRow.id == key).with_for_update()
            )
            if previous not in ("planning", "running"):
                return
            session.execute(update(TaskRow).where(TaskRow.id == key).values(**values))
            status = values.get("status")
            if final:
                assert isinstance(status, str)
                self._terminal(session, key, status, values.get("error"))
                if status == "completed" and queue_memory:
                    session.add(MemoryWriteRow(task_id=key, created_at=self.clock.now()))
            elif status is not None and status != previous:
                self.trace.status(session, key, status)

    def memory_work(self, key: str) -> tuple[datetime, builtins.list[JsonValue] | None] | None:
        with self.sessions() as session:
            row = session.get(MemoryWriteRow, key)
            if row is None:
                return None
            created = row.created_at
            return created if created.tzinfo is not None else created.replace(tzinfo=UTC), row.items

    def pending_memory(self) -> builtins.list[Task]:
        with self.sessions() as session:
            return [
                snapshot(row)
                for row in session.scalars(
                    select(TaskRow).join(MemoryWriteRow).order_by(TaskRow.id)
                )
            ]

    def stage_memory(self, key: str, items: builtins.list[JsonValue]) -> None:
        with self.sessions.begin() as session:
            row = session.get(MemoryWriteRow, key)
            if row is None:
                raise RuntimeError("Memory work is missing")
            row.items = items

    def finish_memory(self, key: str, state: State, elapsed_ms: float, event: TraceEvent) -> None:
        with self.sessions.begin() as session:
            row = session.get(TaskRow, key)
            job = session.get(MemoryWriteRow, key)
            if row is None or row.status != "completed" or job is None:
                return
            totals = state["totals"]
            row.tokens_in, row.tokens_out, row.cost_usd = (
                totals.tokens_in,
                totals.tokens_out,
                totals.cost_usd,
            )
            row.warnings = state["warnings"]
            row.duration_ms = max(row.duration_ms, elapsed_ms)
            self.trace.append(session, event, operation="memory:write:result")
            session.delete(job)

    def reset(self) -> None:
        with self.sessions.begin() as session:
            if session.get_bind().dialect.name == "postgresql":
                # The pinned Postgres checkpointer stores these in the same database.
                for statement in (
                    "DELETE FROM checkpoint_writes",
                    "DELETE FROM checkpoint_blobs",
                    "DELETE FROM checkpoints",
                ):
                    session.execute(text(statement))
            for table in (
                TaskEventRow,
                TraceEventRow,
                ApprovalRow,
                ActiveSegmentRow,
                MemoryWriteRow,
                TaskRow,
            ):
                session.execute(delete(table))
            # Preserve the global cursor high-water mark for open SSE consumers.

    def _terminal(self, session: Session, key: str, status: str, error: str | None) -> None:
        parent = session.scalar(
            select(TraceEventRow.id)
            .where(TraceEventRow.task_id == key, TraceEventRow.type == "task_created")
            .order_by(TraceEventRow.seq)
            .limit(1)
        )
        outcome = (
            TraceStatus.OK
            if status == "completed"
            else (TraceStatus.WARNING if status == "rejected" else TraceStatus.ERROR)
        )
        if error is not None:
            self.trace.append(
                session,
                self.event(
                    key, TraceType.ERROR, error, outcome, parent_id=parent, output={"code": error}
                ),
                operation="terminal:error",
            )
        self.trace.append(
            session,
            self.event(
                key,
                TraceType.TASK_FINISHED,
                "task_finished",
                outcome,
                parent_id=parent,
                output={"status": status, "error": error},
            ),
            operation="terminal:finished",
        )
        self.trace.status(session, key, status)

    def recoverable(self) -> builtins.list[str]:
        with self.sessions() as session:
            return list(
                session.scalars(
                    select(TaskRow.id).where(TaskRow.status.in_(("running", "planning")))
                )
            )

    def requeue(self, key: str, end: datetime) -> None:
        with self.sessions.begin() as session:
            row = session.get(TaskRow, key)
            assert row
            segment = session.get(ActiveSegmentRow, key)
            if segment:
                start = (
                    segment.started_at.replace(tzinfo=UTC)
                    if segment.started_at.tzinfo is None
                    else segment.started_at
                )
                row.duration_ms = max(
                    row.duration_ms, segment.prior_ms + (end - start).total_seconds() * 1000
                )
            if row.status != "queued":
                row.status = "queued"
                self.trace.status(session, key, row.status)

    def tool_events(self, key: str) -> builtins.list[TraceEvent]:
        with self.sessions() as session:
            result = []
            for row in session.scalars(
                select(TraceEventRow)
                .where(TraceEventRow.task_id == key, TraceEventRow.type == "tool_call")
                .order_by(TraceEventRow.seq)
            ):
                result.append(trace_snapshot(row))
            return result

    def record(self, event: TraceEvent) -> None:
        with self.sessions.begin() as session:
            operation = event.meta.get("operation")
            self.trace.append(
                session, event, operation=operation if isinstance(operation, str) else None
            )

    def record_terminal_error(self, key: str, diagnostic: dict[str, str | int | None]) -> None:
        self.record(
            self.event(
                key,
                TraceType.ERROR,
                "provider_retry_exhausted",
                TraceStatus.ERROR,
                parent_id=self.trace.root(key),
                meta=diagnostic,
            )
        )
