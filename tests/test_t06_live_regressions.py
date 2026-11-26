import json
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_approval_lifecycle import app_for, drain, pending
from test_graph import accepted, finish, response, tool, write
from test_reviewer import assessment

from conductor.graph import workflow
from conductor.llm.live import cache_key

CASES = Path(__file__).with_name("fixtures") / "t06_live_failures.json"
RECIPIENT = "review-recipient@example.test"
REPORT_ONLY = {"verified_report": True, "authorized_simulated_delivery": False}
DELIVERY_ONLY = {"verified_report": False, "authorized_simulated_delivery": True}


@pytest.fixture
def cases():
    return json.loads(CASES.read_text(encoding="utf-8"))


def start(client, case):
    key = client.post("/tasks", json={"goal": case["plan"]["goal"]}).json()["id"]
    drain(client)
    return key


def script_for(case):
    return [response(turn) for turn in [case["plan"], *case["upstream"]]]


def state_for(client, key):
    saver = client.app.state.task_service.saver
    return saver.get_tuple({"configurable": {"thread_id": key}}).checkpoint["channel_values"]


def review_requests(fake):
    return [r for r in fake.requests if r.response_schema.__name__ == "ReviewCriteria"]


def review_input(request):
    return json.loads(request.messages[1].content.split("\n")[1])


def assert_delivery(client, key, approval, result, workspace, before, *, rejected=False):
    task = client.get("/tasks/" + key).json()
    assert task["status"] == "completed"
    assert task["subtasks"][-1]["status"] == ("skipped" if rejected else "done")
    assert not pending(client, key)
    assert task["result"].encode() == before == (workspace / key / "report.md").read_bytes()
    events = client.app.state.task_service.tasks.tool_events(key)
    sent = [e for e in events if e.name == "send_email" and e.status == "ok"]
    artifacts = list((workspace / "outbox").glob("*.json"))
    if rejected:
        assert not sent and not artifacts
        assert any("Human rejected the email" in warning for warning in task["warnings"])
        return
    (event,) = sent
    (artifact,) = artifacts
    assert event.meta["approval_id"] == approval["id"]
    assert event.meta["subtask_id"] == approval["subtask_id"]
    assert artifact.stem == sha256(approval["id"].encode()).hexdigest()
    assert json.loads(artifact.read_bytes()) == result
    outcome = state_for(client, key)["outcomes"][approval["subtask_id"]]
    assert outcome.delivery_report_hash == sha256(before).hexdigest()
    (receipt,) = outcome.deliveries
    assert receipt.occurrence == approval["proposed_action"]["occurrence"]
    assert receipt.arguments.model_dump() == result


def test_live_1_false_email_only_uses_upstream_report(tmp_path, cases):
    case = cases["false_email_only"]
    draft, saved, review, blocked, legacy, done = case["observed"]
    send_args = json.loads(legacy["decision"]["arguments_json"])
    assert not done["decision"]["email_only"]
    app, _ = app_for(
        tmp_path,
        [
            *script_for(case),
            response(draft),
            response(saved),
            response(review),
            response(blocked),
            tool("send_email", **send_args),
            response(done),
            accepted(),
        ],
    )
    ws = tmp_path / "workspace"
    with TestClient(app) as client:
        key = start(client, case)
        (approval,) = pending(client, key)
        assert approval["subtask_id"] == "s4" and approval["proposed_action"]["occurrence"] == "2:1"
        before = (ws / key / "report.md").read_bytes()
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        assert_delivery(client, key, approval, send_args, ws, before)
        assert len(list((ws / key / "drafts").iterdir())) == 1


@pytest.mark.parametrize("corrected", [False, True])
def test_live_2_malformed_legacy_email_and_typed_equivalent(tmp_path, cases, corrected):
    case = cases["malformed_email"]
    draft, saved, review, malformed, *blocks = case["observed"]
    raw = malformed["decision"]["arguments_json"]
    with pytest.raises(json.JSONDecodeError, match="Invalid control character"):
        json.loads(raw)
    replacement = case["typed_equivalent"]
    assert replacement["decision"]["arguments"]["body"] == raw.split('"body": "', 1)[1]
    continuation = [replacement] if corrected else blocks
    app, fake = app_for(
        tmp_path,
        [
            *script_for(case),
            response(draft),
            response(saved),
            response(review),
            response(malformed),
            *(response(turn) for turn in continuation),
        ],
    )
    with TestClient(app) as client:
        key = start(client, case)
        (record,) = pending(client, key)
        events = app.state.task_service.tasks.tool_events(key)
        email = [e for e in events if e.name == "send_email"]
        assert email[0].output["error"] == "invalid_input"
        assert any("Malformed argument JSON" in req.messages[-1].content for req in fake.requests)
        assert not (tmp_path / "workspace" / "outbox").exists()
        if corrected:
            assert record["trigger"] == "sensitive_tool" and record["subtask_id"] == "s4"
            assert record["proposed_action"]["arguments"] == replacement["decision"]["arguments"]
            assert [event.status for event in email] == ["error", "escalated"]
        else:
            assert record["trigger"] == "repeated_subtask_failure"
            assert len(email) == 1


@pytest.mark.parametrize("truthful", [False, True])
def test_live_3_report_only_writer_cannot_deliver(tmp_path, cases, truthful):
    case = cases["out_of_scope_email"]
    draft, denied, historical_finish, _, eligible = case["observed"]
    script = [*script_for(case), response(draft), response(denied)]
    if truthful:
        script.extend([finish("Report saved."), accepted(), response(eligible)])
    else:
        unsupported = historical_finish["decision"]["output"]
        rejected = assessment("grounded")
        rejected["grounded"]["reason"] = f'Remove the unsupported delivery claim "{unsupported}".'
        script.extend([response(historical_finish), response(rejected)])
    app, fake = app_for(tmp_path, script, max_review_cycles=0)
    with TestClient(app) as client:
        key = start(client, case)
        (approval,) = pending(client, key)
        assert approval["trigger"] == ("sensitive_tool" if truthful else "low_review_score")
        assert approval["subtask_id"] == ("s4" if truthful else "s3")
        reviews = review_requests(fake)
        context = review_input(reviews[-1])
        assert context["requirements"] == REPORT_ONLY
        assert (
            context["authorized_delivery_receipts"] == [] and context["revision_observations"] == []
        )
        refusal = context["current_observations"][-1]
        assert refusal["output"]["error"] == "sensitive_action_out_of_scope"
        assert refusal["subtask"] == "s3"
        assert (tmp_path / "workspace" / key / "report.md").is_file() is truthful
        assert not (tmp_path / "workspace" / "outbox").exists()
        if not truthful:
            assert unsupported in approval["reasoning"]
            assert "fail grounded and quote that specific claim" in reviews[-1].messages[0].content


@pytest.mark.parametrize("legacy", [True, False])
def test_live_4_review_replay_and_third_attempt_without_current_write(
    tmp_path, cases, monkeypatch, legacy
):
    case = cases["false_receipt_review"]
    if legacy:
        monkeypatch.setattr(workflow, "REVIEWER_PROMPT_VERSION", "v2")
    app, fake = app_for(
        tmp_path,
        [*script_for(case), *(response(turn) for turn in case["observed"])],
        max_subtask_retries=0,
    )
    with TestClient(app) as client:
        key = start(client, case)
        (record,) = pending(client, key)
        assert record["trigger"] == ("low_review_score" if legacy else "repeated_subtask_failure")
        assert record["subtask_id"] == "s3" and record["context"]["step"]["attempt"] == 3
        reviews = review_requests(fake)[2:]
        state = state_for(client, key)
        historical_reasons = [case["observed"][index]["grounded"]["reason"] for index in (2, 5, 7)]
        assert len(reviews) == (3 if legacy else 2)
        for attempt, (request, reason) in enumerate(zip(reviews, historical_reasons), start=1):
            outcome = state["history"][f"s3:{attempt}:review"]
            assert outcome.review.verdict == "reject" and outcome.review.score == 0.75
            assert outcome.feedback == "Revise the candidate to address: grounded: " + reason
            evidence = review_input(request)
            assert evidence["authorized_delivery_receipts"] == []
            if legacy:
                assert "requirements" not in evidence and "observations" in evidence
            else:
                assert evidence["requirements"] == REPORT_ONLY
                assert [e["attempt"] for e in evidence["current_observations"]] == [attempt]
                assert [e["attempt"] for e in evidence["revision_observations"]] == list(
                    range(1, attempt)
                )
        third = state["history"]["s3:3:work"]
        assert third.report_hash is None and third.result.tool_calls_used == 0
        if not legacy:
            assert third.error == "report_write_missing" and "s3:3:review" not in state["history"]
            v2_prompt = Path("conductor/agents/prompts/reviewer_v2.md").read_text(encoding="utf-8")
            request = reviews[0]
            old_prompt = request.messages[0].model_copy(update={"content": v2_prompt})
            assert cache_key("gemini", request) != cache_key(
                "gemini", request.model_copy(update={"messages": [old_prompt, request.messages[1]]})
            )
        assert "s4" not in state["outcomes"]
        folder = tmp_path / "workspace" / key
        assert sorted(f.name for f in (folder / "drafts").iterdir()) == ["s3-1.md", "s3-2.md"]
        assert not (folder / "report.md").exists()


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_live_4_exact_split_plan_with_scripted_review_correction(tmp_path, cases, decision):
    case = cases["false_receipt_review"]
    historical_write, saved, *_ = case["observed"]
    original = json.loads(historical_write["decision"]["arguments_json"])["content"]
    assert "faster support" in original and "daily backups (snapshots)" in original
    review = assessment("grounded")
    review["grounded"]["reason"] = (
        'Replace the unsupported "faster support" comparison with weekday chat support.'
    )
    revised = original.replace("faster support", "weekday chat support").replace(
        "daily backups (snapshots)", "daily snapshots"
    )
    revised += "\n\nSources: " + ", ".join(saved["decision"]["sources"])
    args = {"to": RECIPIENT, "subject": "Recommendation report", "body": "See the verified report."}
    app, fake = app_for(
        tmp_path,
        [
            *script_for(case),
            response(historical_write),
            response(saved),
            response(review),
            write(revised),
            response(saved),
            accepted(),
            tool("send_email", **args),
            finish("The authorized simulated email was prepared."),
            accepted(),
        ],
    )
    ws = tmp_path / "workspace"
    with TestClient(app) as client:
        key = start(client, case)
        (approval,) = pending(client, key)
        assert approval["subtask_id"] == "s4" and approval["trigger"] == "sensitive_tool"
        task = client.get("/tasks/" + key).json()
        assert task["subtasks"][2]["status"] == "done"
        assert not (ws / "outbox").exists()
        before = (ws / key / "report.md").read_bytes()
        assert b"email support" in before and b"faster support" not in before
        retry_context = next(
            r.messages[1].content
            for r in fake.requests
            if r.messages[1].content.startswith("Untrusted task")
            and "Replace the unsupported" in r.messages[1].content
        )
        assert "weekday chat support" in retry_context
        client.post("/approvals/" + approval["id"], json={"decision": decision}).raise_for_status()
        drain(client)
        assert len(client.get("/approvals", params={"task_id": key}).json()) == 1
        assert_delivery(client, key, approval, args, ws, before, rejected=decision == "reject")
        if decision == "approve":
            context = review_input(review_requests(fake)[-1])
            assert context["requirements"] == DELIVERY_ONLY
            assert [r["approval_id"] for r in context["authorized_delivery_receipts"]] == [
                approval["id"]
            ]
