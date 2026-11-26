import asyncio
import json
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_graph import EMAIL, GOAL, accepted, blocked, draft, finish, response, sub, tool, write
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
    tools = ["send_email"] if trigger == "sensitive_tool" else []
    steps = [
        draft(sub(1, tools=tools), confidence=0.1 if trigger == "low_plan_confidence" else 0.9)
    ]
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
    app, _ = app_for(
        tmp_path, [draft(sub(1, tools=["send_email"])), write(), tool("send_email", **EMAIL)], saver
    )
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


DELIVERY_GOAL = "Write a maintenance summary and email it to the operations team."
DELIVERY_CONFIRMATION = "The authorized simulated email was prepared."


def delivery_plan(
    *, report_write=True, combined=False, ambiguous=False, submitted=False, qualified=False
):
    writer = sub(1, tools=["write_file"] if report_write else [])
    delivery = sub(2, deps=[1], tools=["send_email", "write_file"] if combined else ["send_email"])
    delivery["inputs"].append("s1")
    delivery["description"] = "Email the maintenance summary to ops@example.test."
    delivery["expected_output"] = (
        "Confirmation that the recommendation email has been submitted for sending."
        if submitted
        else "Confirmation that the email containing the summary has been sent to ops@example.test."
    )
    if qualified:
        delivery["expected_output"] = (
            "Confirmation that the recommendation email has been sent to ops@example.test."
        )
    if ambiguous:
        delivery["description"] += " Write a new report."
    return draft(writer, delivery, goal=DELIVERY_GOAL)


def submit_delivery(client):
    key = client.post("/tasks", json={"goal": DELIVERY_GOAL}).json()["id"]
    drain(client)
    return key


def delivery_outcome(client, key):
    checkpoint = client.app.state.task_service.saver.get_tuple({"configurable": {"thread_id": key}})
    return checkpoint.checkpoint["channel_values"]["outcomes"]["s2"]


@pytest.mark.parametrize("decision", ["approve", "modify", "reject"])
def test_separate_delivery_retries_then_resumes_with_false_email_only(tmp_path, decision):
    proposed = {**EMAIL, "to": "ops@example.test"}
    app, fake = app_for(
        tmp_path,
        [
            delivery_plan(),
            write("Maintenance summary"),
            finish(),
            accepted(),
            blocked("email_gate", "Approval requires an invocation."),
            tool("send_email", **proposed),
            finish(DELIVERY_CONFIRMATION, email_only=False),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        report = tmp_path / "workspace" / key / "report.md"
        original = report.read_bytes()
        (approval,) = pending(client, key)
        assert approval["trigger"] == "sensitive_tool"
        assert approval["proposed_action"]["occurrence"] == "2:1"
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))
        arguments = (
            {**proposed, "to": "approved@example.test", "subject": "Approved replacement"}
            if decision == "modify"
            else proposed
        )
        body = {"decision": decision}
        if decision == "modify":
            body["payload"] = arguments
        client.post("/approvals/" + approval["id"], json=body).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "completed", task
        assert [(s["id"], s["status"]) for s in task["subtasks"]] == [
            ("s1", "done"),
            ("s2", "skipped" if decision == "reject" else "done"),
        ]
        assert original == report.read_bytes() == task["result"].encode()
        assert len(client.get("/approvals", params={"task_id": key}).json()) == 1
        events = app.state.task_service.tasks.tool_events(key)
        assert [(e.name, e.status) for e in events] == [
            ("write_file", "ok"),
            ("send_email", "escalated"),
            *([] if decision == "reject" else [("send_email", "ok")]),
        ]
        artifacts = list((tmp_path / "workspace" / "outbox").glob("*.json"))
        outcome = delivery_outcome(client, key)
        count = 6 if decision == "reject" else 8
        assert len(fake.requests) == count and task["totals"]["tokens_in"] == count * 10
        assert task["totals"]["tokens_out"] == count * 3
        assert task["totals"]["cost_usd"] == pytest.approx(count * 0.0000105)
        if decision == "reject":
            assert not artifacts and not outcome.deliveries and outcome.review is None
            return
        (artifact,) = artifacts
        assert json.loads(artifact.read_bytes()) == arguments
        assert events[-1].meta["approval_id"] == approval["id"]
        assert all(e.prompt_version == "v3" for e in events)
        assert "writer: v3" in task["result"]
        (receipt,) = outcome.deliveries
        assert receipt.approval_id == approval["id"] and receipt.occurrence == "2:1"
        assert receipt.arguments.model_dump() == arguments
        assert receipt.receipt.model_dump() == events[-1].output
        assert outcome.review.verdict == "accept" and outcome.attempt == 2
        assert outcome.delivery_report_hash == sha256(original).hexdigest()
        review = json.loads(fake.requests[-1].messages[1].content.split("\n")[1])
        assert any(e["output"] == events[-1].output for e in review["current_observations"])


@pytest.mark.parametrize(
    "report_state", ["missing_receipt", "missing_file", "tampered", "rejected"]
)
def test_separate_delivery_refuses_unverified_upstream_report(tmp_path, report_state):
    missing = report_state == "missing_receipt"
    steps = [delivery_plan(report_write=not missing)]
    if not missing:
        steps.append(write("Maintenance summary"))
    assessment = rejected() if report_state == "rejected" else accepted()
    steps.extend([finish(), assessment, tool("send_email", **EMAIL)])
    app, _ = app_for(tmp_path, steps, max_review_cycles=0, max_subtask_retries=0)
    with TestClient(app) as client:
        key = submit_delivery(client)
        if missing:
            (failure,) = pending(client, key)
            assert failure["trigger"] == "repeated_subtask_failure"
            assert failure["reasoning"] == "Execution attempts exhausted (report_write_missing)."
            assert failure["subtask_id"] == "s1"
            assert not app.state.task_service.tasks.tool_events(key)
            assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))
            return
        if report_state == "rejected":
            (override,) = pending(client, key)
            assert override["trigger"] == "low_review_score"
            client.post(
                "/approvals/" + override["id"], json={"decision": "approve"}
            ).raise_for_status()
            drain(client)
        (approval,) = pending(client, key)
        report = tmp_path / "workspace" / key / "report.md"
        if report_state == "tampered":
            report.write_text("Replaced after review", encoding="utf-8")
        if report_state == "missing_file":
            report.unlink()
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == "report_unverified"
        if report_state != "rejected":
            assert task["result"] is None
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))
        assert not delivery_outcome(client, key).deliveries


@pytest.mark.parametrize("scope", ["combined", "ambiguous", "claim_without_receipt"])
def test_delivery_scope_cannot_waive_report_or_authorization(tmp_path, scope):
    claim = scope == "claim_without_receipt"
    app, fake = app_for(
        tmp_path,
        [
            delivery_plan(combined=scope == "combined", ambiguous=scope == "ambiguous"),
            write("Maintenance summary"),
            finish(),
            accepted(),
            *([] if claim else [tool("send_email", **EMAIL)]),
            finish("Asserted delivery without proof.", email_only=True),
        ],
        max_subtask_retries=0,
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        if not claim:
            (approval,) = pending(client, key)
            client.post(
                "/approvals/" + approval["id"], json={"decision": "approve"}
            ).raise_for_status()
            drain(client)
        (failure,) = pending(client, key)
        assert failure["trigger"] == "repeated_subtask_failure"
        code = "delivery_unverified" if claim else "report_write_missing"
        assert failure["reasoning"] == f"Execution attempts exhausted ({code})."
        outcome = delivery_outcome(client, key)
        assert outcome.status == "failed" and outcome.review is None
        assert outcome.result.output == "Asserted delivery without proof."
        assert len(fake.requests) == (5 if claim else 6)
        assert bool(list((tmp_path / "workspace" / "outbox").glob("*.json"))) != claim


@pytest.mark.parametrize("failure", ["confirmation", "review_transport", "review_reject"])
def test_delivery_survives_confirmation_or_review_failure_without_resending(tmp_path, failure):
    tail = {
        "confirmation": [response({"decision": {}})],
        "review_transport": [finish(DELIVERY_CONFIRMATION), RuntimeError("Reviewer unavailable")],
        "review_reject": [
            finish(DELIVERY_CONFIRMATION),
            rejected(),
            finish(DELIVERY_CONFIRMATION),
            accepted(),
        ],
    }[failure]
    app, _ = app_for(
        tmp_path,
        [delivery_plan(), write(), finish(), accepted(), tool("send_email", **EMAIL), *tail],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        expected = {
            "confirmation": "delivery_confirmation_failed",
            "review_transport": "review_failed",
        }
        assert task["error"] == expected.get(failure)
        assert task["status"] == ("completed" if failure == "review_reject" else "failed")
        assert not pending(client, key)
        outcome = delivery_outcome(client, key)
        (receipt,) = outcome.deliveries
        assert receipt.approval_id == approval["id"]
        assert len(list((tmp_path / "workspace" / "outbox").glob("*.json"))) == 1
        events = [
            e for e in app.state.task_service.tasks.tool_events(key) if e.name == "send_email"
        ]
        assert [e.status for e in events] == ["escalated", "ok"]


def test_new_identical_invocation_after_delivery_requires_a_separate_approval(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            delivery_plan(),
            write(),
            finish(),
            accepted(),
            tool("send_email", **EMAIL),
            tool("send_email", **EMAIL),
            finish(DELIVERY_CONFIRMATION),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (first,) = pending(client, key)
        client.post("/approvals/" + first["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        (second,) = pending(client, key)
        assert first["id"] != second["id"]
        assert second["proposed_action"]["arguments"] == first["proposed_action"]["arguments"]
        assert second["proposed_action"]["occurrence"] == "1:2"
        assert len(list((tmp_path / "workspace" / "outbox").glob("*.json"))) == 1
        client.post("/approvals/" + second["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        outcome = delivery_outcome(client, key)
        assert [r.approval_id for r in outcome.deliveries] == [first["id"], second["id"]]
        assert client.get("/tasks/" + key).json()["status"] == "completed"
        successes = [
            e.meta["approval_id"]
            for e in app.state.task_service.tasks.tool_events(key)
            if e.name == "send_email" and e.status == "ok"
        ]
        assert successes == [first["id"], second["id"]]


def test_delivery_synthesis_checks_the_same_upstream_digest(tmp_path, monkeypatch):
    app, _ = app_for(
        tmp_path,
        [
            delivery_plan(),
            write(),
            finish(),
            accepted(),
            tool("send_email", **EMAIL),
            finish(DELIVERY_CONFIRMATION),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        tasks = app.state.task_service.tasks
        progress = tasks.progress
        report = tmp_path / "workspace" / key / "report.md"

        def replace_after_review(key, state, elapsed, **kwargs):
            candidate = state.get("outcomes", {}).get("s2")
            if candidate and candidate.status == "done":
                report.write_text("Different report", encoding="utf-8")
            return progress(key, state, elapsed, **kwargs)

        monkeypatch.setattr(tasks, "progress", replace_after_review)
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == "report_unverified"
        assert task["result"] is None
        assert len(delivery_outcome(client, key).deliveries) == 1


def test_delivery_cannot_publish_a_new_report_after_approval(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            delivery_plan(),
            write("Accepted report"),
            finish(),
            accepted(),
            tool("send_email", **EMAIL),
            write("Unrequested report"),
            finish(DELIVERY_CONFIRMATION),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == "delivery_report_conflict"
        assert "Accepted report" in task["result"]
        assert "Unrequested report" not in task["result"]
        assert len(delivery_outcome(client, key).deliveries) == 1


def test_rejecting_ambiguous_delivery_preserves_only_a_partial_report(tmp_path):
    app, _ = app_for(
        tmp_path,
        [delivery_plan(ambiguous=True), write(), finish(), accepted(), tool("send_email", **EMAIL)],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        client.post("/approvals/" + approval["id"], json={"decision": "reject"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == "report_unverified"
        assert task["result"] == (tmp_path / "workspace" / key / "report.md").read_text()
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))
