"""Trace collection boundary for tool execution."""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Protocol

from conductor.schemas import TraceEvent


class TraceRecorder(Protocol):
    def record(self, event: TraceEvent) -> None: ...


@dataclass
class InMemoryTraceRecorder:
    _events: dict[str, list[TraceEvent]] = field(default_factory=lambda: defaultdict(list))

    def record(self, event: TraceEvent) -> None:
        self._events[event.task_id].append(event.model_copy(deep=True))

    def events_for(self, task_id: str) -> list[TraceEvent]:
        return [event.model_copy(deep=True) for event in self._events.get(task_id, ())]
