import asyncio
import json
import logging
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from traceback import format_exception

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.orm import sessionmaker
from test_graph import draft, sub

from conductor.agents.specialists import Decision, ReportWriterDecision, WriterDecision
from conductor.config.settings import Settings
from conductor.db.session import create_tables, make_engine
from conductor.db.tasks import Tasks
from conductor.llm.base import (
    FakeLLM,
    LLMRequest,
    LLMResponse,
    Message,
    ProviderError,
    StructuredOutputError,
)
from conductor.llm.gemini import GeminiProvider
from conductor.llm.groq import GroqProvider
from conductor.llm.live import LiveCalls, cache_key
from conductor.memory.embedding import FakeEmbedding
from conductor.memory.service import Extraction
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import Plan, ReviewCriteria, TaskCreate
from conductor.trace.context import TaskTrace
from eval import run_provider_comparison as runner
from eval.common import IndexedCalls, judge_config
from eval.comparison_journal import Journal, encode
from eval.comparison_metrics import dispatch_metrics
from eval.comparison_quota import QuotaStopped, WindowQuota
from eval.judge import judgment_request
from eval.run_memory import comparison_request, format_identity
from eval.run_tasks import scenario


@pytest.fixture(scope="module")
def corpus():
    return runner.Corpus.frozen()


@pytest.fixture
def cfg():
    return Settings.model_construct(
        eval_mode="live",
        gemini_api_key=SecretStr("offline-placeholder"),
        groq_api_key=SecretStr("offline-placeholder"),
        groq_rpm=3,
    )


def test_frozen_scopes_and_reciprocal_judges(corpus, cfg):
    a = runner.setup_config(cfg, "A")
    b = runner.setup_config(cfg, "B")
    assert a.llm_model == judge_config(b).llm_model == "gemini-3.5-flash-lite"
    assert b.llm_model == judge_config(a).llm_model == "openai/gpt-oss-120b"
    for index in (0, 1, 2):
        both = runner.Selection("A", "tasks", index, "all")
        first = runner.Selection("B", "tasks", index, "first")
        second = runner.Selection("B", "tasks", index, "second")
        assert (
            corpus.ids(first) + corpus.ids(second) == corpus.ids(both) == [*corpus.dev, runner.PAIR]
        )
        assert corpus.ids(second)[-3:-1] == list(corpus.pair)
        assert runner.request_estimate(corpus, both, corpus.ids(both)) == {
            "gemini": 300,
            "groq": 18,
        }
        assert runner.request_estimate(corpus, first, corpus.ids(first)) == {
            "groq": 150,
            "gemini": 7,
        }
        assert runner.request_estimate(corpus, second, corpus.ids(second)) == {
            "groq": 150,
            "gemini": 11,
        }
    for invalid in (
        runner.Selection("A", "tasks", 3, "all"),
        runner.Selection("A", "tasks", 0, "test"),
        runner.Selection("B", "tasks", 0, "all"),
        runner.Selection("A", "calibration", 1, "all"),
    ):
        with pytest.raises(ValueError):
            corpus.ids(invalid)


def test_dry_run_creates_no_campaign(monkeypatch, tmp_path, capsys):
    root = tmp_path / "comparison"
    monkeypatch.setattr(
        "sys.argv",
        [
            "comparison",
            "collect",
            "--campaign",
            str(root),
            "--setup",
            "B",
            "--kind",
            "tasks",
            "--run-index",
            "2",
            "--segment",
            "second",
            "--dry-run",
        ],
    )
    monkeypatch.setenv("EVAL_MODE", "replay")
    monkeypatch.setenv("GROQ_RPM", "3")
    runner.main()
    out = capsys.readouterr().out
    assert "groq: 150" in out and "gemini: 11" in out
    assert '"run_index": 2' in out and "memory_pair-002" in out
    assert not root.exists()


def test_claim_refuses_existing_storage(tmp_path):
    root = tmp_path / "campaign"
    Journal.create(root, {"git": "fixture"})
    key = "A/tasks/1/fixture"
    artifact = root / "cells" / key / "cache" / "original.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"original")
    with closing(Journal(root)) as journal:
        window, _ = journal.begin({}, [key], resume=False)
        with pytest.raises(ValueError, match="already exists"):
            journal.claim(window, key)
        assert journal.cells() == []
    assert artifact.read_bytes() == b"original"


def test_window_requires_confirmed_headroom(corpus, cfg):
    sel = runner.Selection("B", "tasks", 0, "first")
    estimate = runner.request_estimate(corpus, sel, corpus.ids(sel))
    with pytest.raises(ValueError, match="below the remaining"):
        runner.window_limits(cfg, sel, estimate, {"groq": 149, "gemini": 7}, {"groq": 120000}, 6000)
    with pytest.raises(ValueError, match="token allowance"):
        runner.window_limits(cfg, sel, estimate, estimate, {}, 6000)
    assert runner.window_limits(cfg, sel, estimate, estimate, {"groq": 120000}, 6000) == {
        "groq": 6000
    }


@pytest.mark.parametrize("matched", [True, False])
def test_rail_arms_use_fresh_separate_cache_and_capture_real_planner(
    tmp_path, monkeypatch, corpus, cfg, matched
):
    sel = runner.Selection("A", "tasks", 2, "all")
    off, on = corpus.pair
    task = corpus.dev[on]
    lesson = task.memory_seed[0].text
    embedding = FakeEmbedding({task.goal: [1, 0], lesson: [1, 0] if matched else [0, 1]})
    monkeypatch.setattr(runner, "offline_embedding", lambda config: embedding)
    requests = []

    async def fake_scenario(*args, **kwargs):
        provider = FakeLLM([draft(sub(1), goal=task.goal, confidence=0.1)])
        row = await scenario(*args, **kwargs, factory=lambda: provider)
        requests.extend(provider.requests)
        return row

    monkeypatch.setattr(runner, "scenario", fake_scenario)
    calls = IndexedCalls(tmp_path / "unused", cfg.provider_rpm)

    async def both():
        return [
            await runner.observe(corpus, sel, item, cfg, calls, tmp_path / item, {})
            for item in (off, on)
        ]

    a, b = asyncio.run(both())
    assert a["memory"]["retrieval_events"] == a["memory"]["extraction_calls"] == 0
    assert b["memory_hit"] is matched
    assert all(row["usage"]["cached"] == 0 and row["run_index"] == 2 for row in (a, b))
    assert [r.run_index for r in requests] == [2, 2]
    assert (lesson in requests[1].messages[-1].content) is matched
    assert lesson not in requests[0].messages[-1].content
    paths = [{p.name for p in (tmp_path / item / "cache").glob("*.json")} for item in (off, on)]
    assert all(paths)
    assert (paths[0] == paths[1]) is (not matched)


class Ticks:
    now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def test_reservation_accounts_for_inflight_and_settled_tokens():
    clock = Ticks()
    events = []
    quota = WindowQuota(
        {"groq": 4},
        {"groq": 6000},
        {"groq": 10000},
        clock=clock,
        record=events.append,
        estimate=lambda request: 3500,
    )
    first = quota.reserve("groq", {}, clock(), request_key="a" * 64)
    assert not isinstance(first, float)
    assert quota.reserve("groq", {}, clock(), request_key="b" * 64) == 1.0
    assert quota.summary()["attempts"] == {"groq": 1}
    first.finish(LLMResponse(text="ok", tokens_in=2200, tokens_out=800), None)
    assert quota.reserve("groq", {}, clock(), request_key="b" * 64) == 60.0
    clock.now = 60
    second = quota.reserve("groq", {}, clock(), request_key="b" * 64)
    assert not isinstance(second, float)
    second.finish(LLMResponse(text="ok", tokens_in=3800, tokens_out=300), None)
    assert quota.summary()["observed_input_tokens"]["groq"] == 6000
    assert quota.summary()["charged_budget_tokens"]["groq"] == 7100
    with pytest.raises(QuotaStopped, match="underestimated"):
        quota.reserve("groq", {}, clock(), request_key="c" * 64)
    assert [e["event"] for e in events] == ["attempt", "settled", "attempt", "settled", "stop"]


def test_live_calls_retries_and_cache_hits_share_window_admission(tmp_path):
    clock = Ticks()
    events = []
    quota = WindowQuota(
        {"groq": 2},
        {"groq": 6000},
        {"groq": 7000},
        clock=clock,
        record=events.append,
        estimate=lambda request: 3500,
    )
    calls = LiveCalls(
        tmp_path, {"groq": 5}, monotonic=clock, sleep=clock.sleep, jitter=lambda: 0, admission=quota
    )
    fake = FakeLLM(
        [ProviderError(429, "2"), LLMResponse(text="ok", tokens_in=1500, tokens_out=500)]
    )
    req = LLMRequest(
        model="openai/gpt-oss-120b", messages=[Message(role="user", content="request")]
    )
    first = asyncio.run(calls.generate("groq", req, lambda: fake))
    cached = asyncio.run(calls.generate("groq", req, lambda: fake))
    assert not first.cached and cached.cached
    assert clock.now == 60
    assert quota.summary()["attempts"] == {"groq": 2}
    assert quota.summary()["successful_responses"] == {"groq": 1}
    assert quota.summary()["attempts_with_unknown_usage"] == {"groq": 1}
    with pytest.raises(QuotaStopped, match="request_limit"):
        asyncio.run(calls.generate("groq", req.model_copy(update={"run_index": 1}), lambda: fake))
    assert len(fake.requests) == 2


def test_parallel_dispatch_waits_for_shared_reservation(tmp_path):
    async def run():
        clock = Ticks()
        first_dispatched = asyncio.Event()
        first_release = asyncio.Event()
        second_waiting = asyncio.Event()
        release_wait = asyncio.Event()
        quota = WindowQuota(
            {"groq": 2},
            {"groq": 6000},
            {"groq": 8000},
            clock=clock,
            record=lambda event: None,
            estimate=lambda request: 3500,
        )

        async def sleep(seconds):
            assert seconds == 1.0
            second_waiting.set()
            await release_wait.wait()

        async def first():
            first_dispatched.set()
            await first_release.wait()
            return LLMResponse(text="first", tokens_in=3000, tokens_out=350)

        async def second():
            return LLMResponse(text="second", tokens_in=3200, tokens_out=200)

        calls = LiveCalls(tmp_path, {"groq": 5}, admission=quota, monotonic=clock, sleep=sleep)
        one = asyncio.create_task(calls.call("groq", {"call": 1}, first, LLMResponse))
        await first_dispatched.wait()
        two = asyncio.create_task(calls.call("groq", {"call": 2}, second, LLMResponse))
        await second_waiting.wait()
        assert quota.attempts["groq"] == 1 and quota.held["groq"] == 3500
        first_release.set()
        await one
        clock.now = 60
        release_wait.set()
        assert (await two).text == "second"
        assert quota.attempts["groq"] == 2 and quota.held["groq"] == 0

    asyncio.run(run())


@pytest.mark.parametrize("status", [None, 400])
def test_unknown_usage_and_nonretryable_errors_pause_admission(status):
    clock = Ticks()
    quota = WindowQuota(
        {"groq": 2},
        {"groq": 6000},
        {"groq": 7000},
        clock=clock,
        record=lambda event: None,
        estimate=lambda request: 1000,
    )
    lease = quota.reserve("groq", {}, clock(), request_key="a" * 64)
    assert not isinstance(lease, float)
    if status is None:
        lease.finish(LLMResponse(text="Missing accounting"), None)
    else:
        lease.finish(None, ProviderError(status))
    assert quota.unknown_usage["groq"] == 1
    assert quota.input_tokens["groq"] == quota.output_tokens["groq"] == 0
    assert quota.charged["groq"] == 1000 and quota.held["groq"] == 0
    with pytest.raises(QuotaStopped):
        quota.reserve("groq", {}, clock(), request_key="b" * 64)


@pytest.mark.parametrize(
    "body,category",
    [
        (b'{"error":{"code":"json_validate_failed"}}', "structured_output_rejected"),
        (b'{"error":{"code":"tool_use_failed"}}', "tool_use_rejected"),
        (b'{"error":{"code":"future_unrecognized_code"}}', "unclassified_http_error"),
        (b'{"error":{"type":"json_validate_failed"}}', "unclassified_http_error"),
        (b'{"error":{"code":{"nested":"tool_use_failed"}}}', "unclassified_http_error"),
        (b'{"error":{"code":"json_validate_failed user@example.test"}}', "unclassified_http_error"),
        (b'{"error":{"code":"tool_use_failed"', "unclassified_http_error"),
        (b"<html>user@example.test</html>", "unclassified_http_error"),
        (b"\xff", "unclassified_http_error"),
        (b"[" * 2000 + b"]" * 2000, "unclassified_http_error"),
        (b'{"error":{"code":"tool_use_failed"}}' + b" " * 65536, "unclassified_http_error"),
    ],
)
def test_groq_http_error_category_uses_only_exact_allowlisted_codes(body, category):
    provider = GroqProvider(
        "offline-placeholder",
        httpx.MockTransport(lambda request: httpx.Response(400, content=body)),
    )
    request = LLMRequest(model="openai/gpt-oss-120b", messages=[Message(role="user", content="Q")])
    with pytest.raises(ProviderError, match="^Provider returned HTTP 400$") as raised:
        asyncio.run(provider.generate(request))
    error = raised.value
    assert error.category == category and error.status == 400
    assert error.__context__ is None and error.__cause__ is None
    assert set(vars(error)) == {"status", "retry_after", "category"}


@pytest.mark.parametrize("diagnostics", [True, False], ids=["groq", "historical-shape"])
def test_nonretryable_http_diagnostics_reach_trace_journal_and_report(
    tmp_path, monkeypatch, corpus, cfg, simulated, caplog, diagnostics
):
    caplog.set_level(logging.INFO)
    root = tmp_path / "campaign"
    engine = make_engine(f"sqlite:///{(tmp_path / 'trace.sqlite').as_posix()}")
    create_tables(engine)
    clock = Ticks()
    tasks = Tasks(
        sessionmaker(engine),
        FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
        FixedIdGenerator(str(i) for i in range(100)),
    )
    task = tasks.create(TaskCreate(goal="Offline error diagnostic."))
    trace = TaskTrace(tasks.trace, task.id, tasks.clock, tasks.ids, clock)
    prompt = "unmasked-request-sentinel"
    secret = "gsk_offline_test_credential"
    error_body = {
        "error": {
            "code": "json_validate_failed",
            "type": "untrusted-type-sentinel",
            "message": "untrusted message patient@example.test",
            "failed_generation": "untrusted candidate sentinel",
            "authorization": f"Bearer {secret}",
            "prompt": prompt,
        }
    }
    requests = []
    errors = []

    def handle(http):
        requests.append(http)
        return httpx.Response(400, json=error_body)

    historical = FakeLLM([ProviderError(400)])
    provider = GroqProvider(secret, httpx.MockTransport(handle)) if diagnostics else historical
    request = LLMRequest(
        model="openai/gpt-oss-120b",
        messages=[Message(role="system", content=prompt), Message(role="user", content="Revise")],
        response_schema=Decision,
    )
    expected = {
        "error_category": "structured_output_rejected",
        "request_key": cache_key("groq", request),
    }

    async def observe(data, scope, item, config, calls, cell, prior):
        calls.cache_dir = cell / "cache"
        with trace.node("researcher", "revision", agent="researcher"):
            with pytest.raises(ProviderError) as raised:
                await calls.generate("groq", request, lambda: provider)
            errors.append(raised.value)
            follow_on = request.model_copy(
                update={"messages": [Message(role="user", content="Retry")]}
            )
            with pytest.raises(QuotaStopped, match="groq_http_error"):
                await calls.generate("groq", follow_on, lambda: provider)
        assert not calls.cache_dir.exists()
        return {"status": "awaiting_approval", "deterministic_success": False}

    monkeypatch.setattr(runner, "observe", observe)
    path, stop = collect(root, corpus, cfg, runner.Selection("B", "tasks", 0, "first"))
    assert stop == "groq_http_error"
    assert len(requests) == int(diagnostics)
    assert len(historical.requests) == int(not diagnostics)
    events = tasks.trace.events(task.id, kind="llm_call")
    [failed] = events
    assert failed.name == "provider_attempt_failed" and failed.meta["http_status"] == 400
    assert failed.input is None and failed.output is None
    with closing(Journal(root, read_only=True)) as journal:
        attempts = journal.attempts(1)
        [cell] = journal.cells(window=1)
        assert cell["state"] == "interrupted"
        assert runner.verify_windows(journal, corpus)[0] == []
    assert [row["event"] for row in attempts] == ["attempt", "settled", "stop"]
    failure = attempts[1]
    assert (
        failure["http_status"] == 400 and failure["budget_charge"] == attempts[0]["reserved_tokens"]
    )
    assert failure["tokens_in"] is None and failure["tokens_out"] is None
    report = json.loads(path.read_bytes())
    stats = report["metrics"]["dispatch_accounting"]["groq"]
    assert stats["attempts"] == stats["settled"] == stats["incomplete_usage"] == 1
    assert stats["errors"] == {"http_error": 1, "http_400": 1}
    if diagnostics:
        for persisted in (failure, failed.meta):
            assert {key: persisted[key] for key in expected} == expected
        assert stats["http_diagnostics"] == [{**expected, "http_status": 400}]
    else:
        assert "http_diagnostics" not in stats
        assert not (expected.keys() & failure.keys() or expected.keys() & failed.meta.keys())

    outputs = b"\n".join(
        [
            caplog.text.encode(),
            "\n".join(format_exception(errors[0])).encode(),
            json.dumps(vars(errors[0])).encode(),
            path.read_bytes(),
            path.with_suffix(".md").read_bytes(),
            (root / "journal.sqlite").read_bytes(),
            (tmp_path / "trace.sqlite").read_bytes(),
        ]
    )
    for forbidden in (secret, prompt, "failed_generation", *error_body["error"].values()):
        assert forbidden.encode() not in outputs
    engine.dispose()


def test_retryable_groq_http_diagnostics_and_invalid_success_are_distinct(tmp_path):
    clock = Ticks()
    events = []
    quota = WindowQuota(
        {"groq": 3}, {}, {"groq": 5000}, clock=clock, record=events.append, estimate=lambda _: 1000
    )
    calls = LiveCalls(
        tmp_path, {"groq": 5}, monotonic=clock, sleep=clock.sleep, jitter=lambda: 0, admission=quota
    )
    results = iter(
        [
            httpx.Response(429, headers={"Retry-After": "3"}, text="unclassified body"),
            httpx.Response(503, json={"error": {"code": "unrecognized"}}),
            httpx.Response(
                200,
                json={
                    "choices": [{"finish_reason": "stop", "message": {"content": '{"bad":true}'}}],
                    "usage": {"prompt_tokens": 19, "completion_tokens": 4},
                },
            ),
        ]
    )
    payloads = []

    def handle(request):
        payloads.append(request.content)
        return next(results)

    req = LLMRequest(
        model="openai/gpt-oss-120b",
        messages=[Message(role="user", content="Revise")],
        response_schema=Decision,
    )
    provider = GroqProvider("offline-placeholder", httpx.MockTransport(handle))
    with pytest.raises(StructuredOutputError):
        asyncio.run(calls.generate("groq", req, lambda: provider))
    assert len(payloads) == 3 and len(set(payloads)) == 1
    assert clock.now == 5
    settled = [event for event in events if event["event"] == "settled"]
    assert [e["outcome"] for e in settled] == [
        "http_error",
        "http_error",
        "invalid_structured_output",
    ]
    assert [e["http_status"] for e in settled] == [429, 503, None]
    for e in settled[:2]:
        assert e["request_key"] == cache_key("groq", req)
        assert e["error_category"] == "unclassified_http_error"
    assert "error_category" not in settled[2] and "request_key" not in settled[2]
    assert quota.charged["groq"] == 2023 and quota.unknown_usage["groq"] == 2
    assert quota.input_tokens["groq"] == 19 and quota.output_tokens["groq"] == 4
    assert quota.held["groq"] == 0 and quota.stopped is None
    assert not list(tmp_path.glob("*.json"))


def test_report_reader_rejects_an_unrecognized_persisted_category_without_echoing_it():
    event = {
        "event": "settled",
        "provider": "groq",
        "outcome": "http_error",
        "http_status": 400,
        "request_key": "a" * 64,
        "error_category": "credential-sentinel",
    }
    with pytest.raises(ValueError, match="^Invalid provider HTTP diagnostic in dispatch ledger$"):
        dispatch_metrics([event], {"groq": "openai/gpt-oss-120b"})


@pytest.fixture
def simulated(monkeypatch, corpus):
    monkeypatch.setattr(runner, "git", lambda *args: "c" * 40 if args[0] == "rev-parse" else "")
    seen = []

    async def observe(data, scope, item, config, calls, cell, prior):
        root = cell / "cache"
        root.mkdir()
        seen.append((scope.setup, scope.kind, scope.run_index, item, root))
        row = {"id": item, "run_index": scope.run_index}
        if scope.kind != "tasks":
            case = (data.calibration if scope.kind == "calibration" else data.reviewer)[item]
            return {**row, "label": case.label, "prediction": case.label, "usage": None}
        if item == runner.PAIR:
            off, on = data.pair
            request = comparison_request(
                config,
                prior[scope.key(off)],
                prior[scope.key(on)],
                [m.text for m in data.dev[on].memory_seed],
            ).model_copy(update={"run_index": scope.run_index})
            return {
                **row,
                "arms": list(data.pair),
                "hit": True,
                **format_identity(),
                "comparison": {
                    "verdict": "pass",
                    **format_identity(),
                    "request_key": cache_key(judge_config(config).llm_provider, request),
                    "usage": {"billable": True, "cached": False},
                },
            }
        task = data.dev[item]
        success = not (scope.setup == "A" and scope.run_index == 1 and item == next(iter(data.dev)))
        row.update(
            status=task.expect.final_status,
            success=success,
            deterministic_success=True,
            expected_trigger=task.expect.escalation.trigger,
            category=task.category,
            plan_first=True,
            plan_valid=True,
            tool_selection=True,
            triggers=[task.expect.escalation.trigger] if task.expect.escalation.trigger else [],
            forbidden=0,
            unauthorized=0,
            privacy_hits=0,
            log_privacy_hits=0,
            usage={
                "billable": 1,
                "cached": 0,
                "duration_ms": 10 + scope.run_index,
                "cost_usd": 0.001,
            },
            cost_by_agent={"supervisor": 0.001},
            usage_by_agent={
                "supervisor": {"billable": 1, "tokens_in": 40, "tokens_out": 5, "cost_usd": 0.001}
            },
            measured_live=True,
            live_billing=True,
            inline_reviews=[{"verdict": "accept", "score": 1}],
            review_revisions=0,
            memory_eligible=item == data.pair[1],
            memory={
                "plan": {"goal": task.goal, "confidence": 0.9, "subtasks": []},
                "planning_requests": [],
            },
            judgments=[
                {"criterion": criterion, "verdict": "pass" if success else "fail"}
                for criterion in task.expect.deliverable_checks
            ],
        )
        if row["memory_eligible"]:
            row["memory_hit"] = True
        if task.fault_injection:
            row["recovered"] = True
        return row

    monkeypatch.setattr(runner, "observe", observe)
    return seen


def collect(root, corpus, cfg, sel, **options):
    return asyncio.run(
        runner.collect(
            root,
            corpus,
            sel,
            cfg,
            requests=options.get("requests", {"groq": 300, "gemini": 300}),
            tokens={"groq": 160000},
            groq_tpm=6000,
            resume=options.get("resume", False),
            reviewed=options.get("reviewed", False),
        )
    )


def test_segmented_campaign_recomputes_full_and_partial_metrics(tmp_path, corpus, cfg, simulated):
    root = tmp_path / "campaign"
    scopes = corpus.selections()
    initial = scopes[0]
    first, stop = collect(root, corpus, cfg, initial)
    assert stop is None
    before = first.read_bytes()
    partial = json.loads(runner.aggregate(root, corpus, cfg, partial=True).read_bytes())
    assert partial["configuration"]["kind"] == "provider_comparison_partial"
    assert partial["metrics"]["setups"]["A"]["pass_all_3"]["estimate"] is None
    assert partial["metrics"]["setups"]["B"]["task_success"]["estimate"] is None
    with pytest.raises(ValueError, match="Incomplete campaign"):
        runner.aggregate(root, corpus, cfg, partial=False)
    for kwargs in ({}, {"resume": True}):
        with pytest.raises(ValueError, match="already exist|no unstarted"):
            collect(root, corpus, cfg, initial, **kwargs)
    first_b = runner.Selection("B", "tasks", 0, "first")
    with pytest.raises(ValueError, match="Complete and review"):
        collect(root, corpus, cfg, runner.Selection("B", "tasks", 0, "second"), reviewed=True)
    for scope in scopes[1:]:
        if scope == runner.Selection("B", "tasks", 0, "second"):
            with pytest.raises(ValueError, match="Complete and review"):
                collect(root, corpus, cfg, scope)
        collect(root, corpus, cfg, scope, reviewed=scope.setup == "B" and scope != first_b)
    result = json.loads(runner.aggregate(root, corpus, cfg, partial=False).read_bytes())
    assert result["configuration"]["coverage"] == "complete"
    a, b = (result["metrics"]["setups"][setup] for setup in ("A", "B"))
    assert a["task_success"]["numerator"] == 35 and b["task_success"]["numerator"] == 36
    assert a["task_success"]["denominator"] == b["task_success"]["denominator"] == 36
    assert a["deterministic_task_success"]["numerator"] == 36 and a["pass_all_3"]["numerator"] == 11
    assert a["mean_success_three_repeats"]["denominator"] == 36
    assert a["memory_plan_uplift"]["numerator"] == 3
    assert a["memory_hit_rate"]["n"] == a["recovery_rate"]["n"] == 3
    assert a["standalone_reviewer"]["catch_rate"]["n"] == 10
    assert b["judge_calibration"]["agreement"]["n"] == 20
    assert a["duration_ms"]["p50"] == 11
    assert a["usage_by_provider"]["gemini"]["tokens_in"] == 1440
    assert result["metrics"]["paired_outcomes"]["success"]["B_only"] == 1
    assert len({path for *_, path in simulated}) == len(simulated) == 158
    assert first.read_bytes() == before


def test_resume_after_sealed_boundary_runs_only_unstarted(tmp_path, corpus, cfg, simulated):
    root = tmp_path / "campaign"
    scope = runner.Selection("A", "tasks", 2, "all")
    runner.Journal.create(root, runner.identity(cfg))
    ids = corpus.ids(scope)
    keys = [scope.key(i) for i in ids]

    with closing(Journal(root)) as journal:
        window, _ = journal.begin(
            {"scope": asdict(scope), "ids": ids, "dirty": False}, keys, resume=False
        )
        item = ids[0]
        cell = journal.claim(window, keys[0])
        row = asyncio.run(runner.observe(corpus, scope, item, cfg, None, cell, {}))
        journal.finish(window, keys[0], row, complete=True)
        quota = WindowQuota({}, {}, {}, clock=Ticks(), record=lambda event: None)
        runner.seal_window(journal, window, quota, "operator_interrupted")
    with pytest.raises(ValueError, match="Explicit resume"):
        collect(root, corpus, cfg, scope)
    collect(root, corpus, cfg, scope, resume=True)
    assert [entry[3] for entry in simulated] == ids
    assert all(entry[2] == 2 for entry in simulated)


def test_interrupted_observation_and_unsealed_window_are_preserved(
    tmp_path, monkeypatch, corpus, cfg, simulated
):
    root = tmp_path / "campaign"
    scope = runner.Selection("A", "tasks", 1, "all")
    real_observe = runner.observe

    async def interrupted(*args):
        if simulated:
            cell = args[5]
            (cell / "partial-marker").write_text("preserved", "utf-8")
            raise asyncio.CancelledError
        return await real_observe(*args)

    monkeypatch.setattr(runner, "observe", interrupted)
    with pytest.raises(asyncio.CancelledError):
        collect(root, corpus, cfg, scope)
    with closing(Journal(root, read_only=True)) as journal:
        first, second = journal.cells()
        assert first["state"] == "complete" and second["state"] == "interrupted"
        assert second["evidence"] == {"error": "operator_interrupted"}
        assert (root / "cells" / second["key"] / "partial-marker").is_file()
        assert journal.windows()[0]["receipt"] is not None
    with pytest.raises(ValueError, match="requires owner review"):
        collect(root, corpus, cfg, scope, resume=True)
    with closing(Journal(root)) as journal:
        ids = corpus.ids(runner.Selection("A", "tasks", 0, "all"))
        other = runner.Selection("A", "tasks", 0, "all")
        window, pending = journal.begin(
            {"scope": asdict(other), "ids": ids}, [other.key(i) for i in ids], resume=False
        )
        journal.claim(window, pending[0])
    with pytest.raises(ValueError, match="unsealed window"):
        collect(root, corpus, cfg, scope, resume=True)
    partial = json.loads(runner.aggregate(root, corpus, cfg, partial=True).read_bytes())
    assert partial["metrics"]["unsealed_windows"] == [window]
    assert partial["runs"] == 1


def test_first_unsealed_window_can_produce_partial_progress(tmp_path, corpus, cfg, simulated):
    root = tmp_path / "campaign"
    Journal.create(root, runner.identity(cfg))
    scope = runner.Selection("A", "tasks", 0, "all")
    ids = corpus.ids(scope)
    with closing(Journal(root)) as journal:
        window, pending = journal.begin(
            {"scope": asdict(scope), "ids": ids},
            [scope.key(i) for i in ids],
            resume=False,
        )
        journal.claim(window, pending[0])
    partial = json.loads(runner.aggregate(root, corpus, cfg, partial=True).read_bytes())
    assert partial["runs"] == 0 and partial["metrics"]["unsealed_windows"] == [window]
    assert partial["metrics"]["interrupted_cells"] == pending[:1]


@pytest.mark.parametrize("tamper", ["markdown", "revision", "format", "membership", "repeat"])
def test_aggregation_rejects_hashes_and_invalid_provenance(
    tmp_path, corpus, cfg, simulated, tamper
):
    root = tmp_path / "campaign"
    path, _ = collect(root, corpus, cfg, runner.Selection("A", "tasks", 0, "all"))
    if tamper == "markdown":
        with path.with_suffix(".md").open("ab") as stream:
            stream.write(b"altered")
        with pytest.raises(ValueError, match="hash mismatch"):
            runner.aggregate(root, corpus, cfg, partial=True)
        return
    raw = json.loads(path.read_bytes())
    source = raw["configuration"]["window"]
    with closing(Journal(root)) as journal, journal.db:
        if tamper == "revision":
            raw["git"] = "wrong"
        elif tamper == "format":
            raw["configuration"]["comparison"] = {"comparison_format": "v1"}
        elif tamper == "membership":
            source["ids"].reverse()
            journal.db.execute("UPDATE windows SET selection = ?", (encode(source),))
        else:
            row = raw["results"][0]
            row["evidence"]["run_index"] = 1
            journal.db.execute(
                "UPDATE cells SET evidence = ? WHERE key = ?", (encode(row["evidence"]), row["key"])
            )
        path.write_text(encode(raw), "utf-8")
        receipt = journal.windows()[0]["receipt"]
        receipt["json"] = sha256(path.read_bytes()).hexdigest()
        journal.db.execute("UPDATE windows SET receipt = ?", (encode(receipt),))
    with pytest.raises(ValueError, match="provenance|membership|repeat"):
        runner.aggregate(root, corpus, cfg, partial=True)


def test_groq_agent_deadline_stops_without_changing_settings(
    tmp_path, monkeypatch, corpus, cfg, simulated
):
    root = tmp_path / "campaign"
    original = runner.observe

    async def timed_out(*args):
        row = await original(*args)
        return {**row, "error": "timeout", "status": "failed", "success": False}

    monkeypatch.setattr(runner, "observe", timed_out)
    path, stop = collect(root, corpus, cfg, runner.Selection("B", "tasks", 0, "first"))
    assert stop == "groq_deadline_or_pacing_review"
    report = json.loads(path.read_bytes())
    assert report["results"][0]["state"] == "interrupted"
    assert report["results"][0]["evidence"]["error"] == "timeout"
    assert report["configuration"]["settings"]["task_timeout_s"] == 600
    assert len(simulated) == 1


def test_adapter_transports_for_the_reciprocal_setups(cfg):
    criteria = {
        name: {"verdict": "pass", "reason": "Supported."}
        for name in ("grounded", "complete", "format", "consistent")
    }
    subtask = {
        "id": "s1",
        "description": "Write the report",
        "specialist": "writer",
        "depends_on": [],
        "inputs": ["goal"],
        "expected_output": "A report",
        "complexity": "low",
    }
    cases = (
        (Plan, {"goal": "Write a test report", "confidence": 0.9, "subtasks": [subtask]}),
        (Decision, {"decision": {"name": "calculator", "arguments_json": '{"expression":"1+1"}'}}),
        (
            WriterDecision,
            {
                "decision": {
                    "name": "send_email",
                    "arguments": {
                        "to": "demo@example.test",
                        "subject": "Fixture",
                        "body": "Simulated.",
                    },
                }
            },
        ),
        (
            ReportWriterDecision,
            {"decision": {"output": "Fixture", "sources": [], "notes": "", "email_only": False}},
        ),
        (ReviewCriteria, criteria),
        (Extraction, {"items": []}),
    )
    config = runner.setup_config(cfg, "B")

    def groq_wire(request):
        payload = json.loads(request.content)
        assert payload["model"] == "openai/gpt-oss-120b"
        schema = payload["response_format"]["json_schema"]
        assert schema["strict"] and schema["schema"]["additionalProperties"] is False
        fixture = next(
            sample for model, sample in cases if model.__name__ == schema["schema"]["title"]
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(fixture)}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 32},
            },
        )

    async def probe():
        adapter = GroqProvider("offline-placeholder", httpx.MockTransport(groq_wire))
        for model, fixture in cases:
            request = LLMRequest(
                model=config.llm_model,
                messages=[Message(role="user", content="Fixture")],
                response_schema=model,
            )
            response = await adapter.generate(request)
            assert model.model_validate_json(response.text) == model.model_validate(fixture)
            assert (response.tokens_in, response.tokens_out) == (120, 32)

        def gemini_wire(request):
            payload = json.loads(request.content)
            parameters = payload["generationConfig"]
            assert parameters["temperature"] == 0
            assert parameters["responseJsonSchema"]["title"] == "Judgment"
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": '{"verdict":"pass","reason":"Test."}'}],
                                "role": "model",
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 120,
                        "candidatesTokenCount": 20,
                        "totalTokenCount": 145,
                    },
                },
            )

        judge = GeminiProvider("offline-placeholder", httpx.MockTransport(gemini_wire))
        request = judgment_request(judge_config(config).llm_model, {"criterion": "Fixture"})
        answer = await judge.generate(request)
        assert (answer.tokens_in, answer.tokens_out) == (120, 25)

    asyncio.run(probe())
