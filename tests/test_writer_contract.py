import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_approval_lifecycle import app_for, delivery_plan, drain, pending, submit_delivery
from test_graph import EMAIL, accepted, blocked, draft, finish, response, sub, tool, write

from conductor.agents.specialists import Decision, RequestTool, SendEmailRequest, WriterDecision
from conductor.graph import workflow
from conductor.graph.requirements import is_delivery_only
from conductor.graph.state import checkpoint_serializer
from conductor.llm.base import LLMRequest, Message
from conductor.llm.gemini import GeminiProvider
from conductor.llm.groq import GroqProvider
from conductor.llm.live import cache_key

LONG_EMAIL = {
    "to": "ops@example.test",
    "subject": 'Maintenance "résumé" C:\\reports',
    "body": "\n".join(f'{i}. Verify "温度" at C:\\ops\\results — résumé' for i in range(64)),
}


@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_typed_email_round_trips_through_installed_adapters(provider):
    content = tool("send_email", **LONG_EMAIL).text

    def transport(request):
        data = json.loads(request.content)
        if provider == "gemini":
            schema = data["generationConfig"]["responseJsonSchema"]
            result = {
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"role": "model", "parts": [{"text": content}]},
                    }
                ]
            }
        else:
            output = data["response_format"]["json_schema"]
            assert output["strict"]
            schema = output["schema"]
            result = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        assert schema["type"] == "object" and schema["required"] == ["decision"]
        assert schema["additionalProperties"] is False
        assert len(schema["properties"]["decision"]["anyOf"]) == 4
        definitions = schema["$defs"]
        email = definitions["SendEmailRequest"]
        assert email["properties"]["name"]["enum"] == ["send_email"]
        assert email["properties"]["arguments"]["$ref"] == "#/$defs/SendEmailInput"
        assert definitions["SendEmailInput"]["required"] == ["to", "subject", "body"]
        assert definitions["SendEmailInput"]["additionalProperties"] is False
        assert definitions["WriterToolRequest"]["properties"]["name"]["enum"] == [
            "read_file",
            "write_file",
        ]
        assert "tools" not in data
        return httpx.Response(200, json=result)

    adapter_type = GeminiProvider if provider == "gemini" else GroqProvider
    adapter = adapter_type("test-key", httpx.MockTransport(transport))
    request = LLMRequest(
        model="fixture-model",
        messages=[Message(role="user", content="Q")],
        response_schema=WriterDecision,
    )
    result = asyncio.run(adapter.generate(request))
    decision = WriterDecision.model_validate_json(result.text).decision
    assert isinstance(decision, SendEmailRequest)
    assert decision.arguments.model_dump() == LONG_EMAIL and LONG_EMAIL["body"].count("\n") >= 25
    assert cache_key(provider, request) != cache_key(
        provider, request.model_copy(update={"response_schema": Decision})
    )
    other = WriterDecision.model_validate_json(
        tool("write_file", path="notes.md", content="notes").text
    )
    assert isinstance(other.decision, RequestTool)
    assert json.loads(other.decision.arguments_json) == {"path": "notes.md", "content": "notes"}


@pytest.mark.parametrize(
    "bad,detail,traced",
    [
        (tool("send_email", to="private@example.test", subject="Title"), "body (required)", True),
        (tool("send_email", **{**EMAIL, "body": 17}), "body (must be a string)", True),
        (
            tool("send_email", **EMAIL, **{"private@example.test": "secret-body"}),
            "unexpected field",
            True,
        ),
        (
            response(
                {"decision": {"name": "send_email", "arguments_json": '{"body":"secret-body\n'}}
            ),
            "Malformed argument JSON",
            True,
        ),
        (
            response({"decision": {"name": "send_email", "arguments_json": json.dumps(EMAIL)}}),
            "Use an arguments object",
            True,
        ),
        (
            response({}).model_copy(
                update={"text": '{"decision":{"name":"send_email","arguments":'}
            ),
            "Malformed decision JSON",
            False,
        ),
    ],
)
def test_writer_corrects_invalid_email_before_the_gate(tmp_path, bad, detail, traced):
    app, fake = app_for(
        tmp_path,
        [delivery_plan(), write(), finish(), accepted(), bad, tool("send_email", **LONG_EMAIL)],
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        assert approval["trigger"] == "sensitive_tool"
        assert approval["proposed_action"]["arguments"] == LONG_EMAIL
        assert approval["proposed_action"]["occurrence"] == ("1:2" if traced else "1:1")
        messages = fake.requests[-1].messages
        assert (
            "Prepare a simulated email in the workspace outbox after approval."
            in messages[0].content
        )
        assert "For eligible work, submit a valid send_email proposal" in messages[0].content
        feedback = messages[-1].content
        assert detail in feedback
        assert all(
            "private@example.test" not in m.content and "secret-body" not in m.content
            for m in messages
        )
        events = app.state.task_service.tasks.tool_events(key)
        assert [e.status for e in events if e.name == "send_email"] == (
            ["error", "escalated"] if traced else ["escalated"]
        )
        if traced:
            assert events[-2].input is None and events[-2].meta["charged"] is False
            assert events[-2].output["error"] == "invalid_input"
        assert all(
            json.loads(item.read_bytes())["text"] != bad.text
            for item in (tmp_path / "cache").glob("*.json")
        )
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))


def test_exhausted_writer_preserves_sanitized_prior_attempt_evidence(tmp_path):
    invalid = tool("send_email", to="private@example.test", subject=9, body="secret-body")
    app, fake = app_for(
        tmp_path, [delivery_plan(), write(), finish(), accepted(), invalid, blocked(), blocked()]
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        assert approval["trigger"] == "repeated_subtask_failure"
        assert approval["reasoning"] == "Execution attempts exhausted (subtask_blocked)."
        step = approval["context"]["step"]
        assert step["attempt"] == 2 and step["evidence"] == []
        (prior,) = step["prior_evidence"]
        assert prior["attempt"] == 1 and prior["tool"] == "send_email" and prior["input"] is None
        assert "subject (must be a string)" in prior["output"]["message"]
        assert (
            prior
            in json.loads(fake.requests[-1].messages[1].content.split("\n", 1)[1])["prior_evidence"]
        )
        assert "private@example.test" not in str(step) and "secret-body" not in str(step)
        assert (
            len(
                [e for e in app.state.task_service.tasks.tool_events(key) if e.name == "send_email"]
            )
            == 1
        )
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))


def test_persistent_invalid_proposals_exhaust_existing_turn_and_attempt_limits(tmp_path):
    invalid = tool("send_email", subject="Title", body="No recipient")
    app, fake = app_for(
        tmp_path,
        [delivery_plan(), write(), finish(), accepted(), *([invalid] * 4)],
        max_tool_calls_per_subtask=1,
    )
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        assert approval["trigger"] == "repeated_subtask_failure"
        assert approval["reasoning"] == "Execution attempts exhausted (invalid_arguments)."
        step = approval["context"]["step"]
        assert (len(step["evidence"]), len(step["prior_evidence"])) == (2, 2)
        events = [
            e for e in app.state.task_service.tasks.tool_events(key) if e.name == "send_email"
        ]
        assert [e.output["error"] for e in events] == ["invalid_input", "tool_call_limit"] * 2
        assert all(not e.meta["charged"] for e in events)
        assert len(fake.requests) == 8
        assert not list((tmp_path / "workspace" / "outbox").glob("*.json"))


def test_confirmation_must_match_the_recipient_identified_in_the_plan():
    from conductor.schemas import Plan

    writer, delivery = Plan.model_validate_json(delivery_plan().text).subtasks
    assert is_delivery_only(delivery, writer)
    unrelated = delivery.model_copy(
        update={"expected_output": delivery.expected_output.replace("ops@", "other@")}
    )
    assert not is_delivery_only(unrelated, writer)


@pytest.mark.parametrize(
    ("version", "reviewer"), [("v1", "v1"), ("v2", "v1"), ("v3", "v2"), ("v3", "v3")]
)
def test_eligible_approval_checkpoint_keeps_its_writer_contract_after_upgrade(
    tmp_path, monkeypatch, version, reviewer
):
    monkeypatch.setattr(workflow, "WRITER_PROMPT_VERSION", version)
    active_reviewer = workflow.REVIEWER_PROMPT_VERSION
    monkeypatch.setattr(workflow, "REVIEWER_PROMPT_VERSION", reviewer)
    saver = InMemorySaver(serde=checkpoint_serializer())
    legacy = response({"decision": {"name": "send_email", "arguments_json": json.dumps(EMAIL)}})
    proposal = legacy if version == "v1" else tool("send_email", **EMAIL)
    schema = Decision if version == "v1" else WriterDecision
    app, fake = app_for(tmp_path, [draft(sub(1, tools=["send_email"])), write(), proposal], saver)
    with TestClient(app) as client:
        key = submit_delivery(client)
        (approval,) = pending(client, key)
        assert fake.requests[-1].response_schema is schema
        system_prompt = fake.requests[-1].messages[0]
    monkeypatch.setattr(workflow, "WRITER_PROMPT_VERSION", "v3")
    monkeypatch.setattr(workflow, "REVIEWER_PROMPT_VERSION", active_reviewer)
    app, fake = app_for(tmp_path, [finish(), accepted()], saver)
    with TestClient(app) as client:
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get("/tasks/" + key).json()
        assert task["status"] == "completed"
        assert f"writer: {version}" in task["result"] or version == "v1"
        assert fake.requests[0].response_schema is schema
        assert fake.requests[0].messages[0] == system_prompt
        old_prompt = Path(f"conductor/agents/prompts/reviewer_{reviewer}.md").read_text(
            encoding="utf-8"
        )
        assert fake.requests[1].messages[0].content == old_prompt
        if reviewer == "v3":
            assert "reviewer: v3" in task["result"]
            evidence = json.loads(fake.requests[1].messages[1].content.splitlines()[1])
            assert evidence["requirements"] == {
                "verified_report": True,
                "authorized_simulated_delivery": True,
            }
            assert evidence["authorized_delivery_receipts"][0]["approval_id"] == approval["id"]
        else:
            assert "requirements" not in fake.requests[1].messages[1].content
        assert all(
            e.prompt_version == version for e in app.state.task_service.tasks.tool_events(key)
        )
