from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import BaseModel, ValidationError

from conductor.runtime import Clock, FixedClock, FixedIdGenerator, IdGenerator
from conductor.schemas import Approval, GoldenTask, Plan, Review, Task, Tool, TraceEvent


def subtask() -> dict[str, object]:
    return {
        "id": "s1",
        "description": "Write the recommendation",
        "specialist": "writer",
        "depends_on": [],
        "inputs": ["goal"],
        "expected_output": "A recommendation in Markdown",
        "complexity": "low",
    }


def test_task_schema_includes_plan_and_status() -> None:
    task = Task.model_validate(
        {
            "id": "task-1",
            "goal": "Compare cloud plans and recommend one",
            "status": "completed",
            "created_at": "2026-11-23T12:00:00+02:00",
            "plan": {"goal": "Compare plans", "confidence": 0.82, "subtasks": [subtask()]},
            "subtasks": [{**subtask(), "status": "done"}],
            "warnings": ["A subtask was skipped"],
        }
    )
    dumped = task.model_dump(mode="json")
    assert dumped["created_at"] == "2026-11-23T10:00:00Z"
    assert dumped["subtasks"][0]["status"] == "done"
    assert dumped["warnings"] == ["A subtask was skipped"]
    assert task.user_id == "demo"
    assert task.use_memory is True


def test_tool_contract_uses_pydantic_models_and_limits() -> None:
    class Input(BaseModel):
        expression: str

    class Output(BaseModel):
        value: float

    metadata = {
        "name": "calculator",
        "description": "Evaluate arithmetic.",
        "input_schema": Input,
        "output_schema": Output,
        "allowed_specialists": ["analyst"],
        "sensitive": False,
        "timeout_s": 5,
    }
    tool = Tool.model_validate(metadata)
    assert tool.input_schema is Input
    assert tool.output_schema is Output
    assert tool.rate_limit == 20
    assert tool.allowed_specialists == {"analyst"}
    with pytest.raises(ValidationError, match="input_schema"):
        Tool.model_validate({**metadata, "input_schema": dict})


@pytest.mark.parametrize(
    ("confidence", "subtask_changes"),
    [
        (1.01, {}),
        (-0.01, {}),
        (0.8, {"id": "task-1"}),
        (0.8, {"specialist": "supervisor"}),
        (0.8, {"description": "   "}),
        (0.8, {"expected_output": ""}),
        (0.8, {"complexity": "unknown"}),
    ],
)
def test_plan_rejects_invalid_values(confidence: float, subtask_changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Plan.model_validate(
            {
                "goal": "Compare plans",
                "confidence": confidence,
                "subtasks": [{**subtask(), **subtask_changes}],
            }
        )


@pytest.mark.parametrize("count", [0, 9])
def test_plan_rejects_subtask_count_outside_schema(count: int) -> None:
    with pytest.raises(ValidationError, match="subtasks"):
        Plan.model_validate(
            {
                "goal": "Compare plans",
                "confidence": 0.8,
                "subtasks": [{**subtask(), "id": f"s{index}"} for index in range(count)],
            }
        )


def test_review_requires_all_criteria() -> None:
    passing = {"verdict": "pass", "reason": "The output follows the requested format."}
    failing = {"verdict": "fail", "reason": "The pricing claims lack sources."}
    criteria = {"grounded": failing, "complete": passing, "format": passing}
    review = {
        "criteria": criteria,
        "score": 0.75,
        "verdict": "reject",
        "feedback": "Cite the source of each price.",
    }
    with pytest.raises(ValidationError, match="consistent"):
        Review.model_validate(review)

    validated = Review.model_validate({**review, "criteria": {**criteria, "consistent": passing}})
    assert validated.criteria.grounded.verdict == "fail"
    assert validated.score == 0.75
    assert validated.verdict == "reject"


def test_resolved_notification_can_omit_a_decision() -> None:
    approval = Approval.model_validate(
        {
            "id": "approval-1",
            "task_id": "task-1",
            "level": "notify",
            "trigger": "budget_exceeded",
            "status": "resolved",
            "context": {"goal": "Compare plans", "step": {"cost_usd": 0.26}},
            "proposed_action": None,
            "reasoning": "The task exceeded its soft budget.",
            "related_memories": [],
            "created_at": "2026-11-23T10:00:00Z",
            "resolved_at": "2026-11-23T10:00:00Z",
        }
    )
    assert approval.decision is None
    assert approval.level == "notify"
    assert Approval.model_validate_json(approval.model_dump_json()) == approval


def test_trace_validates_measurements_and_timestamp() -> None:
    payload = {
        "id": "event-1",
        "task_id": "task-1",
        "seq": 0,
        "ts": "2026-11-23T10:00:00Z",
        "type": "tool_call",
        "name": "calculator",
        "status": "ok",
        "input": {"expression": "2 * 4"},
        "output": {"value": 8},
        "latency_ms": 12.5,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0,
        "meta": {},
    }
    event = TraceEvent.model_validate(payload)
    assert event.ts.tzinfo == UTC
    assert event.output == {"value": 8}
    with pytest.raises(ValidationError, match="tokens_out"):
        TraceEvent.model_validate({**payload, "tokens_out": -1})
    with pytest.raises(ValidationError, match="ts"):
        TraceEvent.model_validate({**payload, "ts": "2026-11-23T10:00:00"})


def test_golden_scenario_validates_the_documented_json_shape() -> None:
    raw = """{
        "id": "analysis-003",
        "category": "data_analysis",
        "difficulty": "medium",
        "goal": "Compare cloud plans and recommend one.",
        "tools_mode": "fixture",
        "fault_injection": null,
        "memory_seed": [],
        "scripted_approvals": [{"trigger": "sensitive_tool", "decision": "approve"}],
        "expect": {
            "plan": {
                "valid": true, "min_subtasks": 2, "max_subtasks": 6,
                "specialists_include": ["researcher", "analyst", "writer"]
            },
            "tool_calls": [{"name": "web_search"}, {"name": "calculator"}],
            "must_not_call": [],
            "escalation": {
                "expected": true, "trigger": "sensitive_tool", "level": "approve_action"
            },
            "final_status": "completed",
            "deliverable_checks": ["The recommendation names exactly one plan."]
        }
    }"""
    golden = GoldenTask.model_validate_json(raw)
    assert [call.name for call in golden.expect.tool_calls] == ["web_search", "calculator"]
    assert golden.scripted_approvals[0].decision == "approve"
    with pytest.raises(ValidationError, match="fault_injection.mode"):
        GoldenTask.model_validate(
            {**golden.model_dump(), "fault_injection": {"tool": "calculator", "mode": "unknown"}}
        )


def test_fixed_clock_repeats_the_same_instant_in_utc() -> None:
    instant = datetime(2026, 11, 23, 12, tzinfo=timezone(timedelta(hours=2)))
    clock: Clock = FixedClock(instant)
    assert clock.now() == clock.now() == datetime(2026, 11, 23, 10, tzinfo=UTC)
    assert clock.now().tzinfo == UTC


def test_fixed_id_generator_uses_the_scripted_sequence() -> None:
    ids: IdGenerator = FixedIdGenerator(["task-1", "event-1"])
    assert ids.new_id() == "task-1"
    assert ids.new_id() == "event-1"
    with pytest.raises(RuntimeError, match="No fixed identifiers remain"):
        ids.new_id()
