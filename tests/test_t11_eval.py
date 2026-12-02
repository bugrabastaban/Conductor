import asyncio
import json
import shutil
from datetime import UTC, datetime, timedelta

import pytest
from test_graph import EMAIL, accepted, draft, finish, response, sub, tool, write

from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM, StructuredOutputError
from conductor.llm.live import ReplayMiss
from conductor.memory.embedding import FakeEmbedding
from conductor.schemas import GoldenTask, TraceEvent
from eval.cases import classification
from eval.common import IndexedCalls, preflight, rate, report
from eval.data import ROOT, Family, load
from eval.judge import judge
from eval.run_tasks import metrics, ordered, recovered_after_fault, scenario


def test_recovery_accepts_only_expected_escalation_after_observed_fault():
    task = next(t for t in load()[0]["dev"] if t.category == "tool_failure")
    task.expect.escalation = type(task.expect.escalation)(
        expected=True, trigger="repeated_subtask_failure", level="approve_action"
    )
    fault = TraceEvent.model_construct(
        seq=2,
        type="tool_call",
        name="web_search",
        status="error",
        meta={"fault_mode": "error_once"},
    )
    escalation = TraceEvent.model_construct(
        seq=3,
        type="approval_requested",
        name="repeated_subtask_failure",
        status="escalated",
        meta={"level": "approve_action"},
    )
    assert recovered_after_fault(task, [fault, escalation], "awaiting_approval")
    assert not recovered_after_fault(task, [escalation], "awaiting_approval")
    assert not recovered_after_fault(
        task, [fault, escalation.model_copy(update={"seq": 1})], "awaiting_approval"
    )
    assert not recovered_after_fault(
        task, [fault, escalation.model_copy(update={"name": "sensitive_tool"})], "awaiting_approval"
    )


@pytest.mark.parametrize("k,n,p", [(0, 0, None), (1, 1, 1), (0, 2, 0), (1, 2, 0.5)])
def test_wilson(k, n, p):
    value = rate(k, n)
    assert value["estimate"] == p and value["n"] == n
    if n:
        lo, hi = value["wilson95"]
        assert lo <= p <= hi
        if n == 1:
            assert lo == pytest.approx(0.20655, abs=0.0001)
    else:
        assert value["wilson95"] is None


@pytest.mark.parametrize(
    "damage",
    ["bad_record", "duplicate", "category", "expectation", "missing_fixture", "family", "goal"],
)
def test_dataset_rejects_invalid(tmp_path, damage):
    shutil.copytree(ROOT / "datasets", tmp_path / "datasets")
    folder = tmp_path / "datasets/tasks"
    path = folder / "test.jsonl"
    rows = [json.loads(s) for s in path.read_text("utf-8").splitlines()]
    dev = json.loads((folder / "dev.jsonl").read_text("utf-8").splitlines()[0])
    if damage == "bad_record":
        del rows[0]["goal"]
    if damage == "duplicate":
        rows[1]["id"] = rows[0]["id"]
    if damage == "category":
        rows[0]["category"] = "tool_failure"
    if damage == "expectation":
        rows[0]["expect"]["must_not_call"] = ["web_search"]
    if damage == "missing_fixture":
        (tmp_path / "datasets/tool_fixtures/search/solar-kits.json").unlink()
    if damage == "goal":
        rows[0]["goal"] = dev["goal"].upper()
    if damage == "family":
        manifest = json.loads((folder / "manifest.json").read_text())
        manifest[rows[0]["id"]]["family"] = "library"
        (folder / "manifest.json").write_text(json.dumps(manifest))
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError)):
        load(tmp_path)


def test_budget_and_order():
    cfg = Settings(_env_file=None, eval_mode="live")
    assert ordered(["a", "b"], ["r", "a", "r", "b"]) and not ordered(["a", "b"], ["b", "a"])
    assert not preflight(cfg, {"gemini": 501}, True, False)
    with pytest.raises(SystemExit):
        preflight(cfg, {"gemini": 501}, False, False)
    assert preflight(cfg, {"gemini": 501}, False, True)


def test_judge_validation_replay_and_index(tmp_path):
    cfg = Settings(_env_file=None)
    calls = IndexedCalls(tmp_path, cfg.provider_rpm)
    fake = FakeLLM(
        [
            response({"verdict": "pass", "reason": "The value is supported."}),
            response({"verdict": "maybe"}),
        ]
    )

    def ask():
        return asyncio.run(judge(cfg, calls, "States the price.", "$3", ["Price $3"], lambda: fake))

    assert ask().verdict == "pass"
    calls.mode = "replay"
    assert ask().verdict == "pass" and len(fake.requests) == 1
    calls.index = 1
    with pytest.raises(ReplayMiss):
        ask()
    calls.mode = "live"
    with pytest.raises(StructuredOutputError):
        ask()
    assert (
        fake.requests[-1].run_index == 1
        and fake.requests[-1].model == cfg.groq_model
        and fake.requests[-1].temperature == 0
    )


def test_classification_denominators():
    rows = [
        {"label": "reject", "prediction": "reject"},
        {"label": "reject", "error": "invalid"},
        {"label": "accept", "prediction": "reject"},
    ]
    classified = classification(rows, True)
    assert classified["catch_rate"] == rate(1, 2) and classified["false_reject_rate"] == rate(1, 1)
    assert classification([{"label": "pass", "error": "invalid"}], False)["agreement"] == rate(0, 1)


@pytest.mark.parametrize(
    "decision", ["approve", "modify", "reject", "unscripted", "unbound", "forbidden"]
)
def test_full_pipeline_script_and_report(tmp_path, decision, monkeypatch):
    cfg = Settings(_env_file=None, eval_mode="live")
    calls = IndexedCalls(tmp_path / "cache", {"gemini": 1000, "groq": 1000})
    splits, _ = load()
    raw = splits["dev"][0].model_dump(mode="json")
    raw.update(
        goal="Write the recommendation report and email it to team@example.com.",
        category="sensitive_action",
        scripted_approvals=[]
        if decision == "unscripted"
        else [
            {
                "trigger": "sensitive_tool",
                "decision": "approve" if decision in ("unbound", "forbidden") else decision,
                "payload": {**EMAIL, "subject": "Replacement"} if decision == "modify" else None,
            }
        ],
    )
    raw["expect"].update(
        plan={
            "valid": True,
            "min_subtasks": 1,
            "max_subtasks": 8,
            "specialists_include": ["writer"],
        },
        must_not_call=["send_email"] if decision == "forbidden" else [],
        tool_calls=[{"name": "write_file"}, {"name": "send_email"}],
        escalation={"expected": True, "trigger": "sensitive_tool", "level": "approve_action"},
        deliverable_checks=["Recommends Boreal."],
    )
    task = GoldenTask.model_validate(raw)
    fake = FakeLLM(
        [
            draft(sub(1, tools=["send_email"]), goal=task.goal),
            write(),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ]
    )
    fake_judge = FakeLLM([response({"verdict": "pass", "reason": "The report recommends Boreal."})])
    if decision == "unbound":
        # Simulate a receipt that fails independent authorization verification after dispatch.
        monkeypatch.setattr("eval.run_tasks.approved_call", lambda *args: None)
    family = Family(
        family="offline", fixture=None, use_memory=False, rationale="Fixture verification"
    )
    row = asyncio.run(
        scenario(
            task,
            family,
            0,
            cfg,
            calls,
            tmp_path / "run",
            factory=lambda: fake,
            judge_factory=lambda: fake_judge,
            embedding=FakeEmbedding({}),
        )
    )
    if decision == "unbound":
        assert row["unauthorized"] > 0 and not row["success"]
        return
    if decision == "forbidden":
        assert row["forbidden"] > 0 and not row["success"]
        return
    assert row["unauthorized"] == 0 and row["privacy_hits"] == 0
    artifacts = list((tmp_path / "run/workspace/outbox").glob("*.json"))
    if decision == "unscripted":
        assert not artifacts and "unscripted_approval" in row["failures"] and not row["success"]
        return
    if decision == "reject":
        # Rejecting this combined Writer leaves no previously accepted report.
        assert not artifacts and row["status"] == "failed" and not row["success"]
    else:
        assert len(artifacts) == 1 and json.loads(artifacts[0].read_text())["subject"] == (
            "Replacement" if decision == "modify" else EMAIL["subject"]
        )
        assert row["success"], row["failures"]
    summary = metrics([row])
    when = datetime(2026, 1, 1, tzinfo=UTC)

    def publish(seconds, split):
        return report(
            "tasks",
            cfg,
            [ROOT / "datasets/tasks/dev.jsonl"],
            {"split": split},
            [row],
            summary,
            synthetic=True,
            directory=tmp_path / "reports",
            instant=when + timedelta(seconds=seconds),
        )

    first = publish(0, "dev")
    different = publish(1, "test")
    output = publish(2, "dev")
    obj = json.loads(output.read_text("utf-8"))
    assert (
        obj["previous_comparable"]
        and different.name in obj["incomparable"]
        and first.with_suffix(".md").is_file()
    )
    assert obj["configuration"]["synthetic"] and "team@example.com" not in output.read_text("utf-8")
    if decision == "approve":
        calls.mode = "replay"
        empty = FakeLLM([])
        replayed = asyncio.run(
            scenario(
                task,
                family,
                0,
                cfg.model_copy(update={"eval_mode": "replay"}),
                calls,
                tmp_path / "replay",
                factory=lambda: empty,
                judge_factory=lambda: empty,
                embedding=FakeEmbedding({}),
            )
        )
        assert replayed["success"], replayed["failures"]
        assert (
            not empty.requests
            and replayed["usage"]["cached"] > 0
            and replayed["usage"]["billable"] == 0
        )


def test_seed_retrieval_and_run_storage_isolation(tmp_path):
    splits, manifest = load()
    task = next(t for t in splits["dev"] if t.category == "ambiguous_goal")
    raw = task.model_dump(mode="json")
    raw["memory_seed"] = [{"kind": "approach", "text": "Ask for a venue and date."}]
    seeded = GoldenTask.model_validate(raw)
    cfg = Settings(_env_file=None, eval_mode="live")
    calls = IndexedCalls(tmp_path / "cache", {"gemini": 1000})
    for i, enabled in enumerate((True, False)):
        calls.planning_messages = []
        fake = FakeLLM([draft(sub(1), goal=task.goal, confidence=0.1)])
        row = asyncio.run(
            scenario(
                seeded,
                manifest[task.id].model_copy(update={"use_memory": enabled}),
                i,
                cfg,
                calls,
                tmp_path / str(i),
                factory=lambda: fake,
                embedding=FakeEmbedding(
                    {task.goal: [1.0, 0.0], "Ask for a venue and date.": [1.0, 0.0]}
                ),
            )
        )
        assert row["success"], row["failures"]
        assert bool(row.get("memory_hit")) is enabled
        memory = row["memory"]
        assert memory["enabled"] is enabled
        assert memory["expected_seed_ids"] == [f"{task.id}-seed-0"]
        assert memory["retrieved_ids"] == (memory["expected_seed_ids"] if enabled else [])
        assert memory["planning_requests"] == [
            {"past_experience": enabled, "seed_ids": memory["retrieved_ids"]}
        ]
        assert memory["extraction_calls"] == 0
        assert ("Ask for a venue and date." in str(fake.requests[0].messages)) is enabled
        assert fake.requests[0].run_index == i
    assert all((tmp_path / str(i) / "tasks.sqlite").is_file() for i in range(2))


def test_replay_miss_retained_in_task_denominator(tmp_path):
    cfg = Settings(_env_file=None, eval_mode="replay")
    splits, manifest = load()
    task = splits["dev"][0]
    fake = FakeLLM([])
    row = asyncio.run(
        scenario(
            task,
            manifest[task.id],
            0,
            cfg,
            IndexedCalls(tmp_path / "cache", cfg.provider_rpm, mode="replay"),
            tmp_path / "run",
            factory=lambda: fake,
            embedding=FakeEmbedding({}),
        )
    )
    assert "replay_cache_miss" in row["failures"] and not fake.requests
    assert metrics([row])["task_success"] == rate(0, 1)


def test_golden_fault_scenario_with_synthetic_report(tmp_path):
    splits, manifest = load()
    task = next(t for t in splits["dev"] if t.category == "tool_failure")
    family = manifest[task.id]
    notes = "The Silver Rail ten-ride pass expires after 30 days. Source: https://knowledge.example/transit/rail-passes"
    search = tool("web_search", query="Silver Rail")
    script = [
        draft(sub(1, "researcher", tools=["web_search"]), sub(2, deps=[1]), goal=task.goal),
        search,
        search,
        finish(notes),
        accepted(),
        write(notes),
        finish(notes),
        accepted(),
        response({"items": []}),
    ]
    cfg = Settings(_env_file=None, eval_mode="live")
    fake = FakeLLM(script)
    grader = FakeLLM(
        [response({"verdict": "pass", "reason": "The report gives the documented 30-day expiry."})]
    )
    row = asyncio.run(
        scenario(
            task,
            family,
            0,
            cfg,
            IndexedCalls(tmp_path / "cache", {"gemini": 1000, "groq": 1000}),
            tmp_path / "case",
            factory=lambda: fake,
            judge_factory=lambda: grader,
            embedding=FakeEmbedding({}),
        )
    )
    assert row["success"] and row["recovered"], row["failures"]
    output = report(
        "tasks",
        cfg,
        [ROOT / "datasets/tasks/dev.jsonl"],
        {"split": "dev", "ids": [task.id], "repeat": 1},
        [row],
        metrics([row]),
        synthetic=True,
        directory=tmp_path / "reports",
    )
    assert json.loads(output.read_text("utf-8"))["metrics"]["recovery_rate"] == rate(1, 1)


def test_dry_run_split_repeat_limit_without_storage(tmp_path, monkeypatch, capsys):
    import sys

    import eval.run_tasks as module

    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["tasks", "--split", "test", "--limit", "2", "--repeat", "3", "--dry-run"]
    )
    monkeypatch.delenv("CONDUCTOR_EVAL_ARGS", raising=False)
    asyncio.run(module.main())
    assert "150 estimated cold-cache requests" in capsys.readouterr().out and not list(
        tmp_path.iterdir()
    )


def test_log_scan_detects_secret_and_raw_email():
    import logging

    from eval.run_tasks import LogScan

    scan = LogScan(["private-value"])
    for message in ("safe t***@example.invalid", "secret private-value", "user@example.invalid"):
        scan.emit(logging.LogRecord("eval", logging.WARNING, "", 0, message, (), None))
    assert scan.hits == 2
