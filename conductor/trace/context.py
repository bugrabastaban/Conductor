"""Execution-local parents and stable logical trace identities."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from conductor.runtime import Clock, IdGenerator
from conductor.schemas import TraceEvent, TraceStatus, TraceType
from conductor.trace.recorder import DatabaseTraceRecorder


class TaskTrace:
    def __init__(
        self,
        recorder: DatabaseTraceRecorder,
        task_id: str,
        clock: Clock,
        ids: IdGenerator,
        monotonic: Callable[[], float],
    ) -> None:
        self.recorder, self.task_id, self.clock, self.ids = recorder, task_id, clock, ids
        self.monotonic = monotonic
        self.root = recorder.root(task_id)

    def emit(
        self,
        kind: TraceType,
        name: str,
        *,
        operation: str | None = None,
        billable: bool = False,
        **fields: Any,
    ) -> str:
        event = TraceEvent.model_validate(
            {
                "id": self.ids.new_id(),
                "task_id": self.task_id,
                "parent_id": self.root,
                "seq": 0,
                "ts": self.clock.now(),
                "type": kind,
                "name": name,
                "status": "ok",
                "input": None,
                "output": None,
                "latency_ms": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0,
                "meta": {},
                **fields,
            }
        )
        with self.recorder.sessions.begin() as session:
            return self.recorder.append(session, event, operation=operation, billable=billable)

    @contextmanager
    def node(
        self,
        name: str,
        operation: str,
        *,
        agent: str | None = None,
        version: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator["NodeTrace"]:
        meta = metadata or {}
        parent = self.emit(
            TraceType.NODE,
            name,
            operation=f"{operation}:start",
            agent=agent,
            prompt_version=version,
            meta={**meta, "phase": "started"},
        )
        scope = NodeTrace(self, parent, operation, agent, version, meta)
        token = CURRENT_NODE.set(scope)
        started = self.monotonic()
        try:
            yield scope
        except BaseException:
            if scope.status == TraceStatus.OK:
                scope.status = TraceStatus.ERROR
            raise
        finally:
            CURRENT_NODE.reset(token)
            scope.emit(
                TraceType.NODE,
                name,
                f"finish:{scope.status.value}",
                status=scope.status,
                latency_ms=max(0.0, (self.monotonic() - started) * 1000),
                meta={"phase": "finished"},
            )


@dataclass
class NodeTrace:
    task: TaskTrace
    parent: str
    operation: str
    agent: str | None
    version: str | None
    metadata: dict[str, Any]
    call_index: int = 0
    status: TraceStatus = TraceStatus.OK

    def next_call(self) -> int:
        self.call_index += 1
        return self.call_index

    def emit(self, kind: TraceType, name: str, identity: str, **fields: Any) -> str:
        metadata = fields.pop("meta", {})
        return self.task.emit(
            kind,
            name,
            operation=f"{self.operation}:{identity}",
            parent_id=self.parent,
            agent=self.agent,
            prompt_version=self.version,
            meta={**self.metadata, **metadata},
            **fields,
        )


CURRENT_NODE: ContextVar[NodeTrace | None] = ContextVar("conductor_trace_node", default=None)
