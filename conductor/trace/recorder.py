"""Durable trace collection and transaction-ordered stream positions."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC
from typing import Protocol

from pydantic import JsonValue
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from conductor.db.models import EventCursorRow, TaskEventRow, TaskRow, TraceEventRow
from conductor.schemas import TraceEvent
from conductor.trace.redaction import safe_trace


class TraceRecorder(Protocol):
    def record(self, event: TraceEvent) -> None: ...


@dataclass
class InMemoryTraceRecorder:
    _events: dict[str, list[TraceEvent]] = field(default_factory=lambda: defaultdict(list))

    def record(self, event: TraceEvent) -> None:
        self._events[event.task_id].append(event.model_copy(deep=True))

    def events_for(self, task_id: str) -> list[TraceEvent]:
        return [event.model_copy(deep=True) for event in self._events.get(task_id, ())]


def trace_snapshot(row: TraceEventRow) -> TraceEvent:
    data = {key: getattr(row, key) for key in TraceEvent.model_fields}
    if row.ts.tzinfo is None:
        data["ts"] = row.ts.replace(tzinfo=UTC)
    return TraceEvent.model_validate(data)


def sanitized(event: TraceEvent, secrets: Sequence[str]) -> TraceEvent:
    meta = safe_trace(event.meta, secrets)
    return event.model_copy(
        update={
            "input": safe_trace(event.input, secrets),
            "output": safe_trace(event.output, secrets),
            "meta": meta if isinstance(meta, dict) else {},
            "name": safe_trace(event.name, secrets) if len(event.name) <= 200 else "[redacted]",
            "agent": safe_trace(event.agent, secrets)
            if event.agent is None or len(event.agent) <= 200
            else "[redacted]",
            "prompt_version": safe_trace(event.prompt_version, secrets)
            if event.prompt_version is None or len(event.prompt_version) <= 40
            else "[redacted]",
        }
    )


def approval_summary(event: TraceEvent) -> dict[str, JsonValue]:
    return {
        "id": event.meta.get("approval_id"),
        "task_id": event.task_id,
        "subtask_id": event.meta.get("subtask_id"),
        "trigger": event.name,
        "level": event.meta.get("level"),
        "event_type": event.type.value,
        "status": "resolved"
        if event.type == "approval_resolved" or event.meta.get("level") == "notify"
        else "pending",
        "decision": event.meta.get("decision"),
    }


class DatabaseTraceRecorder:
    def __init__(self, sessions: sessionmaker[Session], secrets: Sequence[str] = ()) -> None:
        self.sessions = sessions
        self.secrets = tuple(secrets)

    @staticmethod
    def _cursor(session: Session, task_id: str) -> int:
        # Writers lock the task before the shared counter, including those that
        # already updated task or approval rows. Hold the counter until commit
        # so a higher cursor cannot become visible ahead of a lower one.
        task = session.scalar(select(TaskRow.id).where(TaskRow.id == task_id).with_for_update())
        if task is None:
            raise ValueError("Trace task does not exist")
        cursor = session.scalar(
            update(EventCursorRow)
            .where(EventCursorRow.id == 1)
            .values(value=EventCursorRow.value + 1)
            .returning(EventCursorRow.value)
        )
        if cursor is None:
            raise RuntimeError("Event cursor is not initialized")
        return cursor

    def status(self, session: Session, task_id: str, value: str) -> None:
        session.add(
            TaskEventRow(
                cursor=self._cursor(session, task_id),
                task_id=task_id,
                kind="status",
                data={"task_id": task_id, "status": value},
            )
        )

    def root(self, task_id: str) -> str | None:
        with self.sessions() as session:
            return session.scalar(
                select(TraceEventRow.id)
                .where(TraceEventRow.task_id == task_id, TraceEventRow.type == "task_created")
                .order_by(TraceEventRow.seq)
                .limit(1)
            )

    def events(self, task_id: str, *, kind: str | None = None) -> list[TraceEvent]:
        query = select(TraceEventRow).where(TraceEventRow.task_id == task_id)
        if kind is not None:
            query = query.where(TraceEventRow.type == kind)
        with self.sessions() as session:
            return [
                trace_snapshot(row) for row in session.scalars(query.order_by(TraceEventRow.seq))
            ]

    def record(self, event: TraceEvent) -> None:
        with self.sessions.begin() as session:
            self.append(session, event)

    def append(
        self,
        session: Session,
        event: TraceEvent,
        *,
        operation: str | None = None,
        billable: bool = False,
    ) -> str:
        cursor = self._cursor(session, event.task_id)
        event = sanitized(event, self.secrets)
        if event.type == "tool_call" and event.status == "ok" and event.meta.get("approval_id"):
            for old in session.scalars(
                select(TraceEventRow).where(
                    TraceEventRow.task_id == event.task_id,
                    TraceEventRow.name == event.name,
                    TraceEventRow.status == "ok",
                )
            ):
                if old.meta.get("approval_id") == event.meta["approval_id"]:
                    if old.output != event.output:
                        raise ValueError("Conflicting simulated delivery receipt")
                    return old.id
        if operation is not None:
            previous = session.scalar(
                select(TaskEventRow.trace_id).where(
                    TaskEventRow.task_id == event.task_id, TaskEventRow.operation == operation
                )
            )
            if previous is not None:
                if not billable:
                    return previous
                # A real provider response is billable even if its operation
                # was previously executed and its cache has since been lost.
                operation = None
        parent = (
            session.get(TraceEventRow, event.parent_id) if event.parent_id is not None else None
        )
        if event.parent_id is not None and (parent is None or parent.task_id != event.task_id):
            raise ValueError("Invalid trace parent for task")
        last = session.scalar(
            select(func.max(TraceEventRow.seq)).where(TraceEventRow.task_id == event.task_id)
        )
        session.add(TraceEventRow(**{**event.model_dump(), "seq": (last or 0) + 1}))
        session.flush()
        session.add(
            TaskEventRow(
                cursor=cursor,
                task_id=event.task_id,
                kind="trace",
                trace_id=event.id,
                operation=operation,
                data=None,
            )
        )
        if event.type in ("approval_requested", "approval_resolved"):
            session.add(
                TaskEventRow(
                    cursor=self._cursor(session, event.task_id),
                    task_id=event.task_id,
                    kind="approval",
                    data=approval_summary(event),
                )
            )
        return event.id
