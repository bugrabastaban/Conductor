import asyncio
import json
import shutil
import sys
from hashlib import sha256

import pytest
from test_graph import draft, response, sub

from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM
from conductor.memory.embedding import FakeEmbedding
from eval.common import IndexedCalls, report
from eval.data import ROOT, load
from eval.judge import judge
from eval.memory_threshold import diagnostic
from eval.run_memory import (
    CRITERION,
    campaign_cache,
    combine,
    compare,
    format_identity,
    main,
    summarize,
)
from eval.run_tasks import scenario, task_dataset_paths


def arms():
    return [
        {
            "id": "on" if enabled else "off",
            "run_index": 0,
            "plan_valid": True,
            "usage": {"cached": 0},
            "memory": {
                "enabled": enabled,
                "plan": {"goal": "example", "steps": ["compare"] if enabled else ["inspect"]},
                "expected_seed_ids": ["seed"],
                "retrieved_ids": ["seed"] if enabled else [],
                "retrieval_ok": enabled,
                "retrieval_events": int(enabled),
                "extraction_calls": 0,
                "planning_requests": [
                    {"past_experience": enabled, "seed_ids": ["seed"] if enabled else []}
                ],
            },
        }
        for enabled in (False, True)
    ]


@pytest.mark.parametrize(
    "verdict,hit", [("pass", True), ("fail", True), ("fail", False), ("invalid", True)]
)
def test_independent_comparison(tmp_path, verdict, hit):
    cfg = Settings(_env_file=None, eval_mode="live")
    fake = FakeLLM([response({"verdict": verdict, "reason": "The plans differ in coverage."})])
    calls = IndexedCalls(tmp_path, cfg.provider_rpm)
    off, on = arms()
    if not hit:
        on["memory"].update(
            retrieved_ids=[], planning_requests=[{"past_experience": False, "seed_ids": []}]
        )
    pair = asyncio.run(compare(cfg, calls, off, on, ["compare leftovers"], lambda: fake))
    (req,) = fake.requests
    data = json.loads(req.messages[-1].content)
    assert data["memory_on_plan"] == on["memory"]["plan"]
    assert data["memory_off_plan"] == off["memory"]["plan"]
    assert data["criterion"] == CRITERION.read_text("utf-8")
    assert data["prior_lessons"] == ["compare leftovers"]
    assert req.temperature == 0 and req.model == cfg.groq_model
    metrics = summarize([pair])
    assert metrics["memory_hit_rate"]["estimate"] == int(hit)
    uplift = metrics["memory_plan_uplift"]
    if verdict == "invalid":
        assert (
            uplift["estimate"] is None
            and pair["comparison"]["error"] == "invalid_structured_response"
        )
    else:
        assert uplift["estimate"] == int(verdict == "pass") and uplift["n"] == 1
        assert uplift["wilson95"] == pytest.approx(
            [0.2065493, 1] if verdict == "pass" else [0, 0.7934507]
        )


def test_fresh_conditions_replay_and_cache_exclusion(tmp_path):
    base = campaign_cache(tmp_path / "campaign", "live")
    with pytest.raises(FileExistsError):
        campaign_cache(base, "live")
    assert campaign_cache(base, "replay") == base
    off, on = arms()
    off["usage"]["cached"] = 1
    on["memory"]["retrieval_ok"] = False
    cfg = Settings(_env_file=None, eval_mode="live")
    calls = IndexedCalls(base, cfg.provider_rpm)
    pair = asyncio.run(compare(cfg, calls, off, on, []))
    assert pair["hit"] is None and summarize([pair])["memory_hit_rate"]["n"] == 0
    on["memory"]["retrieval_ok"] = True
    assert (
        asyncio.run(compare(cfg, calls, off, on, []))["comparison"]["error"]
        == "cached_or_replayed_condition"
    )


def test_identical_requests_use_distinct_arm_caches_and_replay(tmp_path):
    cfg = Settings(_env_file=None)
    base = campaign_cache(tmp_path / "dev", "live")
    calls = IndexedCalls(base, cfg.provider_rpm)
    fake = FakeLLM(
        [
            response({"verdict": v, "reason": "The evidence supports this assessment."})
            for v in ("pass", "fail")
        ]
    )
    for mode in ("live", "replay"):
        calls.mode = mode
        for arm, expected in (("off", "pass"), ("on", "fail")):
            calls.cache_dir = base / arm
            verdict = asyncio.run(judge(cfg, calls, "Criterion", "Plan", [], lambda: fake))
            assert verdict.verdict == expected and calls.last_call["cached"] == (mode == "replay")
    assert len(fake.requests) == 2
    assert [p.name for p in (base / "off").iterdir()] == [p.name for p in (base / "on").iterdir()]


@pytest.mark.parametrize("match", [True, False])
def test_frozen_dev_pair_request_evidence(tmp_path, match):
    splits, manifest = load()
    pair = [t for t in splits["dev"] if t.category == "memory_pair"]
    cfg = Settings(_env_file=None, eval_mode="live")
    calls = IndexedCalls(tmp_path / "cache", cfg.provider_rpm)
    rows = []
    for task in pair:
        calls.planning_messages = []
        calls.cache_dir = tmp_path / "cache" / task.id
        fake = FakeLLM([draft(sub(1), goal=task.goal, confidence=0.1)])
        vectors = {task.goal: [1, 0], task.memory_seed[0].text: [1, 0] if match else [0, 1]}
        row = asyncio.run(
            scenario(
                task,
                manifest[task.id],
                0,
                cfg,
                calls,
                tmp_path / task.id,
                factory=lambda: fake,
                embedding=FakeEmbedding(vectors),
            )
        )
        rows.append(row)
        assert fake.requests[0].run_index == 0 and row["status"] == "awaiting_approval"
        assert (task.memory_seed[0].text in fake.requests[0].messages[-1].content) == (
            manifest[task.id].use_memory and match
        )
    off, on = [r["memory"] for r in rows]
    assert off["expected_seed_ids"] == on["expected_seed_ids"] == ["pair-rail-seed-0"]
    assert off["retrieval_events"] == off["extraction_calls"] == 0 and on["retrieval_events"] == 1
    expected = on["expected_seed_ids"] if match else []
    assert on["retrieved_ids"] == expected and on["planning_requests"] == [
        {"past_experience": match, "seed_ids": expected}
    ]
    assert all((tmp_path / t.id / "tasks.sqlite").is_file() for t in pair)


def test_threshold_diagnostic_requires_only_dev(tmp_path):
    path = tmp_path / "datasets/tasks"
    path.mkdir(parents=True)
    shutil.copyfile(ROOT / "datasets/tasks/dev.jsonl", path / "dev.jsonl")
    tasks = [json.loads(line) for line in (path / "dev.jsonl").read_text("utf-8").splitlines()]
    source = next(t for t in tasks if t["category"] == "memory_pair")
    vectors = {t["goal"]: [0, 1] for t in tasks}
    vectors.update({source["goal"]: [1, 0], source["memory_seed"][0]["text"]: [1, 0]})
    results = diagnostic(FakeEmbedding(vectors), 0.3, tmp_path)
    assert sum(r["above_current"] for r in results) == 1
    assert all(r["above_current"] == r["paired_goal"] for r in results)


def test_dry_run_and_budget_refusal(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["eval.run_memory", "--dry-run"])
    monkeypatch.delenv("CONDUCTOR_EVAL_ARGS", raising=False)
    asyncio.run(main())
    assert "50 estimated" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["eval.run_memory"])
    monkeypatch.setenv("EVAL_MODE", "live")
    monkeypatch.setenv("GEMINI_DAILY_CALL_BUDGET", "49")
    with pytest.raises(SystemExit, match="budget"):
        asyncio.run(main())


def test_combination_provenance_and_membership(tmp_path):
    splits, manifest = load()
    files = []
    cfg = Settings(_env_file=None, eval_mode="live")
    for split, tasks in splits.items():
        ids = [t.id for t in tasks if t.category == "memory_pair"]
        off, on = arms()
        off["id"], on["id"] = ids
        assert not manifest[ids[0]].use_memory
        pair = {"off": off, "on": on, "hit": True, "comparison": {"verdict": "fail"}}
        if split == "test":
            all_ids = [t.id for t in tasks]
            rows = [
                {off["id"]: off, on["id"]: on}.get(i, {"id": i, "run_index": 0}) for i in all_ids
            ]
            src = report(
                "tasks",
                cfg,
                task_dataset_paths(),
                {"ids": all_ids, "split": "test", "repeat": 1},
                rows,
                {},
                directory=tmp_path,
            )
            original = json.loads(src.read_bytes())
            original["evaluation_inputs_clean"] = True
            src.write_text(json.dumps(original), "utf-8")
            pair["task_source"] = {"file": src.name, "sha256": sha256(src.read_bytes()).hexdigest()}
        path = report(
            "memory",
            cfg,
            task_dataset_paths(),
            {
                "ids": ids,
                "split": split,
                "repeat": 1,
                **format_identity(),
                "comparison_prompt": "memory_uplift_v1",
                "comparison_sha256": sha256(
                    CRITERION.read_bytes().replace(b"\r\n", b"\n")
                ).hexdigest(),
            },
            [pair],
            summarize([pair]),
            directory=tmp_path,
        )
        data = json.loads(path.read_bytes())
        data["evaluation_inputs_clean"] = True
        path.write_text(json.dumps(data), "utf-8")
        files.append(path)
    merged = json.loads(combine(*files, directory=tmp_path).read_bytes())
    assert merged["runs"] == 2 and merged["metrics"]["memory_plan_uplift"]["denominator"] == 2
    assert [s["sha256"] for s in merged["sources"]] == [
        sha256(f.read_bytes()).hexdigest() for f in files
    ]
    with pytest.raises(ValueError):
        combine(files[0], files[0], directory=tmp_path)

    legacy = json.loads(files[0].read_bytes())
    del legacy["configuration"]["comparison_format"]
    del legacy["configuration"]["comparison_format_sha256"]
    files[0].write_text(json.dumps(legacy), "utf-8")
    with pytest.raises(ValueError, match="Incompatible memory report"):
        combine(*files, directory=tmp_path)
