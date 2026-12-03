import asyncio
import json
from dataclasses import replace
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_graph import EMAIL, GOAL, accepted, blocked, draft, finish, response, sub, tool, write
from test_review_graph import rejected
from test_task_lifecycle import config

from conductor.api.main import create_app
from conductor.graph.requirements import StepRequirements, delivery_recipient, step_requirements
from conductor.graph.state import checkpoint_serializer
from conductor.llm.base import FakeLLM
from conductor.schemas import Plan, Specialist
from conductor.tools.approval import approved_call, arguments_hash
from conductor.tools.schemas import SendEmailInput


def app_for(root, script, saver=None, **settings):
    fake = FakeLLM(script)
    app = create_app(
        memory_enabled=False,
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
    *,
    report_write=True,
    combined=False,
    ambiguous=False,
    submitted=False,
    qualified=False,
    successfully=False,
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
        adverb = " successfully" if successfully else ""
        delivery["expected_output"] = (
            f"Confirmation that the recommendation email has been sent{adverb} to ops@example.test."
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


@pytest.mark.parametrize(
    "confirmation,change,recipient",
    [
        ("has been sent", None, "ops@example.test"),
        ("has been sent successfully to ops@example.test", None, "ops@example.test"),
        ("was prepared successfully to ops@example.test", None, "ops@example.test"),
        ("was delivered successfully to ops@example.test", None, "ops@example.test"),
        ("has been sent successfully to other@example.test", None, None),
        ("has been sent successfully and a new report was written", None, None),
        ("has been sent successfully", "undeclared", None),
        ("has been sent successfully", "no_dependency", None),
        ("has been sent successfully", "non_writer_dependency", None),
        ("has been sent successfully", "non_writer_delivery", None),
        ("has been sent successfully", "combined", None),
    ],
)
def test_delivery_confirmation_requires_narrow_assignment(confirmation, change, recipient):
    plan = Plan.model_validate_json(delivery_plan(combined=change == "combined").text)
    report, delivery = plan.subtasks
    delivery.expected_output = f"Confirmation that the recommendation email {confirmation}."
    if change == "undeclared":
        delivery.inputs.remove("tool:send_email")
    elif change == "no_dependency":
        delivery.depends_on = []
    elif change == "non_writer_dependency":
        report.specialist = Specialist.ANALYST
    elif change == "non_writer_delivery":
        delivery.specialist = Specialist.ANALYST
    assert delivery_recipient(delivery, report) == recipient
    requirements = step_requirements(plan, delivery)
    if recipient:
        assert requirements == StepRequirements(delivery=True, upstream_report_id=report.id)
    elif change == "non_writer_delivery":
        assert requirements == StepRequirements()
    else:
        assert requirements == StepRequirements(report=True, delivery=change != "undeclared")


@pytest.mark.parametrize("decision", ["modify", "approve"])
def test_sent_successfully_completes_with_exact_approval(tmp_path, decision, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_PROMPT_VERSION", "v3")
    report_step = sub(3, deps=[2], tools=["write_file"])
    delivery = sub(4, deps=[3], tools=["send_email"])
    delivery["inputs"].append("s3")
    delivery["description"] = "Email the final recommendation report to team@example.com."
    delivery["expected_output"] = (
        "Confirmation that the recommendation email has been sent successfully."
    )
    proposal = SendEmailInput.model_validate(EMAIL)
    effective = (
        SendEmailInput.model_validate({**EMAIL, "body": "Replacement body\nApproved by the owner."})
        if decision == "modify"
        else proposal
    )
    app, fake = app_for(
        tmp_path,
        [
            draft(sub(1, "researcher"), sub(2, "analyst", [1]), report_step, delivery),
            finish("Verified sources"),
            accepted(),
            finish("Verified calculations"),
            accepted(),
            write(),
            finish(),
            accepted(),
            tool("send_email", **EMAIL),
            finish(DELIVERY_CONFIRMATION, email_only=True),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit(client)
        runner = app.state.task_service
        report = tmp_path / "workspace" / key / "report.md"
        before = report.read_bytes()
        outbox = tmp_path / "workspace" / "outbox"
        (approval,) = pending(client, key)
        assert (approval["subtask_id"], approval["trigger"]) == ("s4", "sensitive_tool")
        assert approval["proposed_action"]["occurrence"] == "1:1"
        assert not list(outbox.glob("*.json"))
        payload = {"payload": effective.model_dump()} if decision == "modify" else {}
        client.post(
            "/approvals/" + approval["id"], json={"decision": decision, **payload}
        ).raise_for_status()
        drain(client)

        task = client.get("/tasks/" + key).json()
        checkpoint = runner.saver.get_tuple({"configurable": {"thread_id": key}})
        state = checkpoint.checkpoint["channel_values"]
        rows = runner.tasks.trace.events(key)
        failures = [
            row.name for row in rows if row.type == "error" or row.name == "specialist_retry"
        ]
        assert task["status"] == "completed", (task["status"], failures)
        assert task["error"] is None and not task["warnings"]
        assert [(s["id"], s["status"]) for s in task["subtasks"]] == [
            (f"s{i}", "done") for i in range(1, 5)
        ]
        assert before == report.read_bytes() == task["result"].encode()
        (resolved,) = client.get("/approvals", params={"task_id": key}).json()
        assert (resolved["id"], resolved["decision"]) == (approval["id"], decision)
        outcome = state["outcomes"]["s4"]
        assert outcome.attempt == 1 and outcome.failures == 0 and outcome.error is None
        assert outcome.review.verdict == "accept"
        assert outcome.delivery_report_hash == sha256(before).hexdigest()
        assert outcome.delivery_report_hash == state["outcomes"]["s3"].report_hash
        (receipt,) = outcome.deliveries
        assert receipt.arguments == effective
        authorization = receipt.authorization(key, "s4")
        assert authorization.approval_id == approval["id"] and authorization.occurrence == "1:1"
        assert approved_call(runner.approvals, authorization, SendEmailInput) == approval["id"]
        if decision == "modify":
            original = replace(authorization, arguments_hash=arguments_hash(proposal))
            assert approved_call(runner.approvals, original, SendEmailInput) is None
        (artifact,) = outbox.glob("*.json")
        assert artifact.name == sha256(approval["id"].encode()).hexdigest() + ".json"
        assert json.loads(artifact.read_bytes()) == effective.model_dump()

        deliveries = [row for row in rows if row.type == "tool_call" and row.name == "send_email"]
        assert [row.status for row in deliveries] == ["escalated", "ok"]
        assert deliveries[-1].output == receipt.receipt.model_dump()
        assert deliveries[-1].meta["approval_id"] == approval["id"]
        assert not {"report_write_missing", "specialist_retry"} & {row.name for row in rows}
        billable = [row for row in rows if row.type == "llm_call" and row.meta.get("billable")]
        assert len(fake.requests) == len(billable) == 11
        assert task["totals"]["tokens_in"] == sum(row.tokens_in for row in billable) == 110
        assert task["totals"]["tokens_out"] == sum(row.tokens_out for row in billable) == 33
        assert task["totals"]["cost_usd"] == pytest.approx(sum(row.cost_usd for row in billable))
        assert task["totals"]["cost_usd"] == pytest.approx(0.0001155)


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
            *([] if claim else [write("Current draft"), tool("send_email", **EMAIL)]),
            finish("Asserted delivery without proof.", email_only=True)
            if claim
            else blocked(reason="Remaining work incomplete."),
            *([] if claim else [tool("send_email", **{**EMAIL, "body": "Retry body"})]),
        ],
        max_subtask_retries=0 if claim else 1,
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
        code = "delivery_unverified" if claim else "subtask_blocked"
        assert failure["reasoning"] == f"Execution attempts exhausted ({code})."
        outcome = delivery_outcome(client, key)
        assert outcome.status == "failed" and outcome.review is None
        assert outcome.attempt == outcome.failures == 1
        assert outcome.result.output == (
            "Asserted delivery without proof." if claim else "Remaining work incomplete."
        )
        assert len(fake.requests) == (5 if claim else 7)
        runner = app.state.task_service
        events = [event for event in runner.tasks.tool_events(key) if event.name == "send_email"]
        assert [event.status for event in events] == ([] if claim else ["escalated", "ok"])
        assert len(list((tmp_path / "workspace" / "outbox").glob("*.json"))) == (0 if claim else 1)
        assert len(outcome.deliveries) == (0 if claim else 1)
        assert not any(row.name == "specialist_retry" for row in runner.tasks.trace.events(key))
        if not claim:
            assert outcome.error == "subtask_blocked"
            assert outcome.report_hash is None and outcome.delivery_report_hash is None
            assert (
                "Simulated delivery succeeded. A new execution attempt needs human approval."
            ) in (outcome.warnings)
        client.post("/approvals/" + failure["id"], json={"decision": "reject"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == code
        assert (tmp_path / "workspace" / key / "report.md").read_bytes() == task["result"].encode()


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


def test_post_delivery_exception_requires_human_retry_and_new_sensitive_approval(tmp_path):
    arguments = {**EMAIL, "to": "ops@example.test"}
    exception_message = "Synthetic specialist failure before completion validation"
    app, fake = app_for(
        tmp_path,
        [
            delivery_plan(combined=True),
            write("Accepted upstream maintenance summary"),
            finish(),
            accepted(),
            write("Current attempt report"),
            tool("send_email", **arguments),
            RuntimeError(exception_message),
            write("Current attempt report"),
            tool("send_email", **arguments),
        ],
        max_subtask_retries=1,
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        runner = app.state.task_service
        report = tmp_path / "workspace" / key / "report.md"
        original = report.read_bytes()
        outbox = tmp_path / "workspace" / "outbox"
        (first,) = pending(client, key)
        assert first["trigger"] == "sensitive_tool" and first["subtask_id"] == "s2"
        assert first["proposed_action"] == {
            "tool": "send_email",
            "arguments": arguments,
            "occurrence": "1:2",
        }
        assert not list(outbox.glob("*.json"))
        assert len(fake.requests) == 6

        client.post("/approvals/" + first["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        (failure,) = pending(client, key)
        assert failure["trigger"] == "repeated_subtask_failure" and failure["subtask_id"] == "s2"
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "awaiting_approval" and task["result"] is None
        assert [(step["id"], step["status"]) for step in task["subtasks"]] == [
            ("s1", "done"),
            ("s2", "failed"),
        ]
        outcome = delivery_outcome(client, key)
        assert outcome.status == "failed" and outcome.attempt == outcome.failures == 1
        assert (
            outcome.review is None
            and outcome.report_hash
            == sha256((report.parent / "drafts/s2-1.md").read_bytes()).hexdigest()
        )
        assert outcome.result.output == "" and len(fake.requests) == 7

        (receipt,) = outcome.deliveries
        authorization = receipt.authorization(key, "s2")
        assert (authorization.approval_id, authorization.occurrence) == (first["id"], "1:2")
        assert receipt.arguments.model_dump() == arguments
        assert approved_call(runner.approvals, authorization, SendEmailInput) == first["id"]
        (artifact,) = outbox.glob("*.json")
        assert artifact.name == sha256(first["id"].encode()).hexdigest() + ".json"
        assert json.loads(artifact.read_bytes()) == arguments
        rows = runner.tasks.trace.events(key)
        deliveries = [row for row in rows if row.type == "tool_call" and row.name == "send_email"]
        assert [row.status for row in deliveries] == ["escalated", "ok"]
        assert deliveries[-1].meta["approval_id"] == first["id"]
        assert deliveries[-1].output == receipt.receipt.model_dump()
        (llm_failure,) = [row for row in rows if row.name == "llm_call_failed"]
        assert llm_failure.type == "error" and llm_failure.meta["attempt"] == 1
        assert deliveries[-1].seq < llm_failure.seq
        assert not any(row.name == "specialist_retry" for row in rows)
        assert exception_message not in client.get(f"/tasks/{key}/trace").text
        assert report.read_bytes() == original

        client.post("/approvals/" + failure["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        (second,) = pending(client, key)
        assert second["id"] not in (first["id"], failure["id"])
        assert second["trigger"] == "sensitive_tool" and second["subtask_id"] == "s2"
        assert second["proposed_action"] == {**first["proposed_action"], "occurrence": "2:2"}
        for approval_id in (first["id"], failure["id"], second["id"]):
            key_for_second = replace(authorization, occurrence="2:2", approval_id=approval_id)
            assert approved_call(runner.approvals, key_for_second, SendEmailInput) is None
        deliveries = [row for row in runner.tasks.tool_events(key) if row.name == "send_email"]
        assert [row.status for row in deliveries] == ["escalated", "ok", "escalated"]
        assert len(fake.requests) == 9
        assert list(outbox.glob("*.json")) == [artifact]
        assert report.read_bytes() == original
        assert client.get("/tasks/" + key).json()["status"] == "awaiting_approval"


def test_specialist_exception_without_verified_delivery_uses_normal_retry(tmp_path):
    app, fake = app_for(
        tmp_path,
        [
            delivery_plan(combined=True),
            write("Accepted upstream maintenance summary"),
            finish(),
            accepted(),
            RuntimeError("Synthetic specialist failure before completion validation"),
            write("Current attempt report"),
            tool("send_email", **{**EMAIL, "to": "ops@example.test"}),
        ],
        max_subtask_retries=1,
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = client.get("/approvals", params={"task_id": key}).json()
        assert approval["trigger"] == "sensitive_tool" and approval["status"] == "pending"
        assert approval["proposed_action"]["occurrence"] == "2:2"
        outcome = delivery_outcome(client, key)
        assert (outcome.attempt, outcome.failures) == (2, 1) and not outcome.deliveries
        rows = app.state.task_service.tasks.trace.events(key)
        (retry,) = [row for row in rows if row.name == "specialist_retry"]
        assert retry.meta["attempt"] == 1 and retry.output["next_attempt"] == 2
        deliveries = [row for row in rows if row.type == "tool_call" and row.name == "send_email"]
        assert [row.status for row in deliveries] == ["escalated"]
        assert len(fake.requests) == 7
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))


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
        [
            delivery_plan(ambiguous=True),
            write(),
            finish(),
            accepted(),
            write("Replacement draft"),
            tool("send_email", **EMAIL),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        client.post("/approvals/" + approval["id"], json={"decision": "reject"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "failed" and task["error"] == "required_report_skipped"
        assert task["subtasks"][-1]["status"] == "skipped"
        assert task["result"] == (tmp_path / "workspace" / key / "report.md").read_text()
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))


def test_combined_writer_recovers_from_email_first_and_publishes_after_modify(tmp_path):
    goal = "Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com."
    researcher = dict(
        sub(1, "researcher"),
        inputs=["goal", "tool:web_search"],
        description="Gather information on the three cloud plans from the knowledge pages.",
        expected_output="Detailed descriptions and pricing tiers of the three cloud plans.",
        complexity="medium",
    )
    analyst = dict(
        sub(2, "analyst", [1]),
        inputs=["s1", "tool:calculator"],
        description="Compute the 12-month total cost for a team of 5 users for each of the three cloud plans.",
        expected_output="Cost comparison table and calculations for 12 months with 5 users.",
        complexity="medium",
    )
    writer = dict(
        sub(3, deps=[1, 2]),
        inputs=["s1", "s2", "tool:write_file", "tool:send_email"],
        description="Write a one-page recommendation report based on the plan comparison and cost analysis, and send it via email to team@example.com.",
        expected_output="A finalized one-page recommendation document successfully emailed to team@example.com.",
        complexity="medium",
    )
    app, fake = app_for(
        tmp_path,
        [
            draft(researcher, analyst, writer, goal=goal, confidence=0.95),
            tool("web_search", query="cloud plans"),
            finish("Prices found"),
            accepted(),
            tool("calculator", expression="12*5*12+90"),
            finish("810"),
            accepted(),
            tool("send_email", **EMAIL),
            write("Verified recommendation"),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = client.post("/tasks", json={"goal": goal}).json()["id"]
        drain(client)
        (approval,) = pending(client, key)
        assert approval["proposed_action"]["occurrence"] == "1:3"
        events = app.state.task_service.tasks.tool_events(key)
        refused, gated = [e for e in events if e.name == "send_email"]
        assert refused.status == "error" and refused.output["error"] == "report_not_ready"
        assert refused.output["retryable"] and not refused.meta["charged"]
        assert refused.tokens_in == refused.tokens_out == refused.cost_usd == 0
        assert "report_not_ready" in fake.requests[-2].messages[-1].content
        assert (
            EMAIL["body"] not in refused.model_dump_json()
            and EMAIL["to"] not in refused.model_dump_json()
        )
        assert gated.status == "escalated"
        root = tmp_path / "workspace"
        draft_data = (root / key / "drafts/s3-1.md").read_bytes()
        assert not (root / key / "report.md").exists() and not list(root.glob("outbox/*.json"))
        effective = {**EMAIL, "body": "Owner replacement"}
        client.post(
            "/approvals/" + approval["id"], json={"decision": "modify", "payload": effective}
        ).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "completed" and not pending(client, key)
        assert (root / key / "report.md").read_bytes() == draft_data == task["result"].encode()
        (artifact,) = root.glob("outbox/*.json")
        assert json.loads(artifact.read_bytes()) == effective
        (only,) = client.get("/approvals", params={"task_id": key}).json()
        assert only["id"] == approval["id"]
        assert task["totals"]["tokens_in"] == 10 * len(fake.requests)
        stream = client.get(f"/tasks/{key}/events").text
        assert "report_not_ready" in stream and EMAIL["body"] not in stream


@pytest.mark.parametrize("decision", ["approve", "modify"])
@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_combined_resume_revalidates_proposal_draft(tmp_path, decision, damage):
    saver = InMemorySaver(serde=checkpoint_serializer())
    app, _ = app_for(
        tmp_path, [draft(sub(1, tools=["send_email"])), write(), tool("send_email", **EMAIL)], saver
    )
    with TestClient(app) as client:
        key = submit(client)
        (approval,) = pending(client, key)
    root = tmp_path / "workspace"
    draft_path = root / key / "drafts/s1-1.md"
    if damage == "missing":
        draft_path.rename(draft_path.with_name("s1-2.md"))
    else:
        draft_path.write_bytes(b"Different report")
    app, _ = app_for(tmp_path, [write("Fresh verified draft"), tool("send_email", **EMAIL)], saver)
    with TestClient(app) as client:
        client.post(
            "/approvals/" + approval["id"],
            json={
                "decision": decision,
                **({"payload": {**EMAIL, "body": "changed"}} if decision == "modify" else {}),
            },
        ).raise_for_status()
        drain(client)
        assert not list(root.glob("outbox/*.json"))
        assert client.get("/approvals/" + approval["id"]).json()["status"] == "resolved"
        (fresh,) = pending(client, key)
        assert fresh["id"] != approval["id"] and fresh["proposed_action"]["occurrence"] == "1:4"
        refused = app.state.task_service.tasks.tool_events(key)[-3]
        assert refused.output["error"] == "report_not_ready" and not refused.meta["charged"]
        assert client.get("/tasks/" + key).json()["status"] != "completed"


@pytest.mark.parametrize("ending", ["limit", "false_finish"])
def test_combined_premature_proposals_cannot_bypass_turn_limit_or_finish(tmp_path, ending):
    proposal = tool("send_email", **EMAIL)
    last = proposal if ending == "limit" else finish("Wrote and sent it", email_only=True)
    app, fake = app_for(
        tmp_path,
        [draft(sub(1, tools=["send_email"])), proposal, last],
        max_tool_calls_per_subtask=1,
        max_subtask_retries=0,
    )
    with TestClient(app) as client:
        key = submit(client)
        (failure,) = pending(client, key)
        assert failure["trigger"] == "repeated_subtask_failure"
        errors = app.state.task_service.tasks.tool_events(key)
        assert [e.output["error"] for e in errors] == (
            ["report_not_ready", "tool_call_limit"] if ending == "limit" else ["report_not_ready"]
        )
        assert all(not e.meta["charged"] for e in errors) and len(fake.requests) == 3
        assert not list((tmp_path / "workspace").glob("outbox/*.json"))
        assert not (tmp_path / "workspace" / key / "report.md").exists()


def test_combined_review_revision_preserves_original_delivery(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            write("Original"),
            tool("send_email", **EMAIL),
            finish(),
            rejected(),
            write("Revised"),
            finish(),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit(client)
        (approval,) = pending(client, key)
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "completed" and task["result"].startswith("Revised")
        assert [
            e.status
            for e in app.state.task_service.tasks.tool_events(key)
            if e.name == "send_email"
        ] == ["escalated", "ok"]
        (artifact,) = (tmp_path / "workspace").glob("outbox/*.json")
        assert json.loads(artifact.read_bytes()) == EMAIL


def test_legacy_combined_checkpoint_without_receipt_requires_fresh_proposal(tmp_path, monkeypatch):
    from conductor.tools import executor

    saver = InMemorySaver(serde=checkpoint_serializer())
    invoke = executor.ToolExecutor.invoke

    async def pre_guard(self, context, name, arguments, **options):
        options.pop("draft_matches", None)
        return await invoke(self, context, name, arguments, **options)

    with monkeypatch.context() as old:
        old.setattr(executor.ToolExecutor, "invoke", pre_guard)
        old.setattr(executor, "step_requirements", lambda *_: StepRequirements(delivery=True))
        app, _ = app_for(
            tmp_path, [draft(sub(1, tools=["send_email"])), tool("send_email", **EMAIL)], saver
        )
        with TestClient(app) as client:
            key = submit(client)
            (legacy,) = pending(client, key)
    app, fake = app_for(tmp_path, [write("Fresh report"), tool("send_email", **EMAIL)], saver)
    with TestClient(app) as client:
        client.post("/approvals/" + legacy["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        (fresh,) = pending(client, key)
        assert fresh["id"] != legacy["id"] and fresh["proposed_action"]["occurrence"] == "1:3"
        assert "report_not_ready" in fake.requests[0].messages[-1].content
        assert client.get("/approvals/" + legacy["id"]).json()["status"] == "resolved"
        assert not list((tmp_path / "workspace").glob("outbox/*.json"))


@pytest.mark.parametrize("matching", [True, False])
def test_reconcile_existing_artifact_with_lost_draft(tmp_path, matching):
    saver = InMemorySaver(serde=checkpoint_serializer())
    app, _ = app_for(
        tmp_path, [draft(sub(1, tools=["send_email"])), write(), tool("send_email", **EMAIL)], saver
    )
    with TestClient(app) as client:
        key = submit(client)
        (approval,) = pending(client, key)
        app.state.task_service.fill = lambda: None
        client.post(
            "/approvals/" + approval["id"],
            json={"decision": "modify", "payload": {**EMAIL, "body": "modified"}},
        ).raise_for_status()
    root = tmp_path / "workspace"
    (root / key / "drafts/s1-1.md").unlink()
    outbox = root / "outbox"
    outbox.mkdir()
    artifact = outbox / (sha256(approval["id"].encode()).hexdigest() + ".json")
    artifact.write_bytes(
        json.dumps({**EMAIL, "body": "modified" if matching else "conflict"}).encode()
    )
    original = artifact.read_bytes()
    stat = artifact.stat()
    app, _ = app_for(tmp_path, [finish()], saver)
    with TestClient(app) as client:
        drain(client)
        events = [
            e for e in app.state.task_service.tasks.tool_events(key) if e.name == "send_email"
        ]
        assert [e.status for e in events] == ["escalated", "ok" if matching else "error"]
        assert client.get("/tasks/" + key).json()["error"] == (
            "report_unverified" if matching else "outbox_conflict"
        )
        assert list(outbox.iterdir()) == [artifact] and artifact.read_bytes() == original
        assert artifact.stat().st_mtime_ns == stat.st_mtime_ns
        assert not (root / key / "report.md").exists()


def test_combined_retry_cannot_borrow_previous_attempt_write(tmp_path):
    app, _ = app_for(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            write(),
            blocked(),
            tool("send_email", **EMAIL),
            finish("Wrote and delivered"),
        ],
    )
    with TestClient(app) as client:
        key = submit(client)
        (approval,) = pending(client, key)
        assert approval["trigger"] == "repeated_subtask_failure"
        (event,) = [
            e for e in app.state.task_service.tasks.tool_events(key) if e.name == "send_email"
        ]
        assert event.meta["attempt"] == 2 and event.output["error"] == "report_not_ready"
        assert (tmp_path / "workspace" / key / "drafts/s1-1.md").exists()
        assert not list((tmp_path / "workspace").glob("outbox/*.json"))
