from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, text
from test_t07_trace import app_for

from conductor.db.models import ApprovalRow, Base, TaskRow
from conductor.schemas import TraceStatus, TraceType

DAY = datetime(2026, 11, 27, tzinfo=UTC)


@pytest.fixture
def analytics(tmp_path):
    app, _ = app_for(tmp_path, [])
    with TestClient(app) as client:
        yield client, app.state.task_service.tasks


def created(tasks, key, when=DAY, status="completed"):
    with tasks.sessions.begin() as session:
        session.add(
            TaskRow(
                id=key,
                user_id="demo",
                use_memory=False,
                goal="Synthetic analytics task",
                status=status,
                created_at=when.astimezone(UTC),
            )
        )


def measure(tasks, key, kind, ms, *, name="", status=TraceStatus.OK, meta=None, output=None):
    tasks.record(
        tasks.event(key, kind, name or kind, status, latency_ms=ms, meta=meta or {}, output=output)
    )


def summary(client, **bounds):
    response = client.get("/analytics/summary", params=bounds)
    assert response.status_code == 200
    return response.json()


def test_persisted_latency_groups_preserve_live_eligibility_and_legacy_metrics(analytics):
    client, tasks = analytics
    created(tasks, "inside")
    created(tasks, "outside", DAY - timedelta(microseconds=1))
    for ms, status, meta in (
        (0, TraceStatus.OK, {"billable": True}),
        (100, TraceStatus.OK, {"billable": True}),
        (200, TraceStatus.ERROR, {"billable": True}),
        (300, TraceStatus.OK, {}),
        (0, TraceStatus.OK, {}),  # Legacy placeholder without evidence of measurement.
        (400, TraceStatus.OK, {"billable": True, "cached": True}),
        (500, TraceStatus.ERROR, {"billable": False}),
        (600, TraceStatus.ERROR, {}),
    ):
        measure(tasks, "inside", TraceType.LLM_CALL, ms, status=status, meta=meta)
    for name, ms, status, meta, output in (
        ("calculator", 20, TraceStatus.OK, {"charged": True}, None),
        ("calculator", 40, TraceStatus.ERROR, {"charged": True}, {"error": "timeout"}),
        ("calculator", 90, TraceStatus.ERROR, {"charged": False}, {"error": "invalid_input"}),
        ("calculator", 0, TraceStatus.OK, {}, None),
        ("send_email", 900, TraceStatus.ESCALATED, {"charged": False}, None),
        ("send_email", 800, TraceStatus.OK, {"charged": True}, {"simulated": True}),
        ("web_search", 700, TraceStatus.ERROR, {"charged": True}, {"error": "replay_cache_miss"}),
    ):
        measure(
            tasks,
            "inside",
            TraceType.TOOL_CALL,
            ms,
            name=name,
            status=status,
            meta=meta,
            output=output,
        )
    measure(tasks, "outside", TraceType.LLM_CALL, 10_000, meta={"billable": True})
    for kind in (
        TraceType.NODE,
        TraceType.REVIEW,
        TraceType.APPROVAL_RESOLVED,
        TraceType.TASK_CREATED,
    ):
        measure(tasks, "inside", kind, 90_000, meta={"phase": "finished", "verdict": "accept"})
    with tasks.sessions.begin() as session:
        session.add(
            ApprovalRow(
                id="decision",
                task_id="inside",
                level="approve_action",
                trigger="sensitive_tool",
                status="resolved",
                created_at=DAY,
                resolved_at=DAY + timedelta(minutes=30),
                context={},
                reasoning="Synthetic approval",
                proposed_action=None,
            )
        )
    bounds = {"from": DAY.isoformat()}
    result = summary(client, **bounds)
    expected = [
        {"event_type": "llm_call", "p50_ms": 150, "p95_ms": 285, "sample_count": 4},
        {"event_type": "tool_call", "p50_ms": 30, "p95_ms": 39, "sample_count": 2},
    ]
    assert result["latency_by_event_type"] == expected
    assert result["live_llm_latency_samples"] == 5
    assert result["mean_live_llm_latency_ms"] == 120
    assert result["human_wait_samples"] == 1 and result["mean_human_wait_ms"] == 1_800_000
    assert result["tool_usage_counts"] == {"calculator": 4, "send_email": 2, "web_search": 1}
    assert result["review_reject_rate"] == 0 and result["success_rate"] == 1
    assert "event: trace" in client.get("/tasks/inside/events").text
    assert summary(client, **bounds)["latency_by_event_type"] == expected


def test_missing_recorded_latency_is_distinct_from_an_eligible_zero(tmp_path):
    # Exercise an old nullable column in scratch storage without changing the current DB model.
    tables = MetaData()
    for table in Base.metadata.sorted_tables:
        table.to_metadata(tables)
    tables.tables["trace_events"].c.latency_ms.nullable = True
    engine = create_engine(f"sqlite:///{(tmp_path / 'db').as_posix()}")
    try:
        tables.create_all(engine)
    finally:
        engine.dispose()
    app, _ = app_for(tmp_path, [])
    with TestClient(app) as client:
        tasks = app.state.task_service.tasks
        created(tasks, "task")
        measure(tasks, "task", TraceType.LLM_CALL, 0, meta={"billable": True})
        measure(tasks, "task", TraceType.LLM_CALL, 50, meta={"billable": True})
        measure(tasks, "task", TraceType.TOOL_CALL, 0, meta={"charged": True})
        measure(tasks, "task", TraceType.TOOL_CALL, 50, meta={"charged": True})
        with tasks.sessions.begin() as session:
            session.execute(text("UPDATE trace_events SET latency_ms = NULL WHERE latency_ms = 50"))
        result = summary(client)
        assert result["latency_by_event_type"] == [
            {"event_type": kind, "p50_ms": 0, "p95_ms": 0, "sample_count": 1}
            for kind in ("llm_call", "tool_call")
        ]
        assert result["live_llm_latency_samples"] == 1
        assert result["mean_live_llm_latency_ms"] == 0


def test_empty_cohort_and_nonmeasurement_rows_produce_empty_distributions(analytics):
    client, tasks = analytics
    created(tasks, "milestones")
    measure(tasks, "milestones", TraceType.PLAN_VALIDATED, 0)
    measure(tasks, "milestones", TraceType.APPROVAL_REQUESTED, 0)
    measure(tasks, "milestones", TraceType.TOOL_CALL, 0, status=TraceStatus.ESCALATED)
    result = summary(client)
    assert result["total_tasks"] == 1 and result["latency_by_event_type"] == []
    empty = summary(client, **{"from": "2030-01-01T00:00:00Z", "to": "2031-01-01T00:00:00Z"})
    assert empty["total_tasks"] == 0 and empty["latency_by_event_type"] == []
    assert empty["tasks_over_time"] == []


@pytest.mark.parametrize(
    ("bounds", "pairs"),
    [
        ({}, [(-1, 1), (0, 2), (1, 0), (2, 1), (3, 1)]),
        (
            {"from": "2026-11-27T03:00:00+03:00", "to": "2026-11-29T19:00:00-05:00"},
            [(0, 2), (1, 0), (2, 1)],
        ),
        ({"from": "2026-11-25T22:00:00Z"}, [(-2, 0), (-1, 1), (0, 2), (1, 0), (2, 1), (3, 1)]),
        ({"to": "2026-12-01T12:00:00Z"}, [(-1, 1), (0, 2), (1, 0), (2, 1), (3, 1), (4, 0)]),
        ({"from": "2026-11-27T00:10:00Z", "to": "2026-11-27T05:00:00Z"}, [(0, 1)]),
    ],
)
def test_utc_days_follow_half_open_bounds_and_all_statuses(analytics, bounds, pairs):
    client, tasks = analytics
    for key, when, status in (
        ("b", DAY + timedelta(hours=4), "running"),
        ("later", DAY + timedelta(days=2, hours=1), "failed"),
        ("next", DAY + timedelta(days=3), "rejected"),
        ("a", DAY, "queued"),
        ("before", DAY - timedelta(microseconds=1), "awaiting_approval"),
    ):
        created(tasks, key, when, status)
    result = summary(client, **bounds)
    assert result["tasks_over_time"] == [
        {"date": (DAY.date() + timedelta(days=offset)).isoformat(), "count": count}
        for offset, count in pairs
    ]
    assert sum(row["count"] for row in result["tasks_over_time"]) == result["total_tasks"]


@pytest.mark.parametrize(("days", "bucket_count"), [(366, 366), (367, 2)])
def test_zero_fill_stays_bounded_without_dropping_populated_days(analytics, days, bucket_count):
    client, tasks = analytics
    finish = DAY + timedelta(days=days - 1)
    created(tasks, "last", finish)
    created(tasks, "first", DAY)
    result = summary(client)
    series = result["tasks_over_time"]
    assert len(series) == bucket_count
    assert (series[0]["date"], series[-1]["date"]) == (
        DAY.date().isoformat(),
        finish.date().isoformat(),
    )
    assert sum(row["count"] for row in series) == result["total_tasks"] == 2
