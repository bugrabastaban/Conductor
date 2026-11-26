import asyncio
import json
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_graph import EMAIL, GOAL, accepted, blocked, draft, finish, sub, tool, write
from test_review_graph import rejected
from test_task_lifecycle import config

from conductor.api.main import create_app
from conductor.graph.state import checkpoint_serializer
from conductor.llm.base import FakeLLM


def app_for(root, script, saver=None, **settings):
    fake = FakeLLM(script)
    app = create_app(
        settings=config(root, **settings),
        database_url=f"sqlite:///{(root / 'tasks.db').as_posix()}",
        workspace=root / "workspace",
        factory=lambda: fake,
        checkpoint_saver=saver,
    )
    return app, fake


def drain(client):
    async def wait():
        service = client.app.state.task_service
        while service.active:
            await asyncio.gather(*tuple(service.active))

    client.portal.call(wait)


def submit(client):
    task = client.post("/tasks", json={"goal": GOAL}).json()
    drain(client)
    return task["id"]


def pending(client, key):
    return client.get("/approvals", params={"task_id": key, "status": "pending"}).json()


@pytest.mark.parametrize("decision", ["approve", "modify", "reject"])
@pytest.mark.parametrize(
    "trigger",
    ["low_plan_confidence", "repeated_subtask_failure", "low_review_score", "sensitive_tool"],
)
def test_trigger_decisions(tmp_path, trigger, decision):
    steps = [draft(sub(1), confidence=0.1 if trigger == "low_plan_confidence" else 0.9)]
    replacement = None
    if trigger == "sensitive_tool":
        steps.extend([write("Report"), tool("send_email", **EMAIL), finish(), accepted()])
        replacement = {**EMAIL, "subject": "Human changed subject"}
    elif trigger == "low_review_score":
        steps.extend([write("Rejected report"), finish(), rejected()])
        replacement = "Human replacement report"
    else:
        if trigger == "repeated_subtask_failure":
            steps.extend([blocked(), blocked()])
            replacement = "Write a corrected report"
        else:
            replacement = json.loads(draft(sub(1)).text)
        steps.extend([write("Report"), finish(), accepted()])
    app, fake = app_for(tmp_path, steps, max_review_cycles=0)
    with TestClient(app) as client:
        key = submit(client)
        assert client.get("/tasks/" + key).json()["status"] == "awaiting_approval"
        (record,) = pending(client, key)
        assert record["trigger"] == trigger and record["level"] == (
            "approve_plan" if trigger == "low_plan_confidence" else "approve_action"
        )
        url = "/approvals/" + record["id"]
        assert client.get(url).json() == record
        assert client.get("/approvals/absent").status_code == 404
        assert client.post("/approvals/absent", json={"decision": "reject"}).status_code == 404
        for body in ({"decision": "modify", "payload": "  "}, {"decision": "typo"}):
            invalid = client.post(url, json=body)
            assert invalid.status_code == 422 and invalid.json()["detail"] == "invalid_payload"
            assert pending(client, key) == [record]
        assert not list((tmp_path / "workspace").glob("outbox/*.json"))
        body = {"decision": decision, "note": "Owner decision"}
        if decision == "modify":
            body["payload"] = replacement
        response = client.post(url, json=body)
        assert response.status_code == 200 and response.json()["resolved_at"]
        assert client.post(url, json=body).status_code == 409
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == (
            "rejected"
            if trigger == "low_plan_confidence" and decision == "reject"
            else "failed"
            if decision == "reject"
            else "completed"
        ), task
        assert not pending(client, key)
        if trigger == "repeated_subtask_failure" and decision == "modify":
            assert replacement in fake.requests[-3].messages[1].content
        if trigger == "sensitive_tool":
            artifacts = list((tmp_path / "workspace" / "outbox").glob("*.json"))
            if decision == "reject":
                assert not artifacts and task["subtasks"][0]["status"] == "skipped"
            else:
                (artifact,) = artifacts
                assert artifact.stem == sha256(record["id"].encode()).hexdigest()
                assert json.loads(artifact.read_text()) == (
                    replacement if decision == "modify" else EMAIL
                )
        if trigger == "low_review_score" and decision != "reject":
            assert ("Human replacement" if decision == "modify" else "Rejected report") in task[
                "result"
            ]
            assert "Human" in str(task["warnings"])
            saver = app.state.task_service.saver
            outcome = saver.get_tuple({"configurable": {"thread_id": key}}).checkpoint[
                "channel_values"
            ]["outcomes"]["s1"]
            assert outcome.review.verdict == "reject" and outcome.human_approval_id == record["id"]
            assert (
                (tmp_path / "workspace" / key / "drafts/s1-1.md")
                .read_text()
                .startswith("Rejected report")
            )


def test_failed_human_retry_is_final(tmp_path):
    app, _ = app_for(tmp_path, [draft(sub(1)), blocked(), blocked(), blocked()])
    with TestClient(app) as client:
        key = submit(client)
        (record,) = pending(client, key)
        client.post("/approvals/" + record["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        assert client.get("/tasks/" + key).json()["error"] == "subtask_blocked"
        assert len(client.get("/approvals").json()) == 1


def test_nonblocking_budget_crossing(tmp_path):
    app, _ = app_for(
        tmp_path, [draft(sub(1)), write(), finish(), accepted()], soft_budget_usd=0.000001
    )
    with TestClient(app) as client:
        key = submit(client)
        assert client.get("/tasks/" + key).json()["status"] == "completed"
        (record,) = client.get("/approvals").json()
        assert (record["trigger"], record["level"], record["status"], record["decision"]) == (
            "budget_exceeded",
            "notify",
            "resolved",
            None,
        )
        assert (
            client.post("/approvals/" + record["id"], json={"decision": "approve"}).status_code
            == 409
        )


def test_resolved_wakeup_survives_rebuild_and_conflicting_artifact(tmp_path):
    saver = InMemorySaver(serde=checkpoint_serializer())
    app, _ = app_for(tmp_path, [draft(sub(1)), write(), tool("send_email", **EMAIL)], saver)
    with TestClient(app) as client:
        key = submit(client)
        (row,) = pending(client, key)
    app, _ = app_for(tmp_path, [], saver)
    with TestClient(app) as client:
        assert pending(client, key) == [row]
        client.app.state.task_service.fill = lambda: None
        client.post("/approvals/" + row["id"], json={"decision": "approve"}).raise_for_status()
    outbox = tmp_path / "workspace" / "outbox"
    outbox.mkdir()
    conflict = outbox / (sha256(row["id"].encode()).hexdigest() + ".json")
    conflict.write_text("conflicting content")
    app, _ = app_for(tmp_path, [], saver)
    with TestClient(app) as client:
        drain(client)
        assert client.get("/tasks/" + key).json()["error"] == "outbox_conflict"
        assert conflict.read_text() == "conflicting content" and not pending(client, key)


def test_parallel_wave_waits_for_both_decisions(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            draft(sub(1, "analyst"), sub(2, "researcher"), sub(3, deps=[1, 2])),
            blocked(),
            blocked(),
            finish("analysis"),
            finish("research"),
            accepted(),
            accepted(),
            write(),
            finish(),
            accepted(),
        ],
        max_subtask_retries=0,
        max_parallel=2,
    )
    with TestClient(app) as client:
        key = submit(client)
        rows = pending(client, key)
        assert {row["subtask_id"] for row in rows} == {"s1", "s2"}
        for index, row in enumerate(rows):
            client.post("/approvals/" + row["id"], json={"decision": "approve"}).raise_for_status()
            drain(client)
            task = client.get("/tasks/" + key).json()
            assert task["status"] == ("awaiting_approval" if index == 0 else "completed")
        assert task["totals"]["tokens_in"] == 100 and not pending(client, key)


@pytest.mark.parametrize("resumed_seconds,expected", [(2, "completed"), (5, "failed")])
def test_wait_releases_capacity_and_preserves_active_deadline(tmp_path, resumed_seconds, expected):
    steps = [
        draft(sub(1), confidence=0.1),
        draft(sub(1)),
        write(),
        finish(),
        accepted(),
        write(),
        finish(),
        accepted(),
    ]
    app, fake = app_for(tmp_path, steps, task_timeout_s=10, max_concurrent_tasks=1)
    seconds = [0]
    with TestClient(app) as client:
        service = app.state.task_service
        service.time = lambda: seconds[0]
        generate = fake.generate

        async def timed(request):
            index = len(fake.requests)
            if index == 0:
                seconds[0] += 6
            elif index == 5:
                seconds[0] += resumed_seconds
            return await generate(request)

        fake.generate = timed
        key = submit(client)
        (row,) = pending(client, key)
        assert client.get("/tasks/" + key).json()["totals"]["duration_ms"] == 6000
        seconds[0] += 10000
        other = client.post(
            "/tasks", json={"goal": "Write a separate report while waiting."}
        ).json()["id"]
        drain(client)
        assert client.get("/tasks/" + other).json()["status"] == "completed"
        client.post("/approvals/" + row["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert (
            task["status"] == expected
            and task["totals"]["duration_ms"] == (6 + resumed_seconds) * 1000
        )
        if expected == "failed":
            assert task["error"] == "timeout"


def test_reconcile_checkpoint_before_approval_insert_and_after_terminal_checkpoint(
    tmp_path, monkeypatch
):
    saver = InMemorySaver(serde=checkpoint_serializer())
    app, _ = app_for(tmp_path, [draft(sub(1), confidence=0.1)], saver)

    def stop(*args, **kwargs):
        raise asyncio.CancelledError

    with TestClient(app) as client:
        service = app.state.task_service
        monkeypatch.setattr(service, "pause", stop)
        key = client.post("/tasks", json={"goal": GOAL}).json()["id"]

        async def drain_crash():
            await asyncio.gather(*tuple(service.active), return_exceptions=True)

        client.portal.call(drain_crash)
        assert not pending(client, key)
    app, fake = app_for(tmp_path, [write(), finish(), accepted()], saver)
    with TestClient(app) as client:
        drain(client)
        (row,) = pending(client, key)
        assert not fake.requests
        service = app.state.task_service
        progress = service.tasks.progress

        def stop_at_terminal(*args, **kwargs):
            if kwargs.get("final"):
                raise asyncio.CancelledError
            return progress(*args, **kwargs)

        monkeypatch.setattr(service.tasks, "progress", stop_at_terminal)
        client.post("/approvals/" + row["id"], json={"decision": "approve"}).raise_for_status()
        client.portal.call(drain_crash)
    app, fake = app_for(tmp_path, [], saver)
    with TestClient(app) as client:
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "completed" and task["totals"]["tokens_in"] == 40
        assert len(client.get("/approvals").json()) == 1 and not fake.requests


def test_two_simultaneous_api_resolutions(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    app, _ = app_for(tmp_path, [draft(sub(1), confidence=0.1)])
    with TestClient(app) as client:
        key = submit(client)
        (record,) = pending(client, key)
        with ThreadPoolExecutor(2) as pool:
            codes = list(
                pool.map(
                    lambda _: (
                        client.post(
                            "/approvals/" + record["id"], json={"decision": "reject"}
                        ).status_code
                    ),
                    range(2),
                )
            )
        assert sorted(codes) == [200, 409]
        drain(client)
        assert client.get("/tasks/" + key).json()["status"] == "rejected"
