"""Serializable graph channels. Only branch outcomes accept concurrent writes."""

from typing import Annotated, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import BaseModel, Field

from conductor.schemas import MemorySeed, Plan, Specialist, Subtask, SubtaskStatus


class Usage(BaseModel):
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0
    cached_calls: int = 0
    missing: bool = False
    unknown_price: bool = False


class SpecialistResult(BaseModel):
    output: str
    sources: list[str]
    tool_calls_used: int
    notes: str


class Outcome(BaseModel):
    status: SubtaskStatus
    result: SpecialistResult
    attempt: int = 1
    review_cycles: int = 0
    feedback: str | None = None
    warnings: list[str] = Field(default_factory=list)
    report_hash: str | None = None
    usage: Usage = Field(default_factory=Usage)


def merge_results(left: dict[str, Outcome], right: dict[str, Outcome]) -> dict[str, Outcome]:
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            raise ValueError("Conflicting subtask outcome")
    return {**left, **right}


class State(TypedDict, total=False):
    task_id: str
    goal: str
    memories: list[MemorySeed]
    approvals: list[str]
    plan: Plan
    planning_usage: Usage
    claimed: list[str]
    outcomes: Annotated[dict[str, Outcome], merge_results]
    warnings: list[str]
    totals: Usage
    result: str | None
    error: str | None


class Job(BaseModel):
    task_id: str
    goal: str
    subtask: Subtask
    dependencies: dict[str, SpecialistResult]
    terminal: bool


def checkpoint_serializer() -> JsonPlusSerializer:
    models = (
        Job,
        Outcome,
        Usage,
        SpecialistResult,
        Plan,
        Subtask,
        SubtaskStatus,
        Specialist,
        MemorySeed,
    )
    return JsonPlusSerializer(
        allowed_msgpack_modules=[(model.__module__, model.__name__) for model in models]
    )
