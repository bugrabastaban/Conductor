"""Run one separately labeled comparison on the original masked dev plans."""

import argparse
import asyncio
import json
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider
from conductor.llm.live import cache_key
from eval.common import IndexedCalls, dataset_digest, git, preflight, report
from eval.data import ROOT, load
from eval.run_memory import campaign_cache, compare, comparison_request, format_identity
from eval.run_tasks import task_dataset_paths

SOURCE = "20261202T123050420459Z_memory"
HASHES = {
    "json": "6704f3c260d43cf548d349e2520955eef1e80a7c0b330ba8bc2b4c905efd02e6",
    "md": "7fa587467f199176d29f9e37573bf10f2eab65ab2391b3d424689ff20a53e896",
}


async def sensitivity(
    cfg: Settings,
    *,
    live: bool,
    factory: Callable[[], LLMProvider] | None = None,
    root: Path = ROOT,
) -> Path | None:
    for suffix, expected in HASHES.items():
        raw = (root / "reports" / f"{SOURCE}.{suffix}").read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("Original report hash mismatch")
        if suffix == "json":
            source = json.loads(raw)
    config = source["configuration"]
    if (
        dataset_digest(task_dataset_paths()) != config["dataset_sha256"]
        or [cfg.llm_provider, cfg.llm_model] != config["agent"]
        or ["groq", cfg.groq_model] != config["judge"]
        or cfg.memory_min_relevance != config["settings"]["memory_min_relevance"]
    ):
        raise ValueError("Incompatible source dataset or configuration")
    (pair,) = source["results"]
    task = next(t for t in load()[0]["dev"] if t.id == pair["on"]["id"])
    lessons = [s.text for s in task.memory_seed]
    key = cache_key("groq", comparison_request(cfg, pair["off"], pair["on"], lessons))
    metadata = {
        **format_identity(),
        "request_key": key,
        "temperature": 0,
        "run_index": 0,
        "source": SOURCE,
        "source_sha256": HASHES,
        "source_revision": source["git"],
    }
    print(json.dumps(metadata, sort_keys=True))
    if not preflight(cfg, {"gemini": 0, "groq": 4}, not live, False):
        return None
    if cfg.eval_mode != "live" or (factory is None and not cfg.groq_api_key):
        raise ValueError("Live sensitivity requires live mode and the Groq credential")
    if factory is None and git(
        "status",
        "--porcelain",
        "--",
        "conductor",
        "eval",
        "datasets",
        "uv.lock",
        "pyproject.toml",
        "Makefile",
    ):
        raise ValueError("Commit evaluation inputs before the live check")
    cache = campaign_cache(root / ".cache/memory-sensitivity" / key, "live")
    calls = IndexedCalls(cache, cfg.provider_rpm, mode="live", max_attempts=4)
    assessment = (await compare(cfg, calls, pair["off"], pair["on"], lessons, factory))[
        "comparison"
    ]
    path = report(
        "memory_sensitivity",
        cfg,
        task_dataset_paths(),
        metadata,
        [assessment],
        {
            "interpretation": "comparison-only sensitivity check, outside the original uplift denominator"
        },
        directory=root / "reports/sensitivity",
        synthetic=factory is not None,
    )
    print(path)
    if "error" in assessment:
        raise SystemExit(2)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    asyncio.run(sensitivity(Settings(), live=parser.parse_args().live))
