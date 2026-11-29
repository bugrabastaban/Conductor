import json
from collections import Counter

import pytest

from eval.aggregate import aggregate
from eval.common import dataset_digest, distribution, git, rate
from eval.data import ROOT, Calibration, ReviewerCase, load, records
from eval.run_tasks import task_dataset_paths


def test_review_corpus_balance():
    reviewer = records(ROOT / "datasets/reviewer/cases.jsonl", ReviewerCase)
    defective = [r for r in reviewer if r.label == "reject"]
    assert len(reviewer) == 20 and len(defective) == 10
    assert sorted(Counter(r.defect for r in defective).values()) == [2] * 5
    cases = records(ROOT / "eval/judge_calibration.jsonl", Calibration)
    assert [r.id for r in cases] == [f"cal-{i:02}" for i in range(1, 21)]
    for i in range(0, 20, 4):
        assert Counter(r.label for r in cases[i : i + 4]) == {"pass": 2, "fail": 2}


@pytest.fixture
def split_reports(tmp_path):
    reports = []
    for split, tasks in load()[0].items():
        rows = [
            {
                "id": task.id,
                "run_index": 0,
                "category": task.category,
                "expected_trigger": task.expect.escalation.trigger,
                "success": i != 0,
                "failures": [] if i else ["infrastructure_failure"],
            }
            for i, task in enumerate(tasks)
        ]
        samples = [1, 2, 3] if split == "dev" else [100]
        for row, sample in zip(rows[1:], samples, strict=False):
            row.update(
                measured_live=True,
                live_billing=True,
                cost_by_agent={"writer": sample},
                usage={"duration_ms": sample, "cost_usd": sample},
            )
        report = {
            "configuration": {
                "kind": "tasks",
                "dataset_version": 1,
                "dataset_sha256": dataset_digest(task_dataset_paths()),
                "agent": ["gemini", "agent"],
                "judge": ["groq", "judge"],
                "prompt_versions": {"judge": "v1"},
                "settings": {"max_subtasks": 8},
                "eval_mode": "live",
                "tools_mode": "fixture",
                "synthetic": False,
                "repeat": 1,
                "split": split,
                "ids": [t.id for t in tasks],
            },
            "git": git("rev-parse", "HEAD"),
            "dirty": True,
            "evaluation_inputs_clean": True,
            "utc": "2026-11-29T00:00:00Z",
            "results": rows,
            "runs": len(rows),
            "metrics": {"task_success": "unused"},
        }
        path = tmp_path / (split + ".json")
        path.write_text(json.dumps(report), "utf-8")
        reports.append(path)
    return reports


def test_staged_observations(split_reports, tmp_path):
    out = aggregate(*split_reports, directory=tmp_path / "output")
    result = json.loads(out.read_text("utf-8"))
    assert out.with_suffix(".md").is_file()
    assert result["results"] == sum(
        (json.loads(p.read_text())["results"] for p in split_reports), []
    )
    assert result["metrics"]["task_success"] == rate(22, 24)
    assert (
        result["metrics"]["duration_ms"]
        == result["metrics"]["cost_usd"]
        == distribution([1, 2, 3, 100])
    )
    assert result["metrics"]["cost_by_agent"] == {"writer": 106}
    assert len(result["sources"]) == 2


@pytest.mark.parametrize(
    "damage",
    [
        "smoke",
        "revision",
        "digest",
        "judge",
        "prompt",
        "duplicate",
        "index",
        "synthetic",
        "dirty_inputs",
        "overlap",
    ],
)
def test_incompatible_split_rejected(split_reports, tmp_path, damage):
    path = split_reports[1]
    doc = json.loads(path.read_text())
    config = doc["configuration"]
    if damage == "smoke":
        config["ids"] = config["ids"][:8]
    elif damage == "revision":
        doc["git"] = "old"
    elif damage == "digest":
        config["dataset_sha256"] = "different"
    elif damage == "judge":
        config["judge"][1] = "another"
    elif damage == "prompt":
        config["prompt_versions"]["judge"] = "v2"
    elif damage == "dirty_inputs":
        doc["evaluation_inputs_clean"] = False
    elif damage == "duplicate":
        doc["results"].append(doc["results"][0])
    elif damage == "index":
        doc["results"][0]["run_index"] = 1
    elif damage == "overlap":
        doc["results"][0]["id"] = json.loads(split_reports[0].read_text())["results"][0]["id"]
    else:
        config["synthetic"] = True
    path.write_text(json.dumps(doc), "utf-8")
    with pytest.raises(ValueError):
        aggregate(*split_reports, directory=tmp_path / "output")
