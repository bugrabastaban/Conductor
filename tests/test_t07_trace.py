import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import count

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from test_approval_lifecycle import drain, pending
from test_graph import EMAIL, accepted, draft, finish, sub, tool, write
from test_task_lifecycle import config

from conductor.api.main import create_app
from conductor.db.models import TraceEventRow
from conductor.llm.base import FakeLLM, LLMRequest, LLMResponse, Message
from conductor.llm.live import LiveCalls, cache_key
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import TaskCreate, TraceType
from conductor.trace.context import TaskTrace
from conductor.trace.cost import charge
from conductor.trace.redaction import safe_trace

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def app_for(root, script, **settings):
    fake = FakeLLM(script)
    app = create_app(
        memory_enabled=False,
        settings=config(root, **settings),
        database_url=f"sqlite:///{(root / 'db').as_posix()}",
        workspace=root / "workspace",
        factory=lambda: fake,
        clock=FixedClock(NOW),
        ids=FixedIdGenerator(f"id-{i}" for i in count()),
    )
    return app, fake


def flatten(nodes):
    return [row for node in nodes for row in [node, *flatten(node["children"])]]


def test_parallel_trace_parents_and_task_sequence(tmp_path):
    class Script:
        def __init__(self):
            self.arrived = set()
            self.both_started = asyncio.Event()
            self.steps = {
                "s1": FakeLLM([tool("web_search", query="cloud plans"), finish("Search complete")]),
                "s2": FakeLLM([tool("calculator", expression="7*6"), finish("42")]),
                "s3": FakeLLM([finish("Independent analysis complete")]),
                "s4": FakeLLM([write(), finish()]),
            }

        async def generate(self, request):
            schema = request.response_schema.__name__
            if schema == "Plan":
                return draft(
                    sub(1, "researcher"),
                    sub(2, "analyst"),
                    sub(3, "analyst"),
                    sub(4, deps=[1, 2, 3]),
                )
            if schema == "ReviewCriteria":
                return accepted()
            job = json.loads(request.messages[1].content.split("\n", 1)[1])
            sid = job["subtask"]["id"]
            if sid in ("s1", "s2") and sid not in self.arrived:
                self.arrived.add(sid)
                if len(self.arrived) == 2:
                    self.both_started.set()
                await self.both_started.wait()
            return await self.steps[sid].generate(request)

    script = Script()
    app = create_app(
        memory_enabled=False,
        settings=config(tmp_path, max_parallel=2),
        database_url=f"sqlite:///{(tmp_path / 'db').as_posix()}",
        workspace=tmp_path / "workspace",
        factory=lambda: script,
        clock=FixedClock(NOW),
        ids=FixedIdGenerator(str(i) for i in count()),
    )
    with TestClient(app) as client:
        key = client.post("/tasks", json={"goal": "Trace parallel search and arithmetic."}).json()[
            "id"
        ]
        drain(client)
        task = client.get(f"/tasks/{key}").json()
        assert task["status"] == "completed"
        result = client.get(f"/tasks/{key}/trace").json()
    assert result["task_id"] == key
    (root,) = result["roots"]
    rows = sorted(flatten([root]), key=lambda row: row["seq"])
    assert root["type"] == "task_created"
    assert [row["seq"] for row in rows] == list(range(1, len(rows) + 1))
    assert not any(row["type"].startswith("memory_") for row in rows)
    calls = [row for row in rows if row["type"] == "llm_call"]
    assert (
        len(calls) == 12 and sum(row["tokens_in"] for row in calls) == task["totals"]["tokens_in"]
    )
    first_wave = [r["seq"] for r in calls if r["meta"].get("subtask_id") in ("s1", "s2")]
    third = [r["seq"] for r in calls if r["meta"].get("subtask_id") == "s3"]
    assert min(third) > max(first_wave)
    assert sum(row["cost_usd"] for row in rows) == pytest.approx(task["totals"]["cost_usd"])
    by_id = {row["id"]: row for row in rows}
    for row in rows:
        if row["type"] in ("llm_call", "tool_call", "review"):
            parent = by_id[row["parent_id"]]
            assert parent["type"] == "node" and parent["meta"]["phase"] == "started"
            assert parent["agent"] == row["agent"]
            assert parent["meta"].get("subtask_id") == row["meta"].get("subtask_id")
            assert parent["task_id"] == row["task_id"]
    branches = [row for row in root["children"] if row["meta"].get("subtask_id") in ("s1", "s2")]
    assert len({row["id"] for row in branches if row["agent"] != "reviewer"}) == 2
    assert {"plan_created", "plan_validated", "review", "task_finished"} <= {
        row["type"] for row in rows
    }


def test_approval_resume_reuses_trace_and_cost_ledger(tmp_path):
    bad = sub(1, tools=["send_email"])
    bad["depends_on"] = ["s1"]
    app, fake = app_for(
        tmp_path,
        [
            draft(bad),
            draft(sub(1, tools=["send_email"])),
            finish(),
            write(),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        key = client.post("/tasks", json={"goal": "Write a report and simulate delivery."}).json()[
            "id"
        ]
        drain(client)
        (approval,) = pending(client, key)
        previous = app.state.task_service.tasks.trace.events(key)
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        events = app.state.task_service.tasks.trace.events(key)
        task = client.get(f"/tasks/{key}").json()
    assert len(fake.requests) == 7
    assert task["status"] == "completed"
    assert task["totals"]["tokens_in"] == 70 and task["totals"]["tokens_out"] == 21
    assert events[: len(previous)] == previous
    assert len({event.id for event in events}) == len(events)
    assert [event.type for event in events].count("approval_requested") == 1
    assert [event.type for event in events].count("approval_resolved") == 1
    assert [event.type for event in events].count("task_created") == 1
    assert [event.type for event in events].count("task_finished") == 1
    assert [event.status for event in events if event.type == "plan_validated"] == ["error", "ok"]
    assert any(event.name == "specialist_retry" for event in events)
    assert [event.status for event in events if event.name == "send_email"] == ["escalated", "ok"]


def test_concurrent_trace_writes_and_cross_task_parent_rejected(tmp_path):
    app, _ = app_for(tmp_path, [])
    with TestClient(app):
        repo = app.state.task_service.tasks
        one = repo.create(TaskCreate(goal="Concurrent trace test one.")).id
        two = repo.create(TaskCreate(goal="Concurrent trace test two.")).id
        parent = repo.trace.root(one)
        events = [repo.event(one, TraceType.NODE, "probe", parent_id=parent) for _ in range(16)]
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(repo.record, events))
        assert [event.seq for event in repo.trace.events(one)] == list(range(1, 18))
        with pytest.raises(ValueError, match="Invalid trace parent"):
            repo.record(repo.event(two, TraceType.NODE, "probe", parent_id=parent))
        assert len(repo.trace.events(two)) == 1


def test_pricing_distinguishes_zero_missing_and_cached():
    g = charge("gemini-3.5-flash-lite", 1_000_000, 1_000_000)
    assert g.cost_usd == pytest.approx(2.8) and not g.estimated
    assert charge("openai/gpt-oss-120b", 1_000_000, 1_000_000).cost_usd == pytest.approx(0.75)
    fallback = charge("gemini-3.5-flash-lite", None, None, prompt="12345", response="東京")
    assert (fallback.tokens_in, fallback.tokens_out, fallback.estimated, fallback.incomplete) == (
        2,
        2,
        True,
        False,
    )
    zero = charge("gemini-3.5-flash-lite", 0, 0, prompt="ignored", response="ignored")
    assert zero.cost_usd == 0 and not zero.incomplete and not zero.estimated
    assert charge("unknown-model", 8, 8).unknown_model
    cached = charge("gemini-3.5-flash-lite", 800, 900, cached=True)
    assert (cached.tokens_in, cached.tokens_out, cached.cost_usd) == (0, 0, 0)


def test_real_rebill_distinct_from_replay_and_estimates(tmp_path):
    app, _ = app_for(tmp_path, [])
    with TestClient(app) as client:
        repo = app.state.task_service.tasks
        key = repo.create(TaskCreate(goal="Check the durable token accounting.")).id
        trace = TaskTrace(repo.trace, key, repo.clock, repo.ids, lambda: 0)
        layer = LiveCalls(tmp_path / "billing-cache", {"gemini": 100})
        model = "unpriced-secret-model"
        req = LLMRequest(model=model, messages=[Message(role="user", content="hello")])
        fake = FakeLLM(
            [LLMResponse(text="world"), LLMResponse(text="world", tokens_in=3, tokens_out=0)]
        )

        async def test_calls():
            for _ in range(2):
                with trace.node("plan", "same", agent="supervisor"):
                    await layer.generate("gemini", req, lambda: fake)
            # A future cache miss genuinely bills again, even for the same logical turn.
            (layer.cache_dir / f"{cache_key('gemini', req)}.json").unlink()
            with trace.node("plan", "same", agent="supervisor"):
                await layer.generate("gemini", req, lambda: fake)
            with trace.node("plan", "distinct", agent="supervisor"):
                await layer.generate("gemini", req, lambda: fake)

        client.portal.call(test_calls)
        events = repo.trace.events(key)
        calls = [event for event in events if event.type == "llm_call"]
        assert len(fake.requests) == 2 and len(calls) == 3
        assert [event.meta["cached"] for event in calls] == [False, False, True]
        assert calls[0].meta["tokens_estimated"] and calls[0].tokens_out == 2
        assert calls[1].tokens_in == 3 and calls[1].tokens_out == 0
        assert calls[2].tokens_in == calls[2].tokens_out == calls[2].latency_ms == 0
        assert sum(event.name == "unpriced_model" for event in events) == 2
        assert sum(event.cost_usd for event in calls) == 0


def test_masking_nested_serialized_payloads_and_truncation():
    mailbox = "trace-private@example.test"
    secret = "fixture-token-without-prefix"
    body = "raw-email-content" * 100
    inner = {"to": mailbox, "subject": secret, "body": body}
    original = {
        "messages": [{"content": "BEGIN\n" + json.dumps({"arguments_json": json.dumps(inner)})}]
    }
    masked = json.dumps(safe_trace(original, [secret]))
    assert mailbox not in masked and secret not in masked and body[:32] not in masked
    assert original["messages"][0]["content"].count(secret) == 1
    for content in (
        'send_email arguments: {"body": "rejected\n' + body,
        "body: " + body + ' ["' + body + '"]',
        r"Goal (JSON data)" + "\n" + r'"\u0074race-private@example.test"',
    ):
        cleaned = json.dumps(safe_trace(content))
        assert mailbox not in cleaned and body[:32] not in cleaned
    sample = safe_trace({"content": "snow 雪 " * 1100, "secret": secret}, [secret])
    assert sample["truncated"] is True and len(json.dumps(sample)) <= 4000
    assert json.loads(json.dumps(sample)) == sample


def test_new_trace_masks_model_and_tool_payloads_without_changing_execution(tmp_path, caplog):
    secret = "configured-secret-for-trace"
    address = "protected-person@example.test"
    body = "preserve approved body " * 30
    args = {"to": address, "subject": secret, "body": body}
    script = FakeLLM(
        [
            draft(sub(1, tools=["send_email"])),
            write(f"Contact {address}"),
            tool("send_email", **args),
            finish(f"Approved task used {secret}"),
            accepted(),
        ]
    )
    cfg = config(tmp_path).model_copy(update={"gemini_api_key": SecretStr(secret)})
    app = create_app(
        memory_enabled=False,
        settings=cfg,
        database_url=f"sqlite:///{(tmp_path / 'db').as_posix()}",
        workspace=tmp_path / "workspace",
        factory=lambda: script,
        clock=FixedClock(NOW),
        ids=FixedIdGenerator(str(i) for i in count()),
    )
    with TestClient(app) as client:
        key = client.post(
            "/tasks", json={"goal": f"Write for {address} and protect {secret}."}
        ).json()["id"]
        drain(client)
        (record,) = pending(client, key)
        assert record["proposed_action"]["arguments"] == args
        client.post("/approvals/" + record["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        assert client.get(f"/tasks/{key}").json()["status"] == "completed"
        (artifact,) = (tmp_path / "workspace" / "outbox").iterdir()
        assert json.loads(artifact.read_bytes()) == args
        with app.state.sessions() as session:
            raw = "\n".join(
                json.dumps(
                    [row.input, row.output, row.meta, row.agent, row.name, row.prompt_version]
                )
                for row in session.scalars(select(TraceEventRow))
            )
        sse = client.get(f"/tasks/{key}/events").text
    for text in (raw, sse, caplog.text):
        assert address not in text and secret not in text and body[:48] not in text
