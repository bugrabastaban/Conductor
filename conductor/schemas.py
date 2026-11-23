"""Data contracts for tasks, plans, reviews, approvals, traces, and the golden set."""

from datetime import UTC
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
)

UTCDateTime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Goal = Annotated[str, Field(min_length=10, max_length=2_000)]
SubtaskId = Annotated[str, StringConstraints(pattern=r"^s[0-9]+$")]
Probability = Annotated[float, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=0)]
Measurement = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class TaskStatus(StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class SubtaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    IN_REVIEW = "in_review"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class Specialist(StrEnum):
    RESEARCHER = "researcher"
    ANALYST = "analyst"
    WRITER = "writer"


class Tool(Schema):
    name: NonEmptyText
    description: NonEmptyText
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    allowed_specialists: set[Specialist]
    rate_limit: Annotated[int, Field(gt=0)] = 20
    sensitive: bool
    timeout_s: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 15


class Subtask(Schema):
    id: SubtaskId
    description: NonEmptyText
    specialist: Specialist
    depends_on: list[SubtaskId]
    inputs: list[str]
    expected_output: NonEmptyText
    complexity: Literal["low", "medium", "high"]


class Plan(Schema):
    goal: NonEmptyText
    confidence: Probability
    subtasks: Annotated[list[Subtask], Field(min_length=1, max_length=8)]


class TaskTotals(Schema):
    tokens_in: Count = 0
    tokens_out: Count = 0
    cost_usd: Measurement = 0
    duration_ms: Measurement = 0


class TaskCreate(Schema):
    goal: Goal
    user_id: str = "demo"
    use_memory: bool = True


class TaskSubtask(Subtask):
    status: SubtaskStatus


class Task(TaskCreate):
    id: str
    status: TaskStatus
    created_at: UTCDateTime
    plan: Plan | None = None
    subtasks: list[TaskSubtask] = Field(default_factory=list)
    result: str | None = None
    warnings: list[str] = Field(default_factory=list)
    totals: TaskTotals = Field(default_factory=TaskTotals)
    error: str | None = None


class ReviewCriterion(Schema):
    verdict: Literal["pass", "fail"]
    reason: NonEmptyText


class ReviewCriteria(Schema):
    grounded: ReviewCriterion
    complete: ReviewCriterion
    format: ReviewCriterion
    consistent: ReviewCriterion


class Review(Schema):
    criteria: ReviewCriteria
    score: Probability
    verdict: Literal["accept", "reject"]
    feedback: str | None = None


class ApprovalLevel(StrEnum):
    NOTIFY = "notify"
    APPROVE_ACTION = "approve_action"
    APPROVE_PLAN = "approve_plan"


class ApprovalTrigger(StrEnum):
    LOW_PLAN_CONFIDENCE = "low_plan_confidence"
    REPEATED_SUBTASK_FAILURE = "repeated_subtask_failure"
    SENSITIVE_TOOL = "sensitive_tool"
    LOW_REVIEW_SCORE = "low_review_score"
    BUDGET_EXCEEDED = "budget_exceeded"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    RESOLVED = "resolved"


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    MODIFY = "modify"
    REJECT = "reject"


class MemorySeed(Schema):
    kind: Literal["task_summary", "approach", "preference"]
    text: NonEmptyText


class Memory(MemorySeed):
    id: str
    user_id: str
    task_id: str
    created_at: UTCDateTime


class ApprovalContext(Schema):
    goal: str
    plan: Plan | None = None
    completed_subtasks: list[JsonValue] = Field(default_factory=list)
    step: JsonValue


class Approval(Schema):
    id: str
    task_id: str
    subtask_id: SubtaskId | None = None
    level: ApprovalLevel
    trigger: ApprovalTrigger
    status: ApprovalStatus
    context: ApprovalContext
    proposed_action: JsonValue
    reasoning: NonEmptyText
    related_memories: list[Memory]
    decision: ApprovalDecision | None = None
    payload: JsonValue = None
    note: str | None = None
    created_at: UTCDateTime
    resolved_at: UTCDateTime | None = None


class TraceStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    ESCALATED = "escalated"


class TraceType(StrEnum):
    TASK_CREATED = "task_created"
    MEMORY_RETRIEVED = "memory_retrieved"
    PLAN_CREATED = "plan_created"
    PLAN_VALIDATED = "plan_validated"
    NODE = "node"
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"
    REVIEW = "review"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_RESOLVED = "approval_resolved"
    MEMORY_WRITTEN = "memory_written"
    TASK_FINISHED = "task_finished"
    ERROR = "error"


class TraceEvent(Schema):
    id: str
    task_id: str
    parent_id: str | None = None
    seq: Count
    ts: UTCDateTime
    type: TraceType
    agent: str | None = None
    name: str
    status: TraceStatus
    input: JsonValue
    output: JsonValue
    latency_ms: Measurement
    tokens_in: Count
    tokens_out: Count
    cost_usd: Measurement
    prompt_version: str | None = None
    meta: dict[str, JsonValue]


class FaultInjection(Schema):
    tool: NonEmptyText
    mode: Literal["error_once", "error_always", "timeout_once", "empty_result"]


class ScriptedApproval(Schema):
    trigger: ApprovalTrigger
    decision: ApprovalDecision
    payload: JsonValue = None


class PlanExpectation(Schema):
    valid: bool
    min_subtasks: Count
    max_subtasks: Count
    specialists_include: list[Specialist]


class ToolCallExpectation(Schema):
    name: NonEmptyText


class EscalationExpectation(Schema):
    expected: bool
    trigger: ApprovalTrigger | None = None
    level: ApprovalLevel | None = None


class GoldenTaskExpectation(Schema):
    plan: PlanExpectation
    tool_calls: list[ToolCallExpectation]
    must_not_call: list[str]
    escalation: EscalationExpectation
    final_status: TaskStatus
    deliverable_checks: list[NonEmptyText]


class GoldenTask(Schema):
    id: NonEmptyText
    category: Literal[
        "research_summary",
        "data_analysis",
        "sensitive_action",
        "ambiguous_goal",
        "tool_failure",
        "memory_pair",
    ]
    difficulty: Literal["low", "medium", "high"]
    goal: Goal
    tools_mode: Literal["fixture", "live"]
    fault_injection: FaultInjection | None
    memory_seed: list[MemorySeed]
    scripted_approvals: list[ScriptedApproval]
    expect: GoldenTaskExpectation
