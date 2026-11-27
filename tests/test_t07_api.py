import asyncio
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from test_approval_lifecycle import drain, pending
from test_graph import EMAIL, accepted, draft, finish, sub, tool, write
from test_t07_trace import NOW, app_for

from conductor.api.events import frames, parse_cursor
from conductor.db.models import ApprovalRow, TaskEventRow, TaskRow, TraceEventRow
from conductor.schemas import TaskCreate, TraceStatus, TraceType
from conductor.trace import read


def decode(text):
    result = []
    for frame in text.strip().split("\n\n") if text.strip() else []:
        if frame.startswith(":"):
            continue
        event_id, name, data = frame.split("\n")
        result.append(
            (
                event_id.removeprefix("id: "),
                name.removeprefix("event: "),
                json.loads(data.removeprefix("data: ")),
            )
        )
    return result


async def keep_open():
    return False


async def read_available(runner, task_id, cursor=None):
    idle = False

    async def disconnected():
        return idle

    async def on_idle(interval):
        nonlocal idle
        assert interval == 0.25
        idle = True

    return [
        decode(frame)[0]
        async for frame in frames(
            runner, task_id, parse_cursor(cursor, task_id), disconnected, wait=on_idle
        )
    ]


def approval_barrier_gap(runner, stream):
    starts = [
        data["id"]
        for _, kind, data in stream
        if kind == "trace"
        and data["name"] == "await_decision"
        and data["meta"]["phase"] == "started"
    ]
    (start,) = starts
    (finish,) = [
        position
        for position, (_, kind, data) in enumerate(stream)
        if kind == "trace"
        and data["name"] == "await_decision"
        and data["status"] == "ok"
        and data["meta"]["phase"] == "finished"
        and data["parent_id"] == start
    ]
    left, right = (int(stream[position][0][2:]) for position in (finish - 1, finish))
    assert right == left + 2
    with runner.tasks.sessions() as session:
        assert session.get(TaskEventRow, left + 1) is None
    return finish


def test_task_replay_handoff_approval_resume_and_cursor(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            write(),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        runner = app.state.task_service
        paths = client.get("/openapi.json").json()["paths"]
        for route in ("/tasks/{task_id}/events", "/events"):
            assert set(paths[route]["get"]["responses"]["200"]["content"]) == {"text/event-stream"}
        assert client.get("/tasks/missing/trace").status_code == 404
        assert client.get("/tasks/missing/events").status_code == 404
        key = client.post(
            "/tasks", json={"goal": "Publish and email the maintenance report."}
        ).json()["id"]
        drain(client)
        (approval,) = pending(client, key)
        other = runner.tasks.create(TaskCreate(goal="Unrelated stream isolation.")).id
        before = client.portal.call(read_available, runner, key)
        assert any(
            name == "status" and data == {"task_id": key, "status": "awaiting_approval"}
            for _, name, data in before
        )
        assert [data["status"] for _, name, data in before if name == "approval"] == ["pending"]
        assert [data["event_type"] for _, name, data in before if name == "approval"] == [
            "approval_requested",
        ]
        assert all(data["task_id"] == key for _, _, data in before)
        assert (
            client.get(f"/tasks/{key}/events", headers={"Last-Event-ID": "bad-id"}).status_code
            == 422
        )

        async def follow():
            resumed = False

            async def resume_during_idle(interval):
                nonlocal resumed
                assert not resumed
                resumed = True
                from conductor.db.approvals import Resolution

                runner.approvals.resolve(approval["id"], Resolution(decision="approve"))
                runner.fill()
                workers = [worker for worker in runner.active if worker.get_name() == key]
                await asyncio.gather(*workers)

            # Keep the other task out of the queue by resolving its status locally.
            with runner.tasks.sessions.begin() as session:
                session.get(TaskRow, other).status = "completed"
            items = [
                decode(frame)[0]
                async for frame in frames(
                    runner,
                    key,
                    parse_cursor(before[-1][0], key),
                    keep_open,
                    wait=resume_during_idle,
                )
            ]
            assert resumed
            return items

        live = client.portal.call(follow)
        assert [data["status"] for _, kind, data in live if kind == "approval"] == ["resolved"]
        assert [data["event_type"] for _, kind, data in live if kind == "approval"] == [
            "approval_resolved",
        ]
        assert any(
            name == "status" and data == {"task_id": key, "status": "completed"}
            for _, name, data in live
        )
        combined = before + live
        assert len(set(item[0] for item in combined)) == len(combined)
        assert decode(client.get(f"/tasks/{key}/events").text) == combined
        response = client.get(f"/tasks/{key}/events", headers={"Last-Event-ID": before[-1][0]})
        assert response.headers["content-type"].startswith("text/event-stream")
        assert decode(response.text) == live
        resumed_at = approval_barrier_gap(runner, combined)
        after_gap = client.get(
            f"/tasks/{key}/events", headers={"Last-Event-ID": combined[resumed_at - 1][0]}
        )
        assert decode(after_gap.text) == combined[resumed_at:]
        assert (
            decode(client.get(f"/tasks/{key}/events", headers={"Last-Event-ID": live[-1][0]}).text)
            == []
        )


def test_historical_rows_are_read_without_mutation_and_have_stable_resume(tmp_path):
    app, _ = app_for(tmp_path, [])
    mailbox = "historical-private@example.test"
    token = "sk-fixture-historical-secret"
    with TestClient(app) as client:
        tasks = app.state.task_service.tasks
        with tasks.sessions.begin() as session:
            session.add(
                TaskRow(
                    id="legacy",
                    goal="Historic task",
                    user_id="demo",
                    use_memory=False,
                    status="completed",
                    created_at=NOW,
                )
            )
            session.flush()
            session.add(
                TraceEventRow(
                    id="historic-event",
                    task_id="legacy",
                    seq=7,
                    ts=NOW,
                    type="approval_requested",
                    name="sensitive_tool",
                    status="escalated",
                    input={"headers": {"Authorization": f"Bearer {token}"}},
                    output={"notes": mailbox},
                    meta={"approval_id": "historical-approval", "level": "approve_action"},
                )
            )
        tree = client.get("/tasks/legacy/trace").json()
        assert [root["id"] for root in tree["roots"]] == ["historic-event"]
        response = client.get("/tasks/legacy/events")
        for payload in (json.dumps(tree), response.text):
            assert token not in payload and mailbox not in payload
        assert [(cursor, kind) for cursor, kind, _ in decode(response.text)] == [
            ("h:7:0", "trace"),
            ("h:7:1", "approval"),
        ]
        cursor = client.get("/tasks/legacy/events", headers={"Last-Event-ID": "h:7:0"})
        assert [(i, k) for i, k, _ in decode(cursor.text)] == [("h:7:1", "approval")]
        with tasks.sessions() as session:
            assert session.get(TraceEventRow, "historic-event").output == {"notes": mailbox}
            assert tasks.trace.root("legacy") is None


def test_commits_during_historical_replay_are_included_across_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(read, "PAGE_SIZE", 2)
    app, _ = app_for(tmp_path, [])
    with TestClient(app) as client:
        runner = app.state.task_service
        tasks = runner.tasks
        with tasks.sessions.begin() as session:
            session.add(
                TaskRow(
                    id="before-journal",
                    goal="Legacy replay test",
                    user_id="demo",
                    use_memory=False,
                    status="completed",
                    created_at=NOW,
                )
            )
            session.flush()
            for position in range(1, 6):
                session.add(
                    TraceEventRow(
                        id=f"old-{position}",
                        task_id="before-journal",
                        seq=position,
                        ts=NOW,
                        type="tool_call",
                        name="read_file",
                        status="ok",
                        input=None,
                        output=None,
                        meta={},
                    )
                )

        async def stream_during_commit():
            iterator = frames(runner, "before-journal", ("h", 0, 0), keep_open)
            first = decode(await anext(iterator))[0]
            assert first[0] == "h:1:0"
            for number in range(4):
                tasks.record(tasks.event("before-journal", TraceType.NODE, f"new-{number}"))
            return [first, *[decode(frame)[0] async for frame in iterator]]

        rows = client.portal.call(stream_during_commit)
        assert [data["seq"] for _, event, data in rows if event == "trace"] == list(range(1, 10))
        assert len({cursor for cursor, _, _ in rows}) == 9


def test_global_sse_projects_only_summaries_and_releases_connections(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            write(),
            tool("send_email", **EMAIL),
        ],
    )
    with TestClient(app) as client:
        key = client.post(
            "/tasks", json={"goal": "Publish and email the maintenance report."}
        ).json()["id"]
        drain(client)
        (approval,) = pending(client, key)
        runner = app.state.task_service
        first = client.portal.call(read_available, runner, None)
        body = json.dumps(first)
        assert [name for _, name, _ in first] == [
            "status",
            "status",
            "status",
            "approval",
            "status",
        ]
        assert approval["id"] in body and EMAIL["to"] not in body and "proposed_action" not in body
        client.post("/approvals/" + approval["id"], json={"decision": "reject"}).raise_for_status()
        drain(client)
        suffix = client.portal.call(read_available, runner, None, first[-1][0])
        assert [data["status"] for _, name, data in suffix if name == "approval"] == ["resolved"]
        assert suffix[-1][1:] == ("status", {"task_id": key, "status": "failed"})

        async def disconnect_asgi():
            received = []
            broken = asyncio.Event()
            initial_request = True

            async def receive():
                nonlocal initial_request
                if initial_request:
                    initial_request = False
                    return {"type": "http.request", "body": b"", "more_body": False}
                await broken.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                received.append(message)
                if message["type"] == "http.response.body" and message.get("body"):
                    broken.set()

            await app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0", "spec_version": "2.3"},
                    "method": "GET",
                    "path": "/events",
                    "raw_path": b"/events",
                    "headers": [(b"last-event-id", first[-1][0].encode())],
                    "query_string": b"",
                    "http_version": "1.1",
                    "scheme": "http",
                    "server": ("fixture", 80),
                    "client": ("fixture", 1),
                    "root_path": "",
                },
                receive,
                send,
            )
            assert received[0]["status"] == 200
            assert b"event: approval" in b"".join(event.get("body", b"") for event in received)
            assert runner.tasks.sessions.kw["bind"].pool.checkedout() == 0

        client.portal.call(disconnect_asgi)


def test_analytics_cohort_and_authoritative_aggregates(tmp_path):
    app, _ = app_for(tmp_path, [])
    with TestClient(app) as client:
        runner = app.state.task_service
        tasks = runner.tasks
        with tasks.sessions.begin() as session:
            rows = {
                "a": ("completed", 1000, 2.0, NOW),
                "b": ("failed", 3000, 1.0, NOW + timedelta(days=1)),
                "c": ("awaiting_approval", 500, 0.0, NOW + timedelta(days=2)),
            }
            for key, (status, elapsed, cost, created) in rows.items():
                session.add(
                    TaskRow(
                        id=key,
                        goal="Synthetic outcome",
                        user_id="demo",
                        use_memory=False,
                        status=status,
                        created_at=created,
                        cost_usd=cost,
                        duration_ms=elapsed,
                    )
                )
            session.flush()
            for key, trigger, level, resolved in (
                ("a", "sensitive_tool", "approve_action", 10),
                ("a", "low_review_score", "approve_action", 30),
                ("b", "budget_exceeded", "notify", 0),
                ("c", "low_plan_confidence", "approve_plan", None),
            ):
                session.add(
                    ApprovalRow(
                        id=key + trigger,
                        task_id=key,
                        level=level,
                        trigger=trigger,
                        status="resolved" if resolved is not None else "pending",
                        created_at=NOW,
                        resolved_at=NOW + timedelta(seconds=resolved)
                        if resolved is not None
                        else None,
                        context={},
                        reasoning="Synthetic",
                        proposed_action=None,
                        related_memories=[],
                    )
                )
        root = tasks.event("a", TraceType.TASK_CREATED, "root")
        tasks.record(root)
        node = tasks.event("a", TraceType.NODE, "planner", parent_id=root.id, cost_usd=9)
        tasks.record(node)
        for kind, name, status, values in (
            (
                TraceType.LLM_CALL,
                "generate",
                TraceStatus.OK,
                dict(
                    agent="supervisor",
                    cost_usd=1,
                    latency_ms=100,
                    meta={"billable": True, "model": "gemini-3.5-flash-lite"},
                ),
            ),
            (
                TraceType.LLM_CALL,
                "generate",
                TraceStatus.OK,
                dict(
                    agent="writer",
                    cost_usd=1,
                    latency_ms=300,
                    meta={"billable": True, "model": "openai/gpt-oss-120b"},
                ),
            ),
            (
                TraceType.LLM_CALL,
                "generate",
                TraceStatus.OK,
                dict(
                    agent="writer",
                    cost_usd=8,
                    latency_ms=800,
                    meta={"cached": True, "model": "openai/gpt-oss-120b"},
                ),
            ),
            (TraceType.TOOL_CALL, "calculator", TraceStatus.OK, {}),
            (TraceType.TOOL_CALL, "calculator", TraceStatus.ERROR, {}),
            (TraceType.TOOL_CALL, "send_email", TraceStatus.ESCALATED, {}),
            (TraceType.REVIEW, "review", TraceStatus.OK, dict(meta={"verdict": "accept"})),
            (TraceType.REVIEW, "review", TraceStatus.WARNING, dict(meta={"verdict": "reject"})),
        ):
            tasks.record(tasks.event("a", kind, name, status, parent_id=node.id, **values))
        data = client.get("/analytics/summary").json()
        assert data["task_counts_by_status"] == {
            "completed": 1,
            "failed": 1,
            "awaiting_approval": 1,
            "queued": 0,
            "planning": 0,
            "running": 0,
            "rejected": 0,
        }
        assert (data["total_tasks"], data["terminal_tasks"], data["success_rate"]) == (3, 2, 0.5)
        assert (
            data["mean_task_duration_ms"],
            data["p50_task_duration_ms"],
            data["p95_task_duration_ms"],
        ) == (2000, 2000, 2900)
        assert data["mean_cost_usd_per_task"] == 1 and data["unattributed_cost_usd"] == 1
        assert data["cost_usd_by_agent"] == {"supervisor": 1, "writer": 1}
        assert data["cost_usd_by_model"] == {"gemini-3.5-flash-lite": 1, "openai/gpt-oss-120b": 1}
        assert data["tool_usage_counts"] == {"calculator": 2, "send_email": 1}
        assert data["tool_failure_rates"] == {"calculator": 0.5, "send_email": None}
        assert data["tool_failure_samples"] == {"calculator": 2, "send_email": 0}
        assert data["escalation_rate"] == pytest.approx(2 / 3)
        assert data["escalation_rate_by_trigger"] == {
            "sensitive_tool": 1 / 3,
            "low_review_score": 1 / 3,
            "budget_exceeded": 1 / 3,
            "low_plan_confidence": 1 / 3,
            "repeated_subtask_failure": 0,
        }
        assert data["mean_human_wait_ms"] == 20_000 and data["human_wait_samples"] == 2
        assert data["review_reject_rate"] == 0.5 and data["review_samples"] == 2
        assert data["mean_live_llm_latency_ms"] == 200 and data["live_llm_latency_samples"] == 2
        assert data["tasks_with_trace_root"] == 1
        window = client.get(
            "/analytics/summary",
            params={"from": NOW.isoformat(), "to": (NOW + timedelta(days=1)).isoformat()},
        ).json()
        assert (
            window["total_tasks"] == 1
            and window["success_rate"] == 1
            and window["p95_task_duration_ms"] == 1000
        )
        empty = client.get("/analytics/summary", params={"to": NOW.isoformat()}).json()
        assert empty["total_tasks"] == 0
        for field in (
            "success_rate",
            "mean_task_duration_ms",
            "mean_cost_usd_per_task",
            "mean_human_wait_ms",
            "review_reject_rate",
        ):
            assert empty[field] is None
        assert (
            client.get("/analytics/summary", params={"from": "2026-01-01T12:10:00"}).status_code
            == 422
        )
