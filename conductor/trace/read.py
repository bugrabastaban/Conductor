"""Read committed trace trees and ordered stream pages without holding a session open."""

from dataclasses import dataclass

from pydantic import Field, JsonValue
from sqlalchemy import and_, exists, literal, or_, select

from conductor.db.models import TaskEventRow, TaskRow, TraceEventRow
from conductor.schemas import Schema, TraceEvent
from conductor.trace.recorder import (
    DatabaseTraceRecorder,
    approval_summary,
    sanitized,
    trace_snapshot,
)

PAGE_SIZE = 100
TERMINAL_STATUSES = {"completed", "failed", "rejected"}
APPROVAL_TYPES = ("approval_requested", "approval_resolved")


class TraceNode(TraceEvent):
    children: list["TraceNode"] = Field(default_factory=list)


class TraceTree(Schema):
    task_id: str
    roots: list[TraceNode]


def tree(recorder: DatabaseTraceRecorder, task_id: str) -> TraceTree:
    roots: list[TraceNode] = []
    nodes: dict[str, TraceNode] = {}
    for event in recorder.events(task_id):
        view = sanitized(event, recorder.secrets)
        parent = nodes.get(view.parent_id) if view.parent_id is not None else None
        node = TraceNode.model_validate(
            {**view.model_dump(), "parent_id": parent.id if parent else None}
        )
        nodes[node.id] = node
        (parent.children if parent else roots).append(node)
    return TraceTree(task_id=task_id, roots=roots)


@dataclass(frozen=True)
class StreamItem:
    cursor: str
    kind: str
    data: JsonValue


def historic(
    recorder: DatabaseTraceRecorder, task_id: str, seq: int, part: int
) -> list[StreamItem]:
    with recorder.sessions() as session:
        rows = session.scalars(
            select(TraceEventRow)
            .where(
                TraceEventRow.task_id == task_id,
                ~exists().where(TaskEventRow.trace_id == TraceEventRow.id),
                or_(
                    TraceEventRow.seq > seq,
                    and_(
                        TraceEventRow.seq == seq,
                        literal(part == 0),
                        TraceEventRow.type.in_(APPROVAL_TYPES),
                    ),
                ),
            )
            .order_by(TraceEventRow.seq)
            .limit(PAGE_SIZE)
        )
        items = []
        for row in rows:
            event = sanitized(trace_snapshot(row), recorder.secrets)
            if row.seq > seq:
                items.append(StreamItem(f"h:{row.seq}:0", "trace", event.model_dump(mode="json")))
            if row.type in APPROVAL_TYPES:
                items.append(StreamItem(f"h:{row.seq}:1", "approval", approval_summary(event)))
        return items


def committed(
    recorder: DatabaseTraceRecorder, task_id: str | None, cursor: int
) -> list[StreamItem]:
    query = (
        select(TaskEventRow, TraceEventRow)
        .outerjoin(TraceEventRow, TraceEventRow.id == TaskEventRow.trace_id)
        .where(TaskEventRow.cursor > cursor)
    )
    if task_id is None:
        query = query.where(TaskEventRow.kind.in_(("status", "approval")))
    else:
        query = query.where(TaskEventRow.task_id == task_id)
    with recorder.sessions() as session:
        items = []
        for entry, row in session.execute(query.order_by(TaskEventRow.cursor).limit(PAGE_SIZE)):
            data = (
                sanitized(trace_snapshot(row), recorder.secrets).model_dump(mode="json")
                if row is not None
                else entry.data
            )
            items.append(StreamItem(f"e:{entry.cursor}", entry.kind, data))
        return items


def is_terminal(recorder: DatabaseTraceRecorder, task_id: str) -> bool:
    with recorder.sessions() as session:
        return (
            session.scalar(select(TaskRow.status).where(TaskRow.id == task_id)) in TERMINAL_STATUSES
        )
