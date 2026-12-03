from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from conductor.agents import REVIEWER_PROMPT_VERSION
from conductor.agents.reviewer import assess
from conductor.config.providers import make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider
from conductor.trace.redaction import safe_trace
from eval.common import IndexedCalls, arguments, error_code, judge_config, preflight, rate, report
from eval.data import ROOT, Calibration, ReviewerCase, records
from eval.judge import judge


def classification(rows: list[dict[str, Any]], review: bool) -> dict[str, Any]:
    counts = Counter((r["label"], r.get("prediction")) for r in rows)
    result: dict[str, Any] = {
        "confusion": {
            a: {b: counts[a, b] for b in (("accept", "reject") if review else ("pass", "fail"))}
            for a in (("accept", "reject") if review else ("pass", "fail"))
        },
        "failures": sum("error" in r for r in rows),
    }
    if review:
        for name, label in (("catch_rate", "reject"), ("false_reject_rate", "accept")):
            result[name] = rate(counts[label, "reject"], sum(r["label"] == label for r in rows))
    else:
        result["agreement"] = rate(sum(r["label"] == r.get("prediction") for r in rows), len(rows))
    return result


def case_records(review: bool) -> tuple[Path, list[ReviewerCase | Calibration]]:
    path = ROOT / ("datasets/reviewer/cases.jsonl" if review else "eval/judge_calibration.jsonl")
    cases: list[ReviewerCase | Calibration] = (
        [*records(path, ReviewerCase)] if review else [*records(path, Calibration)]
    )
    if (
        len(cases) != 20
        or len({c.id for c in cases}) != 20
        or sorted(Counter(c.label for c in cases).values()) != [10, 10]
    ):
        raise ValueError("Expected 20 unique balanced cases")
    return path, cases


async def evaluate_case(
    cfg: Settings,
    calls: IndexedCalls,
    case: ReviewerCase | Calibration,
    factory: Callable[[], LLMProvider] | None = None,
) -> dict[str, Any]:
    secrets = [
        v.get_secret_value()
        for v in (cfg.gemini_api_key, cfg.groq_api_key, cfg.tavily_api_key)
        if v
    ]
    calls.last_call = None
    row: dict[str, Any] = {"id": case.id, "label": case.label, "run_index": calls.index}
    try:
        if isinstance(case, ReviewerCase):
            assessment = await assess(
                cfg,
                calls,
                factory or (lambda: make_llm_provider(cfg)),
                {
                    "assignment": case.expected_output,
                    "expected_output": case.expected_output,
                    "candidate": {
                        "output": case.output,
                        "sources": [],
                        "notes": "",
                        "tool_calls_used": 0,
                    },
                    "current_observations": case.evidence,
                    "requirements": {
                        "verified_report": False,
                        "authorized_simulated_delivery": False,
                    },
                },
                lambda _: None,
                prompt_version=REVIEWER_PROMPT_VERSION,
            )
            row.update(
                prediction=assessment.verdict,
                reasons=safe_trace(assessment.criteria.model_dump(), secrets),
            )
        else:
            judgment = await judge(
                cfg, calls, case.criterion, case.deliverable, case.evidence, factory
            )
            row.update(prediction=judgment.verdict, reason=safe_trace(judgment.reason, secrets))
    except Exception as exc:
        row["error"] = error_code(exc)
    row["usage"] = calls.last_call
    return row


async def run(review: bool) -> None:
    args = arguments()
    cfg = Settings()
    path, cases = case_records(review)
    cases = cases[: args.limit]
    active = cfg if review else judge_config(cfg)
    if not preflight(
        cfg, {active.llm_provider: len(cases) * args.repeat * 2}, args.dry_run, args.force
    ):
        return
    calls = IndexedCalls(ROOT / ".cache/eval-calls", cfg.provider_rpm, mode=cfg.eval_mode)
    rows = []
    for i in range(args.repeat):
        calls.index = i
        for case in cases:
            rows.append(await evaluate_case(cfg, calls, case))
    print(
        report(
            "reviewer" if review else "calibration",
            cfg,
            [path],
            {
                "ids": [c.id for c in cases],
                "repeat": args.repeat,
                "split": "reviewer" if review else "calibration",
            },
            rows,
            classification(rows, review),
        )
    )
    if any("error" in r for r in rows):
        raise SystemExit(2)
