"""Serializable graph channels. Only immutable per-attempt history entries accept concurrent writes."""

from typing import Annotated, Literal, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import BaseModel, Field, JsonValue

from conductor.graph.requirements import StepRequirements
from conductor.schemas import (
    Memory,
    MemorySeed,
    Plan,
    Review,
    ReviewCriteria,
    ReviewCriterion,
    Specialist,
    Subtask,
    SubtaskStatus,
)
from conductor.tools.approval import ApprovalKey, arguments_hash
from conductor.tools.schemas import SendEmailInput, SendEmailOutput


class Usage(BaseModel):
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0
    cached_calls: int = 0
    missing: bool = False
    unknown_price: bool = False
    estimated: bool = False


class SpecialistResult(BaseModel):
    output: str
    sources: list[str]
    tool_calls_used: int
    notes: str


EmailInvocation = Literal["invalid", "refused", "executed"]


class DeliveryReceipt(BaseModel):
    approval_id: str
    occurrence: str
    arguments: SendEmailInput = Field(repr=False)
    receipt: SendEmailOutput

    def authorization(self, task_id: str, subtask_id: str) -> ApprovalKey:
        return ApprovalKey(
            task_id,
            subtask_id,
            "send_email",
            arguments_hash(self.arguments),
            self.occurrence,
            self.approval_id,
        )


# Execution failures eligible for a bounded additional attempt.
RETRYABLE_EXECUTION_ERRORS = (
    None,
    "subtask_blocked",
    "subtask_failed",
    "delivery_unverified",
    "invalid_arguments",
    "report_write_missing",
)


class Outcome(BaseModel):
    status: SubtaskStatus
    result: SpecialistResult
    attempt: int = 1
    failures: int = 0
    review: Review | None = None
    revision_excerpt: str | None = None
    error: str | None = None
    gated: bool = False
    email_invocation: EmailInvocation | None = None
    evidence: list[dict[str, JsonValue]] = Field(default_factory=list)
    review_cycles: int = 0
    feedback: str | None = None
    warnings: list[str] = Field(default_factory=list)
    continuation: dict[str, JsonValue] | None = None
    human_approval_id: str | None = None
    report_hash: str | None = None
    delivery_report_hash: str | None = None
    deliveries: list[DeliveryReceipt] = Field(default_factory=list, repr=False)
    usage: Usage = Field(default_factory=Usage)


def merge_results(left: dict[str, Outcome], right: dict[str, Outcome]) -> dict[str, Outcome]:
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            raise ValueError("Conflicting subtask outcome")
    return {**left, **right}


class State(TypedDict, total=False):
    task_id: str
    goal: str
    memories: list[MemorySeed | Memory]
    memory_warnings: list[str]
    supervisor_prompt_version: str
    writer_prompt_version: str
    reviewer_prompt_version: str
    intents: list[dict[str, JsonValue]]
    grants: list[str]
    rejected: bool
    approvals: list[str]
    plan: Plan
    planning_usage: Usage
    claimed: list[str]
    outcomes: dict[str, Outcome]
    history: Annotated[dict[str, Outcome], merge_results]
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
    attempt: int = 1
    failures: int = 0
    review_cycles: int = 0
    feedback: str | None = None
    gated: bool = False
    email_invocation: EmailInvocation | None = None
    previous_output: str | None = None
    prior_evidence: list[dict[str, JsonValue]] = Field(default_factory=list)
    dependency_evidence: dict[str, list[dict[str, JsonValue]]] = Field(default_factory=dict)
    continuation: Outcome | None = None
    candidate: Outcome | None = None
    delivery_only: bool = False
    upstream_report_hash: str | None = None
    deliveries: list[DeliveryReceipt] = Field(default_factory=list, repr=False)
    writer_prompt_version: str = "v1"
    reviewer_prompt_version: str | None = None
    requirements: StepRequirements | None = None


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
        Memory,
        Review,
        ReviewCriteria,
        ReviewCriterion,
    )
    return JsonPlusSerializer(
        allowed_msgpack_modules=[(model.__module__, model.__name__) for model in models]
    )
