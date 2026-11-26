import json
from dataclasses import replace
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_approval_lifecycle import (
    DELIVERY_CONFIRMATION,
    app_for,
    delivery_plan,
    drain,
    pending,
    submit_delivery,
)
from test_graph import EMAIL, accepted, draft, finish, sub, tool, write
from test_review_graph import rejected
from test_tools_executor import WRITER, approval_for

from conductor.db.approvals import Approvals
from conductor.graph import workflow
from conductor.graph.state import checkpoint_serializer
from conductor.schemas import Plan
from conductor.tools.executor import ToolExecutor


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_report_writer_denial_recovers_before_designated_delivery(tmp_path, decision):
    scoped_args = {**EMAIL, "to": "ops@example.test", "subject": "Maintenance report"}
    app, fake = app_for(
        tmp_path,
        [
            delivery_plan(submitted=True),
            write(
                "Maintenance report. Email support is available at ops@example.test. A later step will deliver this report."
            ),
            tool("send_email", **EMAIL),
            finish("Report written."),
            accepted(),
            tool("send_email", **scoped_args),
            finish(DELIVERY_CONFIRMATION),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        assert approval["subtask_id"] == "s2" and approval["level"] == "approve_action"
        assert approval["proposed_action"]["arguments"] == scoped_args
        assert len(client.get("/approvals", params={"task_id": key}).json()) == 1
        outbox = tmp_path / "workspace" / "outbox"
        assert not outbox.exists()
        events = app.state.task_service.tasks.tool_events(key)
        assert [(e.name, e.status, e.meta["subtask_id"]) for e in events] == [
            ("write_file", "ok", "s1"),
            ("send_email", "error", "s1"),
            ("send_email", "escalated", "s2"),
        ]
        refusal = events[1]
        assert refusal.meta["charged"] is False and "approval_id" not in refusal.meta
        assert refusal.output["error"] == "sensitive_action_out_of_scope"
        assert "Finish the assigned work" in fake.requests[3].messages[-1].content
        schema = fake.requests[2].response_schema.model_json_schema()
        assert "SendEmailRequest" not in json.dumps(schema)
        tools = json.loads(
            fake.requests[2]
            .messages[0]
            .content.split("Allowed tools and argument schemas: ", 1)[1]
            .split("\n", 1)[0]
        )
        assert set(tools) == {"read_file", "write_file"}
        review_context = json.loads(fake.requests[4].messages[1].content.split("\n")[1])
        assert review_context["authorized_delivery_receipts"] == []
        assert review_context["requirements"] == {
            "verified_report": True,
            "authorized_simulated_delivery": False,
        }
        assert "Email support is available at o***@example.test" in review_context["report"]
        assert "A later step will deliver this report" in review_context["report"]
        assert "SendEmailRequest" in json.dumps(
            fake.requests[5].response_schema.model_json_schema()
        )
        path = tmp_path / "workspace" / key / "report.md"
        report = path.read_bytes()
        client.post("/approvals/" + approval["id"], json={"decision": decision}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert (
            task["status"] == "completed" and path.read_bytes() == report == task["result"].encode()
        )
        assert not pending(client, key)
        events = app.state.task_service.tasks.tool_events(key)
        successes = [e for e in events if e.name == "send_email" and e.status == "ok"]
        if decision == "approve":
            (success,) = successes
            (artifact,) = outbox.iterdir()
            assert success.meta["approval_id"] == approval["id"]
            assert artifact.stem == sha256(approval["id"].encode()).hexdigest()
            assert json.loads(artifact.read_bytes()) == scoped_args
            review_context = json.loads(fake.requests[-1].messages[1].content.split("\n")[1])
            assert [r["approval_id"] for r in review_context["authorized_delivery_receipts"]] == [
                approval["id"]
            ]
        else:
            assert not successes and not outbox.exists()
            assert task["subtasks"][1]["status"] == "skipped"
            assert "Human rejected the email" in " ".join(task["warnings"])


def test_false_delivery_claim_enters_review_without_authorized_receipt(tmp_path):
    app, fake = app_for(
        tmp_path,
        [
            draft(sub(1, tools=["write_file"])),
            write("Maintenance report"),
            tool("send_email", **EMAIL),
            finish("I sent the report."),
            rejected(),
        ],
        max_review_cycles=0,
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        review = fake.requests[-1]
        evidence = json.loads(review.messages[1].content.split("\n")[1])
        assert evidence["candidate"]["output"] == "I sent the report."
        assert evidence["authorized_delivery_receipts"] == []
        assert "fail grounded and quote that specific claim" in review.messages[0].content
        (approval,) = pending(client, key)
        assert approval["trigger"] == "low_review_score"
        assert approval["context"]["step"]["review"]["criteria"]["grounded"]["verdict"] == "fail"
        assert not (tmp_path / "workspace" / "outbox").exists()
        assert not (tmp_path / "workspace" / key / "report.md").exists()


@pytest.mark.parametrize("resolved", [False, True])
def test_legacy_out_of_scope_approval_cannot_execute_after_restart(tmp_path, monkeypatch, resolved):
    saver = InMemorySaver(serde=checkpoint_serializer())
    with monkeypatch.context() as old:
        old.setattr(workflow, "WRITER_PROMPT_VERSION", "v2")
        old.setattr(ToolExecutor, "sensitive_eligible", lambda *a: True)
        old.setattr(Approvals, "_sensitive_eligible", staticmethod(lambda *a: True))
        app, _ = app_for(tmp_path, [draft(sub(1)), write(), tool("send_email", **EMAIL)], saver)
        with TestClient(app) as client:
            key = submit_delivery(client)
            (legacy,) = pending(client, key)
            if resolved:
                client.app.state.task_service.fill = lambda: None
                client.post(
                    "/approvals/" + legacy["id"], json={"decision": "approve"}
                ).raise_for_status()
    app, fake = app_for(tmp_path, [], saver)
    with TestClient(app) as client:
        drain(client)
        if resolved:
            task = client.get("/tasks/" + key).json()
            assert task["status"] == "failed" and task["error"] == "sensitive_action_out_of_scope"
            assert client.get("/approvals/" + legacy["id"]).json()["status"] == "resolved"
        else:
            for request in ({"decision": "approve"}, {"decision": "modify", "payload": EMAIL}):
                assert client.post("/approvals/" + legacy["id"], json=request).status_code == 422
            assert pending(client, key) == [legacy]
        assert not fake.requests
        assert not (tmp_path / "workspace" / "outbox").exists()


@pytest.mark.parametrize("scope", ["missing", "wrong-task", "other-subtask"])
def test_executor_rejects_scope_even_with_matching_approval(tmp_path, monkeypatch, scope):
    from test_tools_executor import FIXTURES, NOW, ApprovalRecords, ids

    from conductor.runtime import FixedClock
    from conductor.tools.builtins import register_builtins
    from conductor.tools.fixtures import Fixtures
    from conductor.tools.workspace import Workspace
    from conductor.trace.recorder import InMemoryTraceRecorder

    fixtures = Fixtures(FIXTURES)
    source = ApprovalRecords()
    approved = approval_for(EMAIL)
    source.records = [approved]
    workspace = Workspace(tmp_path / "workspace")
    events = InMemoryTraceRecorder()
    executor = ToolExecutor(
        register_builtins(fixtures, fixtures, workspace),
        events,
        FixedClock(NOW),
        ids(),
        approvals=source,
    )
    if scope != "missing":
        n = 3 if scope == "wrong-task" else 4
        plan = Plan.model_validate_json(draft(sub(n, tools=["send_email"])).text)
        executor.bind_validated_plan("other" if scope == "wrong-task" else "task", plan)
    context = replace(WRITER, approval_id=approved.id, occurrence="1:1")
    import asyncio

    result = asyncio.run(executor.invoke(context, "send_email", {**EMAIL, "eligible": True}))
    assert result.error == "sensitive_action_out_of_scope"
    result = asyncio.run(executor.invoke(context, "send_email", EMAIL))
    assert result.error == "sensitive_action_out_of_scope"
    assert all(
        event.status == "error" and not event.meta["charged"] for event in events.events_for("task")
    )
    assert not (workspace.root / "outbox").exists()
