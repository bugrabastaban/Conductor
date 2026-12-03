"""Shared budget planning, indexed calls and comparable evaluation reports."""

import argparse
import json
import math
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from conductor.agents import (
    RESEARCHER_PROMPT_VERSION,
    REVIEWER_PROMPT_VERSION,
    WRITER_PROMPT_VERSION,
)
from conductor.agents.supervisor import supervisor_prompt
from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider, LLMRequest, LLMResponse, StructuredOutputError
from conductor.llm.live import LiveCalls, ReplayMiss, RetryExhausted
from conductor.memory.service import EXTRACT_VERSION
from conductor.runtime import RealClock
from conductor.schemas import Plan
from conductor.trace.cost import charge
from eval.data import ROOT


class IndexedCalls(LiveCalls):
    index: int = 0
    last_call: dict[str, Any] | None = None
    planning_messages: list[str] | None = None

    async def generate(
        self,
        provider: str,
        request: LLMRequest,
        factory: Callable[[], LLMProvider],
        *,
        protect: Callable[[LLMResponse], LLMResponse] | None = None,
        prompt_preview: str | None = None,
    ) -> LLMResponse:
        self.last_call = None
        if self.planning_messages is not None and request.response_schema is Plan:
            self.planning_messages.extend(m.content for m in request.messages if m.role == "user")
        try:
            response = await super().generate(
                provider,
                request.model_copy(update={"run_index": self.index}),
                factory,
                protect=protect,
                prompt_preview=prompt_preview,
            )
        except StructuredOutputError as exc:
            if exc.usage:
                usage = exc.usage
                self.last_call = {
                    "model": request.model,
                    "cached": usage.cached,
                    "billable": not usage.cached,
                    **asdict(
                        charge(
                            request.model,
                            usage.tokens_in,
                            usage.tokens_out,
                            cached=usage.cached,
                            response=exc.received,
                            prompt=request.model_dump_json(),
                        )
                    ),
                }
            raise
        self.last_call = {
            "model": request.model,
            "cached": response.cached,
            "billable": not response.cached,
            **asdict(
                charge(
                    request.model,
                    response.tokens_in,
                    response.tokens_out,
                    cached=response.cached,
                    prompt=request.model_dump_json(),
                    response=response.text,
                )
            ),
        }
        return response


def arguments(task: bool = False) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    if task:
        parser.add_argument("--split", choices=["dev", "test", "all"], default="all")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(
        [*sys.argv[1:], *shlex.split(os.environ.get("CONDUCTOR_EVAL_ARGS", ""))]
    )
    if args.repeat < 1 or (args.limit is not None and args.limit < 1):
        parser.error("limit and repeat must be positive")
    return args


def judge_config(cfg: Settings) -> Settings:
    judge = cfg.model_copy(
        update={"llm_provider": "groq" if cfg.llm_provider == "gemini" else "gemini"}
    )
    if judge.llm_model == cfg.llm_model:
        raise ValueError("Judge requires a different model")
    return judge


def preflight(cfg: Settings, estimates: dict[str, int], dry: bool, force: bool) -> bool:
    exceeded = []
    for provider, n in estimates.items():
        limit = getattr(cfg, provider + "_daily_call_budget")
        rpm = cfg.provider_rpm[provider]
        print(
            f"{provider}: {n} estimated cold-cache requests, {rpm} RPM, {limit} daily, {n / rpm:.1f} minutes at ceiling"
        )
        if n > limit:
            exceeded.append(provider)
    print(
        "Fixture search and local embeddings use zero external requests. Replay uses zero live requests. Cold-cache estimates allow retries; actual calls, token limits and external quota consumption vary."
    )
    if dry:
        return False
    if cfg.eval_mode == "live" and exceeded and not force:
        raise SystemExit(
            "Estimated daily budget exceeded: "
            + ", ".join(exceeded)
            + " (explicit --force required)"
        )
    return True


def rate(k: int, n: int) -> dict[str, Any]:
    if not 0 <= k <= n:
        raise ValueError("Invalid counts")
    point = k / n if n else None
    interval = None
    if point is not None:
        z = 1.959963984540054
        d = 1 + z * z / n
        center = (point + z * z / (2 * n)) / d
        half = z * math.sqrt(point * (1 - point) / n + z * z / (4 * n * n)) / d
        interval = [0 if k == 0 else center - half, 1 if k == n else center + half]
    return {"numerator": k, "denominator": n, "n": n, "estimate": point, "wilson95": interval}


def distribution(values: list[float]) -> dict[str, Any]:
    values = sorted(values)

    def percentile(p: float) -> float | None:
        if not values:
            return None
        index = (len(values) - 1) * p
        lo = math.floor(index)
        return values[lo] + (values[math.ceil(index)] - values[lo]) * (index - lo)

    return {
        "n": len(values),
        "mean": sum(values) / len(values) if values else None,
        "p50": percentile(0.5),
        "p95": percentile(0.95),
    }


def error_code(error: Exception) -> str:
    if isinstance(error, ReplayMiss):
        return "replay_cache_miss"
    if isinstance(error, StructuredOutputError):
        return "invalid_structured_response"
    if isinstance(error, RetryExhausted):
        return "provider_retry_exhausted"
    return "infrastructure_failure"


def dataset_digest(paths: Sequence[Path]) -> str:
    identity = sha256()
    for path in sorted(paths):
        identity.update(
            path.relative_to(ROOT).as_posix().encode()
            + b"\0"
            + path.read_bytes().replace(b"\r\n", b"\n")
            + b"\0"
        )
    return identity.hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], encoding="utf-8").strip()


def report_configuration(cfg: Settings, paths: Sequence[Path]) -> dict[str, Any]:
    judge = judge_config(cfg)
    return {
        "dataset_version": 1,
        "dataset_sha256": dataset_digest(paths),
        "agent": [cfg.llm_provider, cfg.llm_model],
        "judge": [judge.llm_provider, judge.llm_model],
        "supervisor_prompt_sha256": sha256(
            supervisor_prompt(cfg.supervisor_prompt_version).encode()
        ).hexdigest(),
        "prompt_versions": {
            "supervisor": cfg.supervisor_prompt_version,
            "reviewer": REVIEWER_PROMPT_VERSION,
            "writer": WRITER_PROMPT_VERSION,
            "researcher": RESEARCHER_PROMPT_VERSION,
            "analyst": "v1",
            "memory": EXTRACT_VERSION,
            "judge": "v1",
        },
        "tools_mode": "fixture",
        "eval_mode": cfg.eval_mode,
        "settings": cfg.model_dump(
            include={
                "plan_confidence_min",
                "reviewer_pass_score",
                "max_review_cycles",
                "max_subtask_retries",
                "max_parallel",
                "max_tool_calls_per_subtask",
                "task_timeout_s",
                "memory_top_k",
                "memory_min_relevance",
                "embedding_model",
                "max_subtasks",
                "soft_budget_usd",
            }
        ),
    }


def report(
    kind: str,
    cfg: Settings,
    paths: Sequence[Path],
    selection: dict[str, Any],
    rows: list[dict[str, Any]],
    metrics: dict[str, Any],
    *,
    synthetic: bool = False,
    directory: Path = ROOT / "reports",
    instant: datetime | None = None,
) -> Path:
    metadata = {
        "kind": kind,
        **report_configuration(cfg, paths),
        "synthetic": synthetic,
        **selection,
    }
    provenance = {
        "git": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain")),
        "evaluation_inputs_clean": not git(
            "status",
            "--porcelain",
            "--",
            "conductor",
            "eval",
            "datasets",
            "Makefile",
            "uv.lock",
            "pyproject.toml",
        ),
    }
    return write_report(metadata, rows, metrics, provenance, directory, instant)


def write_report(
    metadata: dict[str, Any],
    rows: list[dict[str, Any]],
    metrics: dict[str, Any],
    provenance: dict[str, Any],
    directory: Path,
    instant: datetime | None = None,
) -> Path:
    now = instant or RealClock().now()
    kind: str = metadata["kind"]
    synthetic: bool = metadata["synthetic"]
    directory.mkdir(exist_ok=True, parents=True)
    previous = None
    incomparable = []
    suffix = ("synthetic_" if synthetic else "") + kind
    for old in sorted(directory.glob("*_" + suffix + ".json"), reverse=True):
        other = json.loads(old.read_text("utf-8"))
        if other.get("configuration") == metadata:
            previous = other
            break
        incomparable.append(old.name)
    delta = {}
    measured_delta = {}
    if previous:
        for name, value in metrics.items():
            prior = previous["metrics"].get(name)
            if (
                isinstance(value, dict)
                and isinstance(prior, dict)
                and isinstance(value.get("estimate"), (float, int))
                and prior.get("estimate") is not None
            ):
                delta[name] = 100 * (value["estimate"] - prior["estimate"])
            elif isinstance(value, dict) and isinstance(prior, dict):
                for field, current in value.items():
                    if isinstance(current, (int, float)) and isinstance(
                        prior.get(field), (int, float)
                    ):
                        measured_delta[f"{name}.{field}"] = current - prior[field]
            elif isinstance(value, (int, float)) and isinstance(prior, (int, float)):
                measured_delta[name] = value - prior

    record = {
        "configuration": metadata,
        **provenance,
        "utc": now.isoformat(),
        "runs": len(rows),
        "metrics": metrics,
        "results": rows,
        "previous_comparable": previous["utc"] if previous else None,
        "incomparable": incomparable,
        "percentage_point_diff": delta,
        "measurement_diff_native_units": measured_delta,
    }
    base = directory / (now.strftime("%Y%m%dT%H%M%S%fZ") + "_" + suffix)
    base.with_suffix(".json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False), "utf-8"
    )
    sections = [
        f"# {'Synthetic FakeLLM ' if synthetic else ''}{kind} evaluation",
        "Small samples have wide intervals. Repeats share goals and are dependent. Memory pairs are indicative only.",
        "## Metadata",
        json.dumps({k: v for k, v in record.items() if k not in ("results", "metrics")}, indent=2),
        "## Metrics",
        "```json\n" + json.dumps(metrics, indent=2) + "\n```",
        "## Runs",
        *(json.dumps(row, ensure_ascii=False) for row in rows),
        "## Comparable rate differences",
        "\n".join(
            [
                "| Metric | Percentage points |",
                "|---|---:|",
                *(f"| {name} | {change:+.3f} |" for name, change in delta.items()),
            ]
        )
        if delta
        else "No comparable measured rates.",
    ]
    base.with_suffix(".md").write_text("\n\n".join(sections) + "\n", "utf-8")
    return base.with_suffix(".json")
