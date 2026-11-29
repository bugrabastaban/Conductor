"""Combine complete live dev and held-out task reports without running providers."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Any

from eval.common import dataset_digest, git, write_report
from eval.data import ROOT, load
from eval.run_tasks import metrics, task_dataset_paths


def aggregate(dev: Path, test: Path, directory: Path = ROOT / "reports") -> Path:
    splits, _ = load()
    digest = dataset_digest(task_dataset_paths())
    revision = git("rev-parse", "HEAD")
    sources = []
    rows: list[dict[str, Any]] = []
    common: dict[str, Any] | None = None
    for split, path in (("dev", dev), ("test", test)):
        contents = path.read_bytes()
        source = json.loads(contents)
        config = dict(source["configuration"])
        ids = [task.id for task in splits[split]]
        if config.pop("split") != split or config.pop("ids") != ids:
            raise ValueError(f"Expected the complete {split} split in dataset order")
        if (
            config["kind"] != "tasks"
            or config["synthetic"] is not False
            or config["eval_mode"] != "live"
            or config["tools_mode"] != "fixture"
            or config["dataset_sha256"] != digest
            or source["git"] != revision
            or source.get("evaluation_inputs_clean") is not True
        ):
            raise ValueError(
                "Expected live fixture reports from this dataset and committed revision"
            )
        if not all(
            config.get(k)
            for k in ("agent", "judge", "prompt_versions", "settings", "dataset_version")
        ):
            raise ValueError("Missing report configuration")
        if common is not None and common != config:
            raise ValueError("Incompatible split configurations")
        common = config
        repeat = config["repeat"]
        if type(repeat) is not int or repeat < 1:
            raise ValueError("Invalid repeat count")
        observations = source["results"]
        expected = {(task_id, index) for index in range(repeat) for task_id in ids}
        actual = {(r["id"], r["run_index"]) for r in observations}
        if (
            actual != expected
            or len(observations) != len(expected)
            or len(observations) != source["runs"]
            or any(type(r["run_index"]) is not int for r in observations)
        ):
            raise ValueError("Incomplete, duplicate or unexpected task observations")
        rows.extend(sorted(observations, key=lambda r: (r["run_index"], ids.index(r["id"]))))
        sources.append(
            {
                "file": path.name,
                "sha256": sha256(contents).hexdigest(),
                "utc": source["utc"],
                "dirty": source["dirty"],
            }
        )
    assert common is not None
    return write_report(
        {
            **common,
            "kind": "staged_tasks",
            "split": "all",
            "ids": [t.id for group in splits.values() for t in group],
        },
        rows,
        metrics(rows),
        {
            "git": revision,
            "dirty": any(s["dirty"] for s in sources),
            "sources": sources,
            "evaluation_inputs_clean": True,
        },
        directory,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path)
    parser.add_argument("test", type=Path)
    args = parser.parse_args()
    try:
        print(aggregate(args.dev, args.test))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, f"Invalid baseline input: {exc}\n")
