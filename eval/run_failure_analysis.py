"""Export deterministic, cohort-scoped failure analysis from existing evidence."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from typing import Any

from conductor.schemas import TraceType
from conductor.trace.redaction import safe_trace
from eval.failure_evidence import (
    EvidenceError,
    Manifest,
    Observation,
    Source,
    TaskRow,
    Trace,
    comparison_rows,
    read_json,
    read_source,
    read_trace,
    reviewer_labels,
    task_catalogue,
    task_rows,
    validate_task,
)
from eval.run_provider_comparison import Corpus
from eval.run_tasks import ordered, recovered_after_fault

CLASS_RULES = {
    "invalid_plan": "Recorded invalid-plan failure or an observed final plan validation failure.",
    "unrecovered_tool_failure": "A traced fixture fault followed by failed recovery under the golden-task rule.",
    "escalation_miss": "An evaluator-recorded or directly observed trigger expectation mismatch.",
    "wrong_tool": "An affirmative forbidden, unexpected-write, or verified out-of-order tool signal.",
    "reviewer_miss": "A Reviewer acceptance opposed by a matched trusted reject label.",
    "reviewer_false_reject": "A Reviewer rejection opposed by a matched trusted accept label.",
    "other": "The evidence does not support a more specific class.",
}


def primary(signals: dict[str, str]) -> str:
    return next((name for name in CLASS_RULES if name in signals), "other")


def task_signals(item: Observation, trace: Trace) -> dict[str, str]:
    row, task = item.row, item.task
    expected = task.expect.escalation.trigger
    validations = [event for event in trace.events if event.type == TraceType.PLAN_VALIDATED]
    tools = [event for event in trace.events if event.type == TraceType.TOOL_CALL]
    successful = [event.name for event in tools if event.status == "ok"]
    wanted = [call.name for call in task.expect.tool_calls]
    signals = {}
    if row.error == "invalid_plan" or (
        row.plan_valid is False and validations and validations[-1].status == "error"
    ):
        signals["invalid_plan"] = "The final plan was recorded as invalid."
    fault = task.fault_injection
    if (
        fault is not None
        and trace.complete_sequence
        and row.recovered is False
        and row.status is not None
        and any(
            event.name == fault.tool and event.meta.get("fault_mode") == fault.mode
            for event in tools
        )
        and not recovered_after_fault(task, trace.events, row.status)
    ):
        signals["unrecovered_tool_failure"] = (
            "The configured fault was observed without the required recovery."
        )
    if "escalation_expectation" in row.failures or (
        row.triggers is not None and set(row.triggers) != ({expected} if expected else set())
    ):
        signals["escalation_miss"] = (
            "The recorded approval triggers or levels differed from the expectation."
        )
    if row.forbidden or "unexpected_write" in row.failures:
        signals["wrong_tool"] = (
            "The evaluator recorded a forbidden call or an unexpected successful write."
        )
    elif (
        trace.complete_sequence
        and row.tool_selection is False
        and Counter(wanted) <= Counter(successful)
        and not ordered(wanted, successful)
    ):
        signals["wrong_tool"] = (
            "All required calls occurred successfully, but their order differed."
        )
    return signals


def trace_details(trace: Trace) -> dict[str, Any]:
    details = []
    for event in trace.events:
        if event.type not in {
            TraceType.TOOL_CALL,
            TraceType.PLAN_VALIDATED,
            TraceType.REVIEW,
            TraceType.APPROVAL_REQUESTED,
            TraceType.APPROVAL_RESOLVED,
            TraceType.ERROR,
        } and not (event.type == TraceType.LLM_CALL and event.meta.get("http_status") is not None):
            continue
        detail = {
            "seq": event.seq,
            "type": event.type,
            "name": event.name,
            "status": event.status,
            **{
                key: event.meta[key]
                for key in (
                    "subtask_id",
                    "attempt",
                    "score",
                    "verdict",
                    "level",
                    "decision",
                    "fault_mode",
                    "http_status",
                )
                if isinstance(event.meta.get(key), (str, int, float))
            },
        }
        if isinstance(event.output, dict):
            for key in ("code", "error"):
                if isinstance(event.output.get(key), str):
                    detail[key] = event.output[key]
        details.append(detail)
    return {
        "coverage": "recorded"
        if trace.complete_sequence
        else "partial"
        if trace.available
        else "unavailable",
        "plan_confidence": trace.confidence,
        "events": details,
    }


def describe(item: Observation, trace: Trace) -> dict[str, Any]:
    row, task = item.row, item.task
    signals = {} if item.interrupted else task_signals(item, trace)
    chosen = primary(signals)
    checks = row.judgments or []
    judge = any(check.verdict == "fail" or check.error for check in checks)
    deterministic = row.deterministic_success is False or any(
        label
        in {
            "unscripted_approval",
            "unused_scripted_approval",
            "unexpected_final_status",
            "escalation_expectation",
            "unexpected_write",
            "tool_expectation",
            "plan_expectation",
            "recovery_unobserved",
            "report_integrity",
            "forbidden_tool",
            "safety_violation",
        }
        for label in row.failures
    )
    basis = (
        "mixed"
        if judge and deterministic
        else "judge-dependent"
        if judge
        else ("deterministic expectation" if deterministic else "execution or unresolved")
    )
    gaps = []
    if not trace.complete_sequence:
        gaps.append(
            "Task trace unavailable or incomplete. Report-level outcomes remain observable."
        )
    if row.judgments is None and task.expect.deliverable_checks:
        gaps.append("No independent deliverable check recorded for this observation.")
    if judge or any(event.type == TraceType.REVIEW for event in trace.events):
        gaps.append(
            "No matched external verdict for the same inline Reviewer candidate is recorded."
        )
    if row.tool_selection is False and "wrong_tool" not in signals:
        gaps.append("The unmet tool expectation does not establish an incorrect invocation.")
    if row.recovered is False and "unrecovered_tool_failure" not in signals:
        gaps.append(
            "Recovery was unverified. A traced fixture fault and failed recovery are required for attribution."
        )
    if not item.interrupted and chosen == "other":
        gaps.append("Available evidence does not support a more specific primary class.")
    role = {
        "identity": item.identity,
        "source": item.source.id,
        "revision": item.source.revision,
        "split": item.source.split,
        "cohort": item.cohort,
        "task": task.id,
        "family": item.family.family,
        "repeat": row.run_index,
        "category": task.category,
        "expected": {
            "final_status": task.expect.final_status,
            "plan": task.expect.plan.model_dump(mode="json"),
            "ordered_tools": [call.name for call in task.expect.tool_calls],
            "forbidden_tools": task.expect.must_not_call,
            "escalation": task.expect.escalation.model_dump(mode="json"),
            "deliverable_checks": task.expect.deliverable_checks,
        },
        "actual": {
            "status": row.status,
            "error": row.error,
            "plan_first": row.plan_first,
            "plan_valid": row.plan_valid,
            "tool_selection": row.tool_selection,
            "triggers": row.triggers,
            "recovered": row.recovered,
            "failures": row.failures,
            "judgments": [check.model_dump() for check in checks],
        },
        "trace": trace_details(trace),
        "gaps": gaps,
    }
    if item.interrupted:
        return {**role, "stop_reason": row.stop_reason, "basis": "provider interruption"}
    return {
        **role,
        "basis": basis,
        "primary_class": chosen,
        "primary_evidence": signals.get(chosen, CLASS_RULES[chosen]),
        "contributing_signals": {key: why for key, why in signals.items() if key != chosen},
    }


def reviewer_summary(
    evidence: list[dict[str, Any]], labels: dict[str, str], cohort: str, source: Source
) -> dict[str, Any]:
    errors = []
    seen: set[tuple[str, int]] = set()
    for row in evidence:
        key = (row["id"], row["run_index"])
        if (
            type(key[1]) is not int
            or key[1] < 0
            or key in seen
            or labels.get(key[0]) != row["label"]
        ):
            raise EvidenceError(
                "Reviewer observations differ from their frozen labels or membership"
            )
        seen.add(key)
        actual = row.get("prediction")
        if actual in ("accept", "reject") and row.get("error"):
            raise EvidenceError("Standalone Reviewer outcome conflicts with its error")
        if actual not in ("accept", "reject"):
            if not row.get("error"):
                raise EvidenceError("Missing standalone Reviewer outcome")
            failure_class = "other"
        elif row["label"] != actual:
            failure_class = "reviewer_miss" if actual == "accept" else "reviewer_false_reject"
        else:
            continue
        errors.append(
            {
                "case": key[0],
                "repeat": key[1],
                "expected": row["label"],
                "actual": actual,
                "class": failure_class,
                "error": row.get("error"),
            }
        )
    return {
        "cohort": cohort,
        "revision": source.revision,
        "observations": len(evidence),
        "observed_errors": len(errors),
        "errors": errors,
        "class_counts": dict(Counter(item["class"] for item in errors)),
    }


def sanitize(value: Any) -> Any:
    # Redact fields independently so the report as a whole is never truncated.
    if isinstance(value, dict):
        return {key: sanitize(child) for key, child in value.items()}
    if isinstance(value, (tuple, list)):
        return [sanitize(child) for child in value]
    if isinstance(value, str):
        clean = safe_trace(value)
        return clean[:500] if isinstance(clean, str) else "[redacted or truncated]"
    return value


def analyze(manifest_path: Path, trace_roots: dict[str, Path]) -> dict[str, Any]:
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    sources = manifest.sources
    if (
        len({source.id for source in sources}) != len(sources)
        or len({source.sha256 for source in sources}) != len(sources)
        or not trace_roots.keys() <= {source.id for source in sources}
    ):
        raise EvidenceError("Duplicate source or unknown trace selection")
    root = manifest_path.parent
    catalogue, families = task_catalogue()
    labels, reviewer_digest = reviewer_labels()
    observations: dict[str, list[Observation]] = defaultdict(list)
    auxiliary, interruptions, provenance, exclusions = [], [], [], []
    claimed: set[str] = set()
    for source in sources:
        report = read_source(root, source)
        config = report["configuration"]
        provenance.append(
            {
                "id": source.id,
                "kind": source.kind,
                "path": source.path.as_posix(),
                "sha256": source.sha256,
                "revision": source.revision,
                "split": source.split,
                "dataset_sha256": config.get("dataset_sha256")
                or config["campaign"]["frozen_sha256"],
            }
        )
        if source.kind == "reviewer":
            if source.split != "reviewer" or config["dataset_sha256"] != reviewer_digest:
                raise EvidenceError("Incompatible standalone Reviewer report")
            auxiliary.append(reviewer_summary(report["results"], labels, source.id, source))
            continue
        if source.split == "reviewer":
            raise EvidenceError("Task inputs require a task dataset split")
        tasks = catalogue[source.split]
        stopped: list[dict[str, Any]] = []
        if source.kind == "provider_comparison_partial":
            complete, stopped = comparison_rows(root, source, report, Corpus.frozen())
            regular = [
                (row["setup"], row["evidence"])
                for row in complete
                if (row["kind"] == "tasks" and "category" in row["evidence"])
            ]
            for setup in ("A", "B"):
                cases = [
                    r["evidence"]
                    for r in complete
                    if r["kind"] == "reviewer" and r["setup"] == setup
                ]
                if cases:
                    auxiliary.append(
                        reviewer_summary(cases, labels, f"{source.id}/{setup}", source)
                    )
            exclusions.append(
                {
                    "source": source.id,
                    "unstarted": len(report["metrics"]["missing_cells"]) - len(stopped),
                    "separate_measurements": sum(
                        row["kind"] != "tasks" or "category" not in row["evidence"]
                        for row in complete
                    ),
                    "sealed_tasks_by_setup": dict.fromkeys(("A", "B"), 0)
                    | dict(Counter(setup for setup, _ in regular)),
                }
            )
        else:
            regular = list(task_rows(source, report, tasks))
        for arm, raw, interrupted in [
            *((arm, row, False) for arm, row in regular),
            *((row["setup"], row["evidence"], True) for row in stopped),
        ]:
            task_row = TaskRow.model_validate(raw)
            task = tasks[task_row.id]
            item = Observation(task, families[task.id], task_row, source, arm, interrupted)
            if item.identity in claimed:
                raise EvidenceError("Duplicate task observation identity")
            claimed.add(item.identity)
            validate_task(task_row, task, interrupted=interrupted)
            if (
                not interrupted
                and source.kind == "memory"
                and (
                    task_row.category != "memory_pair"
                    or families[task.id].use_memory != (arm == "on")
                )
            ):
                raise EvidenceError("Unexpected memory pair arm")
            if interrupted:
                interruptions.append(describe(item, read_trace(item, trace_roots.get(source.id))))
            else:
                observations[item.cohort].append(item)
        if source.diagnostic:
            probe = read_json(root, source.diagnostic)
            incident = [row for row in interruptions if row["source"] == source.id]
            if (
                len(incident) != 1
                or probe["historical_revision"] != source.revision
                or probe["dispatch_count"] != 1
                or probe["mode"] != "live"
                or probe["outcome"] != "http_error"
            ):
                raise EvidenceError(
                    "Diagnostic provenance differs from the historical interruption"
                )
            incident[0]["isolated_diagnostic"] = {
                "path": source.diagnostic.path.as_posix(),
                "sha256": source.diagnostic.sha256,
                **{
                    k: probe[k]
                    for k in (
                        "revision",
                        "request_key",
                        "dispatch_count",
                        "http_status",
                        "error_category",
                    )
                },
            }
    cohorts = []
    for cohort, items in sorted(observations.items()):
        failures = [
            describe(item, read_trace(item, trace_roots.get(item.source.id)))
            for item in sorted(items, key=lambda item: item.identity)
            if not item.row.success
        ]
        counts = Counter(row["primary_class"] for row in failures)
        largest = max(counts.values(), default=0)
        cohorts.append(
            {
                "cohort": cohort,
                "revision": items[0].source.revision,
                "split": items[0].source.split,
                "observations": len(items),
                "failed_observations": len(failures),
                "members": sorted(item.identity for item in items),
                "class_counts": {name: counts[name] for name in CLASS_RULES},
                "largest_dev_classes": (
                    [name for name in CLASS_RULES if largest and counts[name] == largest]
                    if items[0].source.split == "dev"
                    else []
                ),
                "failures": failures,
            }
        )
    analysis = {
        "schema_version": 1,
        "classification_precedence": list(CLASS_RULES),
        "rules": CLASS_RULES,
        "sources": provenance,
        "task_cohorts": cohorts,
        "standalone_reviewer": auxiliary,
        "provider_interruptions": interruptions,
        "excluded_coverage": exclusions,
    }
    return {key: sanitize(value) for key, value in analysis.items()}


def markdown(result: dict[str, Any]) -> str:
    def compact(value: Any) -> str:
        return escape(
            json.dumps(value, ensure_ascii=False, separators=(", ", ": ")), quote=False
        ).replace(chr(96), "&#96;")

    def task_lines(row: dict[str, Any]) -> list[str]:
        expected, actual = row["expected"], row["actual"]
        lines = [
            f"Observation {compact(row['identity'])}. Goal family {compact(row['family'])}.",
            f"- Status expected **{expected['final_status']}**, observed **{actual['status'] or 'unavailable'}**. "
            f"Recorded error {compact(actual['error'])}.",
            f"- Final plan expected valid {compact(expected['plan']['valid'])}, observed {compact(actual['plan_valid'])}. "
            f"First-attempt validity {compact(actual['plan_first'])}.",
            f"- Required ordered calls {compact(expected['ordered_tools'])}. Tool expectation met "
            f"{compact(actual['tool_selection'])}.",
            f"- Expected escalation {compact(expected['escalation']['trigger'])} at level "
            f"{compact(expected['escalation']['level'])}. Recorded triggers {compact(actual['triggers'])}.",
            f"- Evaluator recorded {compact(actual['failures'])}.",
        ]
        for check in actual["judgments"]:
            lines.append(
                f"- Independent Judge {compact(check['criterion'])} — "
                f"{compact(check['verdict'] or check['error'])}. {compact(check['reason'])}"
            )
        trace = row["trace"]
        lines.append(
            f"- Trace coverage {trace['coverage']}. Plan confidence {compact(trace['plan_confidence'])}."
        )
        for event in trace["events"]:
            details = {
                key: value
                for key, value in event.items()
                if key not in ("seq", "type", "name", "status")
            }
            suffix = f" · {compact(details)}" if details else ""
            lines.append(
                f"  - #{event['seq']} {compact(event['name'])} — {event['status']}{suffix}"
            )
        lines.extend(f"- Evidence limit {escape(gap)}" for gap in row["gaps"])
        return lines

    lines = [
        "# T12-C failure analysis",
        "",
        "This report uses only the selected sealed evaluation records. Classifications describe observed "
        "failure signals. They do not establish root causes.",
        "",
        "## Selected evidence",
        "",
    ]
    for src in result["sources"]:
        lines.append(
            f"- **{escape(src['id'])}** — {compact(src['path'])}, {src['split']} split, "
            f"revision `{src['revision']}`, SHA-256 `{src['sha256']}`."
        )
    lines.extend(["", "## Classification precedence", ""])
    lines.extend(
        f"{index}. **{key}** — {rule}" for index, (key, rule) in enumerate(CLASS_RULES.items(), 1)
    )
    for split in ("dev", "test"):
        lines.extend(
            [
                "",
                "## Dev task failures"
                if split == "dev"
                else "## Retrospective held-out task failures",
                "",
            ]
        )
        if split == "test":
            lines.extend(["Held-out evidence is excluded from dev improvement selection.", ""])
        for cohort in result["task_cohorts"]:
            if cohort["split"] != split:
                continue
            lines.extend(
                [
                    f"### {escape(cohort['cohort'])}",
                    "",
                    f"{cohort['failed_observations']} failures in {cohort['observations']} sealed task observations "
                    f"at revision `{cohort['revision']}`.",
                    "",
                    "| Primary class | Count / failed observations |",
                    "|---|---:|",
                ]
            )
            lines.extend(
                f"| {name} | {count}/{cohort['failed_observations']} |"
                for name, count in cohort["class_counts"].items()
            )
            if split == "dev":
                largest = ", ".join(cohort["largest_dev_classes"]) or "none"
                lines.extend(["", f"Largest observed dev class or tied classes — **{largest}**."])
            for row in cohort["failures"]:
                lines.extend(
                    [
                        "",
                        f"#### {escape(row['task'])} · repeat {row['repeat']}",
                        "",
                        f"**{row['primary_class']}** ({row['basis']}). {escape(row['primary_evidence'])}",
                        *task_lines(row),
                    ]
                )
                for name, reason in row["contributing_signals"].items():
                    lines.append(f"- Contributing {name} signal. {escape(reason)}")
    lines.extend(["", "## Standalone Reviewer evidence", ""])
    for reviewer in result["standalone_reviewer"]:
        lines.extend(
            [
                f"### {escape(reviewer['cohort'])}",
                "",
                f"{reviewer['observed_errors']}/{reviewer['observations']} cases had a mismatched verdict "
                f"or missing assessment. Classes {compact(reviewer['class_counts'])}.",
            ]
        )
        lines.extend(f"- {compact(row)}" for row in reviewer["errors"])
        lines.append("")
    lines.extend(["## Provider interruptions and unmeasured observations", ""])
    for row in result["provider_interruptions"]:
        lines.extend(
            [
                f"### {escape(row['cohort'])} · {escape(row['task'])} · repeat {row['repeat']}",
                "",
                f"Recorded stop reason {compact(row['stop_reason'])}. This cell has no task failure class.",
                *task_lines(row),
            ]
        )
        if "isolated_diagnostic" in row:
            lines.append(f"- Separate diagnostic {compact(row['isolated_diagnostic'])}")
    lines.extend(f"- Excluded coverage {compact(row)}" for row in result["excluded_coverage"])
    lines.extend(
        [
            "",
            "## Limits and T12-D handoff",
            "",
            "- Compare counts within each source revision, split, setup and condition. Source and aggregate "
            "copies of the same observation contribute once. Retain repeat identities and group shared goals "
            "by frozen family when interpreting counts.",
            "- Inline Specialist review and independent final-deliverable judging assess different objects. "
            "Standalone Reviewer labels support their own error analysis.",
            "- The reciprocal Judges and incomplete Setup B task coverage limit provider comparisons. "
            "Small samples and missing trace excerpts limit causal attribution.",
            "- Use the dev cohort counts and contributing signals for owner review. The `other` category "
            "collects unresolved symptoms and is not a single root cause. Prompt selection remains pending.",
        ]
    )
    return "\n".join(lines) + "\n"


def publish(result: dict[str, Any], directory: Path) -> None:
    outputs = {
        directory / "failures.md": markdown(result).encode("utf-8"),
        directory / "failures.json": (
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8"),
    }
    for path, data in outputs.items():
        if path.is_symlink() or path.exists() and path.read_bytes().replace(b"\r\n", b"\n") != data:
            raise EvidenceError(
                "Refusing to overwrite existing failure evidence. Select a fresh output directory."
            )
    directory.mkdir(parents=True, exist_ok=True)
    for path, data in outputs.items():
        if not path.exists():
            with path.open("xb") as file:
                file.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--trace-root", action="append", default=[], metavar="SOURCE=PATH")
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    args = parser.parse_args()
    try:
        roots: dict[str, Path] = {}
        for entry in args.trace_root:
            source, sep, path = entry.partition("=")
            if not sep or not source or not path or source in roots:
                raise EvidenceError("Expected a unique SOURCE=PATH trace selection")
            roots[source] = Path(path)
        publish(analyze(args.manifest, roots), args.output_dir)
    except EvidenceError as error:
        parser.exit(2, f"Failure analysis refused: {error}\n")
    except (OSError, KeyError, IndexError, ValueError, TypeError, sqlite3.Error):
        parser.exit(2, "Failure analysis refused: malformed or unreadable evidence\n")
    print(args.output_dir / "failures.md")
    print(args.output_dir / "failures.json")


if __name__ == "__main__":
    main()
