"""Relational persistence for tasks, trace events, and approvals."""

from datetime import datetime

from pydantic import JsonValue
from sqlalchemy import JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TaskRow(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(primary_key=True)
    goal: Mapped[str]
    user_id: Mapped[str] = mapped_column(index=True)
    use_memory: Mapped[bool]
    status: Mapped[str] = mapped_column(index=True)
    plan: Mapped[JsonValue] = mapped_column(JSON(none_as_null=True), nullable=True)
    subtasks: Mapped[list[JsonValue]] = mapped_column(JSON, default=list)
    result: Mapped[str | None]
    error: Mapped[str | None]
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    duration_ms: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MemoryWriteRow(Base):
    """Durable post-completion work, with its validated batch staged before publication."""

    __tablename__ = "task_memory_writes"
    task_id: Mapped[str] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    items: Mapped[list[JsonValue] | None] = mapped_column(JSON, nullable=True)


class TraceEventRow(Base):
    __tablename__ = "trace_events"
    __table_args__ = (UniqueConstraint("task_id", "seq"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("trace_events.id"))
    seq: Mapped[int]
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    type: Mapped[str]
    agent: Mapped[str | None]
    name: Mapped[str]
    status: Mapped[str]
    input: Mapped[JsonValue] = mapped_column(JSON)
    output: Mapped[JsonValue] = mapped_column(JSON)
    latency_ms: Mapped[float] = mapped_column(default=0.0)
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    prompt_version: Mapped[str | None]
    meta: Mapped[dict[str, JsonValue]] = mapped_column(JSON, default=dict)


class EventCursorRow(Base):
    __tablename__ = "event_cursor"

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int]


class TaskEventRow(Base):
    """Committed stream positions, including status changes outside the trace tree."""

    __tablename__ = "task_events"
    __table_args__ = (UniqueConstraint("task_id", "operation"),)

    cursor: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str]
    trace_id: Mapped[str | None] = mapped_column(ForeignKey("trace_events.id"), unique=True)
    operation: Mapped[str | None]
    data: Mapped[JsonValue] = mapped_column(JSON)


class ApprovalRow(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    subtask_id: Mapped[str | None]
    level: Mapped[str]
    trigger: Mapped[str]
    status: Mapped[str] = mapped_column(index=True)
    context: Mapped[dict[str, JsonValue]] = mapped_column(JSON)
    proposed_action: Mapped[JsonValue] = mapped_column(JSON)
    reasoning: Mapped[str]
    related_memories: Mapped[list[JsonValue]] = mapped_column(JSON, default=list)
    decision: Mapped[str | None]
    payload: Mapped[JsonValue] = mapped_column(JSON(none_as_null=True), nullable=True)
    note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActiveSegmentRow(Base):
    """Wall-clock anchor for a claimed segment that ends abruptly."""

    __tablename__ = "task_active_segments"
    task_id: Mapped[str] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prior_ms: Mapped[float]
