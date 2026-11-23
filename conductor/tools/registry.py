"""Tool metadata and trusted handler registration."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar, cast

from pydantic import BaseModel

from conductor.schemas import Specialist, Tool

InputModel = TypeVar("InputModel", bound=BaseModel)


@dataclass(frozen=True)
class Execution:
    approval_id: str | None
    check_deadline: Callable[[], None]
    run_index: int


@dataclass(frozen=True)
class Registration:
    metadata: Tool
    handler: Callable[[BaseModel, Execution], Awaitable[BaseModel]]
    empty: Callable[[BaseModel], BaseModel] | None


class ToolRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, Registration] = {}

    def register(
        self,
        metadata: Tool,
        input_type: type[InputModel],
        handler: Callable[[InputModel, Execution], Awaitable[BaseModel]],
        *,
        empty: Callable[[InputModel], BaseModel] | None = None,
    ) -> None:
        if metadata.name in self._entries:
            raise ValueError("Tool already registered")
        if metadata.input_schema is not input_type:
            raise ValueError("Handler input type must match its registered schema")

        async def invoke(arguments: BaseModel, execution: Execution) -> BaseModel:
            return await handler(cast(InputModel, arguments), execution)

        def empty_response(arguments: BaseModel) -> BaseModel:
            assert empty is not None
            return empty(cast(InputModel, arguments))

        self._entries[metadata.name] = Registration(
            metadata.model_copy(deep=True), invoke, empty_response if empty is not None else None
        )

    def permitted(self, specialist: Specialist) -> tuple[Tool, ...]:
        return tuple(
            entry.metadata.model_copy(deep=True)
            for entry in self._entries.values()
            if specialist in entry.metadata.allowed_specialists
        )

    def _get(self, name: str) -> Registration | None:
        return self._entries.get(name)
