import json
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pytest

from conductor.schemas import GoldenTask, TraceEvent
from eval.common import dataset_digest
from eval.data import Family
from eval.failure_evidence import (
    EvidenceError,
    Observation,
    Source,
    TaskRow,
    Trace,
    read_trace,
    task_catalogue,
)
from eval.run_failure_analysis import (
    analyze,
    describe,
    primary,
    publish,
    reviewer_summary,
    sanitize,
    task_signals,
)
from eval.run_tasks import task_dataset_paths


def source(**changes):
    return Source.model_validate(
        {
            "id": "fixture",
            "kind": "tasks",
            "split": "dev",
            "revision": "a" * 40,
            "path": "fixture.json",
            "sha256": "b" * 64,
            **changes,
        }
    )


def observation(*, expected=None, fault=False, interrupted=False, **changes):
    task = GoldenTask.model_validate(
        {
            "id": "fixture-001",
            "category": "tool_failure" if fault else "research_summary",
            "difficulty": "low",
            "goal": "Find the fixture dates.",
            "tools_mode": "fixture",
            "memory_seed": [],
            "scripted_approvals": [],
            "fault_injection": {"tool": "web_search", "mode": "error_once"} if fault else None,
            "expect": {
                "plan": {
                    "valid": True,
                    "min_subtasks": 1,
                    "max_subtasks": 3,
                    "specialists_include": ["writer"],
                },
                "tool_calls": [{"name": "web_search"}, {"name": "fetch_url"}],
                "must_not_call": [],
                "escalation": {"expected": bool(expected), "trigger": expected},
                "final_status": "completed",
                "deliverable_checks": ["Includes dates."],
            },
        }
    )
    row = TaskRow.model_validate(
        {
            "id": task.id,
            "run_index": 0,
            "category": task.category,
            "status": "failed",
            "success": False,
            "failures": ["unexpected_final_status"],
            "plan_valid": True,
            "expected_trigger": expected,
            **changes,
        }
    )
    return Observation(
        task,
        Family(family="fixture", fixture=None, use_memory=False, rationale="test"),
        row,
        source(),
        interrupted=interrupted,
    )


def event(seq, kind, name, status="ok", **meta):
    return TraceEvent(
        id=f"event-{seq}",
        task_id="task-id",
        seq=seq,
        ts=datetime(2026, 1, 1, tzinfo=UTC),
        type=kind,
        name=name,
        status=status,
        input=None,
        output=None,
        meta=meta,
        latency_ms=0,
        tokens_in=0,
        tokens_out=0,
        cost_usd=0,
    )


def test_overlapping_plan_escalation_and_tool_signals_keep_secondary_flags():
    item = observation(
        error="invalid_plan",
        plan_valid=False,
        forbidden=1,
        expected="low_plan_confidence",
        triggers=[],
    )
    classified = describe(item, Trace(False))
    assert classified["primary_class"] == "invalid_plan"
    assert set(classified["contributing_signals"]) == {"escalation_miss", "wrong_tool"}
    escalation = observation(
        expected="low_plan_confidence", triggers=[], failures=["unexpected_write"]
    )
    assert primary(task_signals(escalation, Trace(False))) == "escalation_miss"


def test_valid_plan_unrelated_failure_and_reviewer_rejection_are_unresolved():
    item = observation(error="timeout", tool_selection=False)
    trace = Trace(True, False, events=(event(3, "review", "review", "warning", verdict="reject"),))
    row = describe(item, trace)
    assert row["primary_class"] == "other"
    assert row["trace"]["coverage"] == "partial"
    assert row["contributing_signals"] == {}
    assert any("same inline Reviewer candidate" in gap for gap in row["gaps"])
    assert read_trace(item, None).available is False


def test_final_delivery_failure_is_not_a_reviewer_miss_even_after_acceptance():
    item = observation(
        status="completed",
        failures=["deliverable_failed"],
        judgments=[{"criterion": "Includes dates.", "verdict": "fail", "reason": "Missing dates."}],
    )
    row = describe(
        item, Trace(True, True, events=(event(1, "review", "review", verdict="accept"),))
    )
    assert (row["primary_class"], row["basis"]) == ("other", "judge-dependent")


def test_tool_class_requires_forbidden_write_or_affirmative_order_evidence():
    item = observation(tool_selection=False)
    fetching = event(1, "tool_call", "fetch_url")
    search = event(2, "tool_call", "web_search")
    assert primary(task_signals(item, Trace(True, True, events=(fetching,)))) == "other"
    assert primary(task_signals(item, Trace(True, True, events=(fetching, search)))) == "wrong_tool"
    assert primary(task_signals(item, Trace(True, False, events=(fetching, search)))) == "other"
    assert (
        primary(task_signals(observation(failures=["unexpected_write"]), Trace(False)))
        == "wrong_tool"
    )


def test_fault_class_requires_observed_injection_and_no_recovery():
    failure = event(1, "tool_call", "web_search", "error", fault_mode="error_once")
    recovered = event(2, "tool_call", "web_search")
    item = observation(fault=True, recovered=False, status="completed")
    assert (
        primary(task_signals(item, Trace(True, True, events=(failure,))))
        == "unrecovered_tool_failure"
    )
    assert primary(task_signals(item, Trace(True, True, events=(failure, recovered)))) == "other"
    http = event(1, "llm_call", "provider_attempt_failed", "error", http_status=503)
    assert primary(task_signals(item, Trace(True, True, events=(http,)))) == "other"


def test_interrupted_cell_has_no_task_failure_class():
    item = observation(
        interrupted=True, error="invalid_plan", plan_valid=False, stop_reason="groq_http_error"
    )
    row = describe(item, Trace(False))
    assert row["basis"] == "provider interruption"
    assert row["stop_reason"] == "groq_http_error"
    assert "primary_class" not in row and "contributing_signals" not in row


def test_standalone_reviewer_mismatch_requires_a_matched_label():
    values = [
        {"id": "bad", "run_index": 0, "label": "reject", "prediction": "accept"},
        {"id": "good", "run_index": 0, "label": "accept", "prediction": "reject"},
        {"id": "unavailable", "run_index": 0, "label": "accept", "error": "timeout"},
    ]
    labels = {"bad": "reject", "good": "accept", "unavailable": "accept"}
    result = reviewer_summary(values, labels, "fixture/reviewer", source())
    assert result["observed_errors"] == result["observations"] == 3
    assert result["class_counts"] == {"reviewer_miss": 1, "reviewer_false_reject": 1, "other": 1}
    with pytest.raises(EvidenceError, match="labels or membership"):
        reviewer_summary(values + values[:1], labels, "fixture/reviewer", source())


def report_source(root, *, name, revision, split, cases):
    path = root / f"{name}.json"
    parsed = {
        "git": revision,
        "evaluation_inputs_clean": True,
        "configuration": {
            "kind": "tasks",
            "split": split,
            "tools_mode": "fixture",
            "eval_mode": "live",
            "dataset_sha256": dataset_digest(task_dataset_paths()),
            "synthetic": False,
            "ids": [case[0] for case in cases],
            "repeat": 1,
        },
        "runs": len(cases),
        "results": [
            {
                "id": item,
                "run_index": 0,
                "category": category,
                "status": "failed",
                "expected_trigger": trigger,
                "triggers": [] if trigger else None,
                "plan_valid": True,
                "success": False,
                "failures": ["unexpected_final_status"],
            }
            for item, category, trigger in cases
        ],
    }
    return write_source(path, parsed, name, split)


def write_source(path, report, name, split):
    path.write_text(json.dumps(report), encoding="utf-8")
    return {
        "id": name,
        "kind": "tasks",
        "split": split,
        "revision": report["git"],
        "path": path.name,
        "sha256": sha256(path.read_bytes()).hexdigest(),
    }


def write_manifest(root, sources):
    p = root / "manifest.json"
    p.write_text(json.dumps({"version": 1, "sources": sources}), encoding="utf-8")
    return p


def test_dev_and_heldout_cohorts_with_repeated_ids_remain_separate(tmp_path):
    catalogue, _ = task_catalogue()
    dev_case = catalogue["dev"]["ambiguous_goal-001"]
    other = catalogue["dev"]["research_summary-001"]
    held = next(iter(catalogue["test"].values()))

    def record(task):
        return task.id, task.category, task.expect.escalation.trigger

    a = report_source(
        tmp_path,
        name="dev-a",
        revision="a" * 40,
        split="dev",
        cases=[record(dev_case), record(other)],
    )
    b = report_source(
        tmp_path, name="dev-b", revision="b" * 40, split="dev", cases=[record(dev_case)]
    )
    heldout = report_source(
        tmp_path, name="held", revision="a" * 40, split="test", cases=[record(held)]
    )
    manifest = write_manifest(tmp_path, [a, b, heldout])
    report = analyze(manifest, {})
    a_row, b_row, held_row = report["task_cohorts"]
    assert a_row["observations"] == a_row["failed_observations"] == 2
    assert a_row["class_counts"]["escalation_miss"] == a_row["class_counts"]["other"] == 1
    assert a_row["largest_dev_classes"] == ["escalation_miss", "other"]
    assert b_row["members"][0] not in a_row["members"]
    assert a_row["revision"] != b_row["revision"] and held_row["largest_dev_classes"] == []
    output = tmp_path / "output"
    publish(report, output)
    first = {p.name: p.read_bytes() for p in output.iterdir()}
    publish(analyze(manifest, {}), output)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == first
    assert b"Retrospective held-out task failures" in first["failures.md"]
    assert all(
        failure["trace"]["coverage"] == "unavailable"
        for c in report["task_cohorts"]
        for failure in c["failures"]
    )


@pytest.mark.parametrize(
    "corruption",
    ["hash", "revision", "duplicate-row", "duplicate-source", "wrong-split", "success"],
)
def test_inconsistent_evidence_is_rejected(tmp_path, corruption):
    src = report_source(
        tmp_path,
        name="dev",
        revision="a" * 40,
        split="dev",
        cases=[("research_summary-001", "research_summary", None)],
    )
    path = tmp_path / src["path"]
    report = json.loads(path.read_bytes())
    inputs = [src]
    if corruption == "hash":
        path.write_bytes(path.read_bytes() + b" ")
    elif corruption == "revision":
        src["revision"] = "b" * 40
    elif corruption == "wrong-split":
        src["split"] = "test"
    elif corruption == "duplicate-source":
        inputs.append({**src, "id": "mirror"})
    else:
        if corruption == "duplicate-row":
            report["runs"] = 2
            report["results"].append(deepcopy(report["results"][0]))
        else:
            report["results"][0]["success"] = True
        inputs[0] = write_source(path, report, "dev", "dev")
    with pytest.raises(EvidenceError):
        analyze(write_manifest(tmp_path, inputs), {})


def test_export_redacts_keys_addresses_and_never_exports_raw_trace_fields(tmp_path):
    item = observation(error="gsk_testsecret someone@example.test")
    trace = Trace(
        True, True, events=(event(1, "tool_call", "web_search", authorization="raw-trace-body"),)
    )
    result = sanitize(describe(item, trace))
    assert "gsk_testsecret" not in json.dumps(result) and "someone@example.test" not in json.dumps(
        result
    )
    assert "raw-trace-body" not in json.dumps(result)
    (tmp_path / "failures.md").write_bytes(b"prior failure evidence")
    with pytest.raises(EvidenceError, match="overwrite"):
        publish(
            {
                "sources": [],
                "task_cohorts": [],
                "standalone_reviewer": [],
                "provider_interruptions": [],
                "excluded_coverage": [],
            },
            tmp_path,
        )
    assert (tmp_path / "failures.md").read_bytes() == b"prior failure evidence"
    assert not (tmp_path / "failures.json").exists()


def test_official_archives_support_report_only_reproduction():
    root = Path(__file__).resolve().parents[1]
    result = analyze(root / "reports/failure-analysis-sources.json", {})
    cohorts = {row["cohort"]: row for row in result["task_cohorts"]}
    assert cohorts["t11-dev"]["largest_dev_classes"] == ["escalation_miss", "other"]
    assert cohorts["t12-b-partial/A"]["failed_observations"] == 3
    assert cohorts["t12-a-memory/off"]["failed_observations"] == 1
    assert cohorts["t11-heldout"]["largest_dev_classes"] == []
    assert [r["stop_reason"] for r in result["provider_interruptions"]] == ["groq_http_error"]
    assert all(
        f["trace"]["coverage"] == "unavailable" for c in cohorts.values() for f in c["failures"]
    )
