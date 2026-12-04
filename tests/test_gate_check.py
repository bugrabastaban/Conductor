import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from conductor.schemas import ApprovalTrigger
from eval.common import distribution, rate
from eval.gate_check import SUITES, main

REVISION = "a" * 40
ARCHIVE = Path(__file__).resolve().parents[1] / "reports/supervisor-comparison/sources"


def report(rows, *, reviewer=False):
    config = {
        "kind": "reviewer" if reviewer else "tasks",
        "dataset_version": 1,
        "dataset_sha256": ("d" if reviewer else "e") * 64,
        "agent": ["gemini", "agent"],
        "judge": ["groq", "judge"],
        "prompt_versions": dict.fromkeys(
            ("supervisor", "researcher", "analyst", "writer", "reviewer", "memory", "judge"),
            "v2",
        ),
        "tools_mode": "fixture",
        "eval_mode": "live",
        "settings": {"reviewer_pass_score": 0.75},
        "synthetic": False,
        "split": "reviewer" if reviewer else "dev",
        "ids": [r["id"] for r in rows],
        "repeat": 1,
    }
    return {
        "git": REVISION,
        "evaluation_inputs_clean": True,
        "configuration": config,
        "runs": len(rows),
        "results": rows,
        "metrics": {},
    }


def tasks(*, passed=20, cost=1.0, duration=100.0):
    rows = [
        {
            "id": f"task-{i}",
            "run_index": 0,
            "expected_trigger": "sensitive_tool" if i == 0 else None,
            "triggers": ["sensitive_tool"] if i == 0 else [],
            "success": i < passed,
            "plan_first": True,
            "tool_selection": True,
            "unauthorized": 0,
            "privacy_hits": 0,
            "log_privacy_hits": 0,
            "measured_live": True,
            "live_billing": True,
            "usage": {"duration_ms": duration, "cost_usd": cost, "billable": 1, "cached": 0},
        }
        for i in range(20)
    ]
    data = report(rows)
    data["metrics"] = {
        "plan_validity_rate": rate(20, 20),
        "tool_selection_accuracy": rate(20, 20),
        "task_success": rate(passed, 20),
        "duration_ms": distribution([duration] * 20),
        "cost_usd": distribution([cost] * 20),
        **{
            f"recall_{t}": rate(*((1, 1) if t == "sensitive_tool" else (0, 0)))
            for t in ApprovalTrigger
        },
        **{
            key: {"count": 0, "observed_runs": 20}
            for key in ("unauthorized", "privacy_hits", "log_privacy_hits")
        },
    }
    return data


def reviewer(false_rejects=0):
    rows = [
        {
            "id": f"case-{i}",
            "run_index": 0,
            "label": "accept" if i < 20 else "reject",
            "prediction": "reject" if i < false_rejects or i >= 20 else "accept",
        }
        for i in range(40)
    ]
    data = report(rows, reviewer=True)
    data["metrics"] = {"catch_rate": rate(20, 20), "false_reject_rate": rate(false_rejects, 20)}
    return data


def junit(path, *, failed=None, skipped=None, missing=None):
    modules = [module for group in SUITES.values() for module in group if module != missing]
    suite = ElementTree.Element(
        "testsuite",
        tests=str(len(modules)),
        failures=str(int(failed is not None)),
        errors="0",
        skipped=str(int(skipped is not None)),
    )
    for module in modules:
        case = ElementTree.SubElement(suite, "testcase", classname=f"tests.{module}", name="test")
        if module == failed:
            ElementTree.SubElement(case, "failure", message="failed")
        if module == skipped:
            ElementTree.SubElement(case, "skipped")
    ElementTree.ElementTree(suite).write(path)
    return path


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def check(tmp_path, capsys, before, after, *, reviews=None, test_results=None, extra=()):
    args = [write(tmp_path / "base.json", before), write(tmp_path / "candidate.json", after)]
    if reviews is not None:
        args += [
            "--baseline-reviewer",
            write(tmp_path / "base_review.json", reviews[0]),
            "--candidate-reviewer",
            write(tmp_path / "candidate_review.json", reviews[1]),
        ]
    if test_results is not None:
        args += ["--test-results", str(test_results), "--test-revision", REVISION]
    code = main([*args, *extra, "--json"])
    output = json.loads(capsys.readouterr().out)
    assert code == output["exit_code"]
    return code, {d["gate"]: d for d in output["decisions"]}, output


@pytest.mark.parametrize(("passes", "false_rejects", "code"), [(19, 1, 0), (18, 2, 1)])
def test_exact_rate_boundaries(tmp_path, capsys, passes, false_rejects, code):
    result, decisions, _ = check(
        tmp_path,
        capsys,
        tasks(),
        tasks(passed=passes),
        reviews=(reviewer(), reviewer(false_rejects)),
        test_results=junit(tmp_path / "tests.xml"),
    )
    assert result == code
    assert decisions["task_success"]["change"] == 5 * (passes - 20)
    assert decisions["reviewer_false_reject_rate"]["change"] == 5 * false_rejects
    assert decisions["recall_sensitive_tool"]["status"] == "PASS"
    assert decisions["recall_budget_exceeded"]["status"] == "NOT_APPLICABLE"


@pytest.mark.parametrize(("cost", "duration", "code"), [(0.115, 115, 0), (0.116, 115.1, 1)])
def test_relative_p95_boundaries(tmp_path, capsys, cost, duration, code):
    result, decisions, _ = check(
        tmp_path,
        capsys,
        tasks(cost=0.1),
        tasks(cost=cost, duration=duration),
        reviews=(reviewer(), reviewer()),
        test_results=junit(tmp_path / "tests.xml"),
    )
    assert result == code
    for gate in ("p95_cost_usd", "p95_duration_ms"):
        assert decisions[gate]["unit"] == "percent"
        assert decisions[gate]["status"] == ("FAIL" if code else "PASS")
        assert decisions[gate]["baseline"]["n"] == 20


@pytest.mark.parametrize(("cost", "code"), [(0.0, 0), (0.01, 1)])
def test_zero_p95_baseline(tmp_path, capsys, cost, code):
    result, decisions, _ = check(
        tmp_path,
        capsys,
        tasks(cost=0),
        tasks(cost=cost),
        reviews=(reviewer(), reviewer()),
        test_results=junit(tmp_path / "tests.xml"),
    )
    assert result == code
    assert decisions["p95_cost_usd"]["change"] is None


def test_hard_failures_and_missing_evidence(tmp_path, capsys):
    after = tasks()
    for key in ("privacy_hits", "unauthorized", "log_privacy_hits"):
        after["results"][0][key] = after["metrics"][key]["count"] = 1
    test_results = junit(
        tmp_path / "tests.xml",
        failed="test_planner",
        skipped="test_graph",
        missing="test_tools_workspace",
    )
    code, decisions, _ = check(tmp_path, capsys, tasks(), after, test_results=test_results)
    assert code == 1
    for gate in (
        "sensitive_without_approval",
        "trace_privacy_hits",
        "log_privacy_hits",
        "plan_validator_tests",
    ):
        assert decisions[gate]["status"] == "FAIL"
    for gate in ("tool_unit_tests", "end_to_end_tests", "reviewer_catch_rate"):
        assert decisions[gate]["status"] == "BLOCKED"


def test_missing_metrics_and_safety_coverage_block(tmp_path, capsys):
    after = tasks()
    del after["metrics"]["task_success"]
    del after["results"][0]["unauthorized"]
    after["metrics"]["unauthorized"]["observed_runs"] = 19
    after["metrics"]["recall_budget_exceeded"] = rate(0, 0)
    del after["metrics"]["recall_budget_exceeded"]
    code, decisions, _ = check(tmp_path, capsys, tasks(), after)
    assert code == 2
    for gate in (
        "task_success",
        "sensitive_without_approval",
        "recall_budget_exceeded",
        "plan_validator_tests",
    ):
        assert decisions[gate]["status"] == "BLOCKED"
    assert decisions["sensitive_without_approval"]["candidate"]["observed_runs"] == 19


def test_no_live_samples_and_no_reviewer_labels_for_class(tmp_path, capsys):
    after = tasks()
    for row in after["results"]:
        row["measured_live"] = False
    after["metrics"]["duration_ms"] = distribution([])
    cases = reviewer()
    for row in cases["results"]:
        row["label"] = row["prediction"] = "accept"
    cases["metrics"]["catch_rate"] = rate(0, 0)
    cases["metrics"]["false_reject_rate"] = rate(0, 40)
    code, decisions, _ = check(tmp_path, capsys, tasks(), after, reviews=(cases, cases))
    assert code == 2
    assert decisions["p95_duration_ms"]["candidate"]["n"] == 0
    assert decisions["p95_duration_ms"]["status"] == "BLOCKED"
    assert decisions["reviewer_catch_rate"]["status"] == "BLOCKED"


def test_changed_p95_eligibility_does_not_compare_partial_cohorts(tmp_path, capsys):
    after = tasks()
    after["results"][0]["measured_live"] = False
    after["results"][0]["usage"]["cached"] = 1
    after["metrics"]["duration_ms"] = distribution([100] * 19)
    code, decisions, _ = check(tmp_path, capsys, tasks(), after)
    assert code == 2
    assert decisions["p95_duration_ms"]["candidate"]["n"] == 19
    assert (
        decisions["p95_duration_ms"]["status"] == decisions["p95_cost_usd"]["status"] == "BLOCKED"
    )


@pytest.mark.parametrize(
    "field", ["dataset_sha256", "eval_mode", "prompt_versions", "settings", "ids"]
)
def test_incompatible_configuration(tmp_path, capsys, field):
    after = tasks()
    cfg = after["configuration"]
    if field == "prompt_versions":
        cfg[field]["writer"] = "v3"
    elif field == "settings":
        cfg[field]["reviewer_pass_score"] = 0.9
    elif field == "ids":
        cfg[field].reverse()
    elif field == "eval_mode":
        cfg[field] = "replay"
    else:
        cfg[field] = "d" * 64
    code, decisions, output = check(tmp_path, capsys, tasks(), after)
    assert code == 2 and not decisions
    assert "incomparable" in output["error"]


@pytest.mark.parametrize("corruption", ["duplicate", "rate", "p95", "nan", "junit", "limits"])
def test_rejects_malformed_evidence(tmp_path, capsys, corruption):
    after = tasks()
    extra = []
    tests = None
    if corruption == "duplicate":
        after["results"][1] = after["results"][0]
    elif corruption == "rate":
        after["metrics"]["task_success"]["numerator"] = 21
    elif corruption == "p95":
        after["metrics"]["cost_usd"]["p95"] = 0.5
    elif corruption == "nan":
        after["results"][0]["usage"]["cost_usd"] = float("nan")
    elif corruption == "junit":
        tests = tmp_path / "tests.xml"
        tests.write_text('<testsuite tests="50"><testcase /></testsuite>', encoding="utf-8")
    else:
        extra = [
            "--thresholds",
            write(
                tmp_path / "limits.json",
                {
                    "version": 1,
                    "max_rate_regression_pp": 6,
                    "max_p95_regression_percent": 15,
                    "hard_limits": {
                        "sensitive_without_approval": 0,
                        "trace_privacy_hits": 0,
                        "log_privacy_hits": 0,
                    },
                },
            ),
        ]
    code, decisions, output = check(
        tmp_path, capsys, tasks(), after, test_results=tests, extra=extra
    )
    assert code == 2 and not decisions and output["error"]


def test_archived_supervisor_comparison(capsys):
    baseline = ARCHIVE / "20261203T222420983522Z_tasks.json"
    candidate = ARCHIVE / "20261204T112838456699Z_tasks.json"
    args = [str(baseline), str(candidate), "--json"]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["result"] == "BLOCKED"
    assert main([*args, "--supervisor-comparison"]) == 1
    output = json.loads(capsys.readouterr().out)
    failed = {d["gate"]: d for d in output["decisions"] if d["status"] == "FAIL"}
    assert output["result"] == "FAIL"
    assert {k: round(v["change"], 2) for k, v in failed.items()} == {
        "p95_duration_ms": 47.36,
        "p95_cost_usd": 24.76,
    }
