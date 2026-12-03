"""Recompute comparison metrics from observations with explicit coverage."""

import re
from collections import Counter, defaultdict
from typing import Any

from conductor.llm.base import ProviderErrorCategory
from conductor.trace.cost import charge
from eval.cases import classification
from eval.common import distribution, rate
from eval.run_tasks import metrics


def observed_rate(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    values = [row[field] for row in rows if type(row.get(field)) is bool]
    return {**rate(sum(values), len(values)), "eligible": len(rows)}


def auxiliary_metrics(rows: list[dict[str, Any]], review: bool) -> dict[str, Any]:
    labels = ("accept", "reject") if review else ("pass", "fail")
    valid = [row for row in rows if row.get("prediction") in labels]
    result = classification(valid, review)
    result["coverage"] = {"planned": 20, "observed": len(rows), "valid_verdicts": len(valid)}
    result["failures"] = len(rows) - len(valid)
    result["observed_per_label"] = dict(Counter(row["label"] for row in valid))
    return result


def dispatch_metrics(
    events: list[dict[str, Any]],
    models: dict[str, str],
) -> dict[str, Any]:
    """Summarize dispatches, including attempts belonging to interrupted cells."""
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    errors: dict[str, Counter[str]] = defaultdict(Counter)
    diagnostics: dict[str, list[dict[str, Any]]] = defaultdict(list)
    costs: dict[str, float] = defaultdict(float)
    for event in events:
        if event["event"] not in ("attempt", "settled"):
            continue
        provider = event["provider"]
        tally = totals[provider]
        if event["event"] == "attempt":
            tally["attempts"] += 1
            continue
        tally["settled"] += 1
        outcome = event["outcome"]
        if outcome == "response":
            tally["valid_responses"] += 1
        else:
            errors[provider][outcome] += 1
        if event["http_status"] is not None:
            errors[provider][f"http_{event['http_status']}"] += 1
        if "error_category" in event:
            category = event["error_category"]
            key = event.get("request_key")
            if (
                outcome != "http_error"
                or type(event["http_status"]) is not int
                or category not in tuple(ProviderErrorCategory)
                or not isinstance(key, str)
                or re.fullmatch(r"[0-9a-f]{64}", key) is None
            ):
                raise ValueError("Invalid provider HTTP diagnostic in dispatch ledger")
            diagnostics[provider].append(
                {
                    "request_key": key,
                    "http_status": event["http_status"],
                    "error_category": category,
                }
            )
        incoming, outgoing = event["tokens_in"], event["tokens_out"]
        tally["known_input_tokens"] += incoming or 0
        tally["known_output_tokens"] += outgoing or 0
        tally["attempts_with_token_counts"] += int(incoming is not None or outgoing is not None)
        tally["incomplete_usage"] += int(incoming is None or outgoing is None)
        costs[provider] += charge(models[provider], incoming, outgoing).cost_usd
    return {
        provider: {
            **dict(tally),
            "unsettled": tally["attempts"] - tally["settled"],
            "known_usage_notional_usd": costs[provider]
            if tally["attempts_with_token_counts"]
            else None,
            "errors": dict(errors[provider]),
            **({"http_diagnostics": diagnostics[provider]} if diagnostics[provider] else {}),
        }
        for provider, tally in totals.items()
    }


def usage_totals(
    tasks: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    calibration: list[dict[str, Any]],
    reviewer: list[dict[str, Any]],
    agent: str,
    judge: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    tally: dict[str, dict[str, Any]] = defaultdict(lambda: defaultdict(int))
    providers: dict[str, dict[str, Any]] = defaultdict(lambda: defaultdict(int))

    def add(
        role: str, provider: str, usage: dict[str, Any] | None, *, counts: bool = False
    ) -> None:
        for target in (tally[role], providers[provider]):
            if usage is None:
                target["unavailable"] += 1
                continue
            for field in (
                "tokens_in",
                "tokens_out",
                "cost_usd",
                "billable",
                "cached",
                "estimated",
                "incomplete",
            ):
                target[field] += usage.get(field, 0) or 0
            # A usage object with a missing count records the incomplete marker.
            if not counts and not usage.get("billable") and not usage.get("cached"):
                target["unavailable"] += 1

    for row in tasks:
        for role, usage in row.get("usage_by_agent", {}).items():
            add(role, agent, usage, counts=True)
        for verdict in row.get("judgments", []):
            add("deliverable_judge", judge, verdict.get("usage"))
    for row in pairs:
        result = row["comparison"]
        if result.get("usage") or "request_key" in result:
            add("memory_judge", judge, result.get("usage"))
    for row in calibration:
        add("judge_calibration", judge, row.get("usage"))
    for row in reviewer:
        add("standalone_reviewer", agent, row.get("usage"))
    return dict(tally), dict(providers)


def setup_metrics(
    tasks: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    calibration: list[dict[str, Any]],
    reviewer: list[dict[str, Any]],
    *,
    agent: str,
    judge: str,
) -> dict[str, Any]:
    result = metrics(tasks)
    fresh = [
        row
        for row in tasks
        if row.get("measured_live")
        and not any((j.get("usage") or {}).get("cached") for j in row.get("judgments", []))
    ]
    for metric, field in (
        ("deterministic_task_success", "deterministic_success"),
        ("plan_validity_rate", "plan_first"),
        ("plan_validity_after_retry", "plan_valid"),
        ("tool_selection_accuracy", "tool_selection"),
    ):
        result[metric] = observed_rate(tasks, field)
    result["fresh_task_success"] = observed_rate(fresh, "success")
    result["recovery_rate"] = observed_rate(
        [row for row in tasks if row["category"] == "tool_failure"], "recovered"
    )
    result["memory_hit_rate"] = observed_rate(
        [row for row in tasks if row.get("memory_eligible")], "memory_hit"
    )
    verdicts = [p["comparison"]["verdict"] for p in pairs if "verdict" in p["comparison"]]
    result["memory_plan_uplift"] = {
        **rate(verdicts.count("pass"), len(verdicts)),
        "pairs_planned": 3,
        "pairs_recorded": len(pairs),
        "interpretation": "indicative only",
    }
    inline = [item for row in tasks for item in row.get("inline_reviews", [])]
    result["inline_reviewer"] = {
        "reject_rate": rate(sum(v["verdict"] == "reject" for v in inline), len(inline)),
        "tasks_with_trace_evidence": sum("inline_reviews" in row for row in tasks),
        "review_revisions": sum(
            row["review_revisions"] for row in tasks if "review_revisions" in row
        ),
    }
    result["standalone_reviewer"] = auxiliary_metrics(reviewer, True)
    result["judge_calibration"] = auxiliary_metrics(calibration, False)
    checks = [v for row in tasks for v in row.get("judgments", [])]
    evaluated = [v for v in checks if v.get("verdict") in ("pass", "fail")]
    result["deliverable_judge"] = {
        **rate(sum(v["verdict"] == "pass" for v in evaluated), len(evaluated)),
        "attempted": len(checks),
    }
    result["duration_ms"] = distribution([row["usage"]["duration_ms"] for row in fresh])
    result["fresh_task_cost_usd"] = distribution(
        [row["usage"]["cost_usd"] for row in fresh if row.get("live_billing")]
    )
    result["coverage"] = {
        "tasks_planned": 36,
        "task_observations": len(tasks),
        "fresh_timed": len(fresh),
        "escalation_observed": sum("triggers" in row for row in tasks),
    }
    by_role, by_provider = usage_totals(tasks, pairs, calibration, reviewer, agent, judge)
    result["usage_by_agent"] = by_role
    result["usage_by_provider"] = by_provider
    return result


def paired_outcomes(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> dict[str, Any]:
    right = {(row["id"], row["run_index"]): row for row in b}
    result = {}
    for field in ("success", "deterministic_success"):
        counts: Counter[str] = Counter()
        for row in a:
            mate = right.get((row["id"], row["run_index"]))
            if mate is not None and type(row.get(field)) is bool and type(mate.get(field)) is bool:
                left_pass, right_pass = row[field], mate[field]
                counts[
                    "both"
                    if left_pass and right_pass
                    else "A_only"
                    if left_pass
                    else "B_only"
                    if right_pass
                    else "neither"
                ] += 1
        result[field] = {
            "matched": sum(counts.values()),
            **{k: counts[k] for k in ("both", "A_only", "B_only", "neither")},
        }
    return result
