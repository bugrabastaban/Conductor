"""Collect controlled pair observations and combine compatible split reports offline."""

import argparse
import asyncio
import json
import math
import os
import shlex
import sys
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

from conductor.config.providers import make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider, LLMRequest
from conductor.llm.live import cache_key
from conductor.trace.redaction import safe_trace
from eval.common import (
    IndexedCalls,
    dataset_digest,
    error_code,
    git,
    judge_config,
    preflight,
    rate,
    report,
    write_report,
)
from eval.data import ROOT, load
from eval.judge import Judgment, judgment_request
from eval.run_tasks import metrics, scenario, task_dataset_paths

CRITERION = ROOT / "eval/memory_uplift_v1.md"


FORMAT = "memory_comparison_v2"


def comparison_payload(
    off: dict[str, Any], on: dict[str, Any], lessons: list[str], requests: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "criterion": CRITERION.read_text("utf-8"),
        "memory_off_plan": off,
        "memory_on_plan": on,
        "prior_lessons": lessons,
        "memory_on_planning_requests": requests,
    }


def format_identity() -> dict[str, str]:
    layout = json.dumps(comparison_payload({}, {}, [], []), ensure_ascii=False)
    return {
        "comparison_format": FORMAT,
        "comparison_format_sha256": sha256(layout.encode()).hexdigest(),
    }


def comparison_request(
    cfg: Settings, off: dict[str, Any], on: dict[str, Any], lessons: list[str]
) -> LLMRequest:
    return judgment_request(
        judge_config(cfg).llm_model,
        comparison_payload(
            off["memory"]["plan"], on["memory"]["plan"], lessons, on["memory"]["planning_requests"]
        ),
    )


def summarize(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    observed = [p["hit"] for p in pairs if p["hit"] is not None]
    judged = [p["comparison"]["verdict"] for p in pairs if "verdict" in p["comparison"]]
    return {
        "interpretation": "indicative only",
        "pairs": len(pairs),
        "memory_hit_rate": rate(sum(observed), len(observed)),
        "memory_plan_uplift": rate(judged.count("pass"), len(judged)),
        "unmeasured_hits": len(pairs) - len(observed),
        "unmeasured_comparisons": len(pairs) - len(judged),
    }


async def compare(
    cfg: Settings,
    calls: IndexedCalls,
    off: dict[str, Any],
    on: dict[str, Any],
    lessons: list[str],
    factory: Callable[[], LLMProvider] | None = None,
) -> dict[str, Any]:
    a, b = off.get("memory", {}), on.get("memory", {})
    expected = set(b.get("expected_seed_ids", []))
    hit = expected.issubset(b["retrieved_ids"]) if expected and b.get("retrieval_ok") else None
    pair = {"off": off, "on": on, "hit": hit}
    if not all(r.get("plan_valid") for r in (off, on)) or not a.get("plan") or not b.get("plan"):
        return {**pair, "comparison": {"error": "missing_valid_plan"}}
    if (
        a["enabled"]
        or not b["enabled"]
        or a["retrieval_events"]
        or a["extraction_calls"]
        or not a["planning_requests"]
        or any(p["past_experience"] for p in a["planning_requests"])
        or not b["planning_requests"]
        or hit is None
        or any("usage" not in r for r in (off, on))
    ):
        return {**pair, "comparison": {"error": "invalid_condition_evidence"}}
    if cfg.eval_mode == "replay" or any(r["usage"]["cached"] for r in (off, on)):
        return {**pair, "comparison": {"error": "cached_or_replayed_condition"}}
    started = calls.clock()
    assessment: dict[str, Any]
    config = judge_config(cfg)
    request = comparison_request(cfg, off, on, lessons)
    try:
        response = await calls.generate(
            config.llm_provider, request, factory or (lambda: make_llm_provider(config))
        )
        result = Judgment.model_validate_json(response.text)
    except Exception as exc:
        assessment = {"error": error_code(exc), "usage": calls.last_call}
    else:
        usage = calls.last_call
        if usage and usage["cached"]:
            assessment = {"error": "cached_comparison", "usage": usage}
        else:
            secrets = [
                k.get_secret_value()
                for k in (cfg.gemini_api_key, cfg.groq_api_key, cfg.tavily_api_key)
                if k
            ]
            assessment = {
                "verdict": result.verdict,
                "reason": safe_trace(result.reason, secrets),
                "usage": usage,
            }
    assessment.update(
        format_identity(),
        request_key=cache_key(
            config.llm_provider, request.model_copy(update={"run_index": calls.index})
        ),
    )
    assessment["elapsed_ms"] = 1000 * (calls.clock() - started)
    return {**pair, "comparison": assessment}


def campaign_cache(base: Path, mode: str) -> Path:
    if mode == "live":
        base.mkdir(parents=True, exist_ok=False)
    elif not base.is_dir():
        raise ValueError("Replay requires the original memory campaign cache")
    return base


def combine(dev: Path, test: Path, directory: Path = ROOT / "reports") -> Path:
    splits, manifest = load()
    pairs = []
    sources = []
    common = None
    for split, path in (("dev", dev), ("test", test)):
        raw = path.read_bytes()
        data = json.loads(raw)
        config = dict(data["configuration"])
        ids = [t.id for t in splits[split] if t.category == "memory_pair"]
        if (
            config.pop("split") != split
            or config.pop("ids") != ids
            or config["kind"] != "memory"
            or config["eval_mode"] != "live"
            or config["synthetic"]
            or config["tools_mode"] != "fixture"
            or config["dataset_sha256"] != dataset_digest(task_dataset_paths())
            or config["repeat"] != 1
            or data["git"] != git("rev-parse", "HEAD")
            or not data["evaluation_inputs_clean"]
            or (common is not None and config != common)
        ):
            raise ValueError("Incompatible memory report")
        common = config
        (pair,) = data["results"]
        if any(
            pair[arm]["id"] != i or pair[arm]["run_index"] != 0
            for i in ids
            for arm in ["on" if manifest[i].use_memory else "off"]
        ):
            raise ValueError("Unexpected paired observations")
        if split == "test":
            reference = pair["task_source"]
            filename = reference["file"]
            if Path(filename).name != filename or not filename.endswith("_tasks.json"):
                raise ValueError("Expected a sibling final task report")
            original = path.with_name(filename).read_bytes()
            tasks = json.loads(original)
            all_ids = [t.id for t in splits["test"]]
            if (
                sha256(original).hexdigest() != reference["sha256"]
                or tasks["git"] != data["git"]
                or not tasks["evaluation_inputs_clean"]
                or tasks["configuration"]
                != {
                    **{
                        k: v
                        for k, v in config.items()
                        if k
                        not in (
                            "comparison_prompt",
                            "comparison_sha256",
                            "comparison_format",
                            "comparison_format_sha256",
                        )
                    },
                    "kind": "tasks",
                    "split": "test",
                    "ids": all_ids,
                }
                or [(r["id"], r["run_index"]) for r in tasks["results"]]
                != [(i, 0) for i in all_ids]
                or any(pair[arm] not in tasks["results"] for arm in ("off", "on"))
            ):
                raise ValueError("Final split does not match the memory observations")
        pairs.append(pair)
        sources.append({"file": path.name, "sha256": sha256(raw).hexdigest(), "utc": data["utc"]})
    assert common is not None
    return write_report(
        {
            **common,
            "kind": "staged_memory",
            "split": "all",
            "ids": [r[k]["id"] for r in pairs for k in ("off", "on")],
        },
        pairs,
        summarize(pairs),
        {
            "sources": sources,
            "git": git("rev-parse", "HEAD"),
            "evaluation_inputs_clean": True,
            "dirty": bool(git("status", "--porcelain")),
        },
        directory,
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--final-test", action="store_true", help="Collect the entire final held-out split once"
    )
    action.add_argument("--combine", nargs=2, type=Path, metavar=("DEV", "TEST"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(
        [*sys.argv[1:], *shlex.split(os.environ.get("CONDUCTOR_EVAL_ARGS", ""))]
    )
    if args.combine:
        if args.dry_run:
            parser.error("--combine reads completed reports and cannot be used with --dry-run")
        print(combine(*args.combine))
        return
    cfg = Settings()
    splits, manifest = load()
    split = "test" if args.final_test else "dev"
    selected = [t for t in splits[split] if args.final_test or t.category == "memory_pair"]
    estimate = {
        cfg.llm_provider: 25 * len(selected),
        ("groq" if cfg.llm_provider == "gemini" else "gemini"): math.ceil(
            (1 + sum(len(t.expect.deliverable_checks) for t in selected)) * 1.15
        ),
    }
    if not preflight(cfg, estimate, args.dry_run, False):
        return
    if git(
        "status",
        "--porcelain",
        "--",
        "conductor",
        "eval",
        "datasets",
        "Makefile",
        "uv.lock",
        "pyproject.toml",
    ):
        raise ValueError("Commit evaluation inputs before collection")
    cache = campaign_cache(ROOT / ".cache/memory-evaluation" / split, cfg.eval_mode)
    calls = IndexedCalls(cache, cfg.provider_rpm, mode=cfg.eval_mode)
    state = Path(mkdtemp(dir=cache.parent))
    rows = []
    arms = {}
    lessons = []
    for task in selected:
        family = manifest[task.id]
        paired = task.category == "memory_pair"
        calls.cache_dir = cache / task.id
        calls.planning_messages = [] if paired else None
        row = await scenario(task, family, 0, cfg, calls, state / task.id)
        row["memory_eligible"] = paired and family.use_memory
        rows.append(row)
        if paired:
            arms[family.use_memory] = row
            lessons = [s.text for s in task.memory_seed]
    selection = {"repeat": 1, "split": split, "ids": [r["id"] for r in rows]}
    task_source = None
    if args.final_test:
        task_source = report("tasks", cfg, task_dataset_paths(), selection, rows, metrics(rows))
        print(task_source)
    calls.cache_dir = cache / "comparison"
    pair = await compare(cfg, calls, arms[False], arms[True], lessons)
    if task_source is not None:
        pair["task_source"] = {
            "file": task_source.name,
            "sha256": sha256(task_source.read_bytes()).hexdigest(),
        }
    print(
        report(
            "memory",
            cfg,
            task_dataset_paths(),
            {
                **selection,
                **format_identity(),
                "ids": [arms[v]["id"] for v in (False, True)],
                "comparison_prompt": "memory_uplift_v1",
                "comparison_sha256": sha256(
                    CRITERION.read_bytes().replace(b"\r\n", b"\n")
                ).hexdigest(),
            },
            [pair],
            summarize([pair]),
        )
    )
    if "error" in pair["comparison"] or any(not r["success"] for r in rows):
        raise SystemExit(2)


if __name__ == "__main__":
    asyncio.run(main())
