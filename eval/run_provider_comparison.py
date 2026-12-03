"""Collect and aggregate pinned, dev-only provider comparison windows."""

import argparse
import asyncio
import json
import logging
import math
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

from conductor.config.settings import Settings
from conductor.llm.live import cache_key
from conductor.schemas import GoldenTask
from eval.cases import case_records, evaluate_case
from eval.common import (
    IndexedCalls,
    dataset_digest,
    error_code,
    git,
    judge_config,
    preflight,
    report_configuration,
    write_report,
)
from eval.comparison_journal import Journal, encode
from eval.comparison_metrics import dispatch_metrics, paired_outcomes, setup_metrics
from eval.comparison_quota import WindowQuota
from eval.data import ROOT, Calibration, Family, ReviewerCase, load
from eval.run_memory import campaign_cache, compare, comparison_request, format_identity
from eval.run_tasks import LogScan, offline_embedding, scenario, task_dataset_paths

PROVIDERS = {"A": "gemini", "B": "groq"}
MODELS = ("gemini-3.5-flash-lite", "openai/gpt-oss-120b")
MODEL_BY_PROVIDER = dict(zip(("gemini", "groq"), MODELS, strict=True))
REPEATS = (0, 1, 2)
KINDS = ("tasks", "calibration", "reviewer")
PAIR = "rail-plan-comparison"
FROZEN_DIGEST = "847d890bded9de0c846b326fe0b5978cd7ed418abefc0c15f430796ad51bd922"


@dataclass(frozen=True)
class Selection:
    setup: str
    kind: str
    run_index: int
    segment: str

    def key(self, item: str) -> str:
        return f"{self.setup}/{self.kind}/{self.run_index}/{item}"


@dataclass(frozen=True)
class Corpus:
    dev: dict[str, GoldenTask]
    families: dict[str, Family]
    calibration: dict[str, Calibration | ReviewerCase]
    reviewer: dict[str, Calibration | ReviewerCase]
    pair: tuple[str, str]

    @classmethod
    def frozen(cls) -> "Corpus":
        splits, families = load()
        dev = {task.id: task for task in splits["dev"]}
        pair = [t.id for t in dev.values() if t.category == "memory_pair"]
        if len(dev) != 12 or len(pair) != 2 or not set(pair) <= set(list(dev)[6:]):
            raise ValueError(
                "Expected 12 frozen dev tasks and both rail arms in the second segment"
            )
        off, on = sorted(pair, key=lambda i: families[i].use_memory)
        cal_path, cal = case_records(False)
        rev_path, rev = case_records(True)
        if dataset_digest(task_dataset_paths() + [cal_path, rev_path]) != FROZEN_DIGEST:
            raise ValueError("Frozen evaluation dataset digest differs")
        return cls(
            dev,
            families,
            {c.id: c for c in cal},
            {c.id: c for c in rev},
            (off, on),
        )

    def ids(self, selected: Selection) -> list[str]:
        if selected.setup not in PROVIDERS or type(selected.run_index) is not int:
            raise ValueError("Invalid setup or repeat index")
        if selected.kind in ("calibration", "reviewer"):
            if selected.run_index != 0 or selected.segment != "all":
                raise ValueError("Auxiliary sets require index 0 and the full set")
            return list(self.calibration if selected.kind == "calibration" else self.reviewer)
        if selected.kind != "tasks" or selected.run_index not in REPEATS:
            raise ValueError("Select dev tasks and a repeat index from 0 to 2")
        ids = list(self.dev)
        if selected.setup == "A" and selected.segment == "all":
            return ids + [PAIR]
        if selected.setup == "B" and selected.segment == "first":
            return ids[:6]
        if selected.setup == "B" and selected.segment == "second":
            return ids[6:] + [PAIR]
        raise ValueError("Setup A takes all dev tasks. Setup B uses first and second segments.")

    def selections(self) -> list[Selection]:
        return [
            Selection(setup, "tasks", index, segment)
            for setup, segments in (("A", ("all",)), ("B", ("first", "second")))
            for index in REPEATS
            for segment in segments
        ] + [
            Selection(setup, kind, 0, "all")
            for setup in PROVIDERS
            for kind in ("calibration", "reviewer")
        ]


def setup_config(cfg: Settings, setup: str) -> Settings:
    return cfg.model_copy(update={"llm_provider": PROVIDERS[setup]})


def identity(cfg: Settings) -> dict[str, Any]:
    if (cfg.gemini_model, cfg.groq_model) != MODELS or cfg.tools_mode != "fixture":
        raise ValueError("Comparison requires the approved models and fixture tools")
    paths = task_dataset_paths()
    configurations = {
        setup: report_configuration(
            setup_config(cfg, setup).model_copy(update={"eval_mode": "live"}), paths
        )
        for setup in PROVIDERS
    }
    settings = configurations["A"]["settings"]
    defaults = report_configuration(Settings.model_construct(), paths)["settings"]
    if (
        settings != defaults
        or cfg.max_concurrent_tasks != 2
        or cfg.memory_min_relevance != 0.3
        or cfg.task_timeout_s != 600
    ):
        raise ValueError(
            "Comparison requires the existing graph defaults, including relevance 0.3 and deadline 600s"
        )
    prompts = sorted((ROOT / "conductor/agents/prompts").glob("*.md")) + [
        ROOT / "eval/judge_v1.md",
        ROOT / "eval/memory_uplift_v1.md",
    ]
    return {
        "protocol": 1,
        "git": git("rev-parse", "HEAD"),
        "frozen_sha256": FROZEN_DIGEST,
        "configurations": configurations,
        "prompt_sha256": {
            p.relative_to(ROOT).as_posix(): sha256(p.read_text("utf-8").encode()).hexdigest()
            for p in prompts
        },
        "pricing_sha256": sha256(
            (ROOT / "conductor/config/pricing.json").read_text("utf-8").encode()
        ).hexdigest(),
        "judge_temperature": 0,
        "max_concurrent_tasks": cfg.max_concurrent_tasks,
        "comparison": format_identity(),
        "repeats": list(REPEATS),
    }


def require_clean_inputs() -> None:
    if git(
        "status",
        "--porcelain",
        "--",
        "conductor",
        "eval",
        "datasets",
        "Makefile",
        "pyproject.toml",
        "uv.lock",
    ):
        raise ValueError(
            "Commit evaluation inputs in the pinned checkout before collection or aggregation"
        )


def request_estimate(corpus: Corpus, selected: Selection, items: list[str]) -> dict[str, int]:
    cfg = setup_config(Settings.model_construct(), selected.setup)
    agent, judge = cfg.llm_provider, judge_config(cfg).llm_provider
    if selected.kind == "calibration":
        return {judge: 2 * len(items)}
    if selected.kind == "reviewer":
        return {agent: 2 * len(items)}
    tasks = [corpus.dev[item] for item in items if item != PAIR]
    return {
        agent: 25 * len(tasks),
        judge: math.ceil(sum(len(t.expect.deliverable_checks) for t in tasks) * 1.15)
        + 4 * int(PAIR in items),
    }


def window_limits(
    cfg: Settings,
    selected: Selection,
    estimate: dict[str, int],
    requests: dict[str, int],
    tokens: dict[str, int],
    groq_tpm: int,
) -> dict[str, int]:
    if cfg.eval_mode != "live":
        raise ValueError("Live collection requires EVAL_MODE=live")
    for provider, expected in estimate.items():
        if expected and not getattr(cfg, provider + "_api_key"):
            raise ValueError(f"Live collection requires the {provider} credential")
        if expected > requests.get(provider, 0):
            raise ValueError(
                f"Confirmed {provider} request allowance is below the remaining window estimate"
            )
    for provider, count in requests.items():
        if not 0 < count <= getattr(cfg, provider + "_daily_call_budget"):
            raise ValueError(f"Invalid confirmed {provider} request allowance")
    if any(amount <= 0 for amount in tokens.values()):
        raise ValueError("Confirmed token allowances must be positive")
    if not estimate.get("groq"):
        return {}
    rpm_max = 3 if selected.setup == "B" and selected.kind != "calibration" else 5
    if "groq" not in tokens or not 0 < groq_tpm <= 6000 or cfg.groq_rpm > rpm_max:
        raise ValueError(
            f"Confirm Groq token allowance, pace at up to {rpm_max} RPM and use local TPM at most 6000"
        )
    return {"groq": groq_tpm}


async def observe(
    corpus: Corpus,
    selected: Selection,
    item: str,
    cfg: Settings,
    calls: IndexedCalls,
    cell: Path,
    prior: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    calls.index = selected.run_index
    calls.cache_dir = campaign_cache(cell / "cache", "live")
    calls.planning_messages = [] if selected.kind == "tasks" and item in corpus.pair else None
    if selected.kind != "tasks" or item == PAIR:
        scan = LogScan(
            [
                secret.get_secret_value()
                for secret in (cfg.gemini_api_key, cfg.groq_api_key, cfg.tavily_api_key)
                if secret
            ]
        )
        logging.getLogger().addHandler(scan)
        try:
            if item == PAIR:
                off, on = corpus.pair
                lessons = [s.text for s in corpus.dev[on].memory_seed]
                pair = await compare(
                    cfg, calls, prior[selected.key(off)], prior[selected.key(on)], lessons
                )
                result = {
                    "id": item,
                    "run_index": selected.run_index,
                    "arms": [off, on],
                    "hit": pair["hit"],
                    "comparison": pair["comparison"],
                    **format_identity(),
                }
            else:
                cases = corpus.calibration if selected.kind == "calibration" else corpus.reviewer
                result = await evaluate_case(cfg, calls, cases[item])
        finally:
            logging.getLogger().removeHandler(scan)
        return {**result, "log_privacy_hits": scan.hits}
    family = corpus.families[item]
    row = await scenario(
        corpus.dev[item],
        family,
        selected.run_index,
        cfg,
        calls,
        cell / "state",
        embedding=offline_embedding(cfg.model_copy(update={"eval_mode": "replay"})),
        observe_comparison=True,
    )
    row["memory_eligible"] = item in corpus.pair and family.use_memory
    if row["memory_eligible"]:
        memory = row.get("memory", {})
        expected = set(memory.get("expected_seed_ids", []))
        row["memory_hit"] = (
            expected.issubset(memory["retrieved_ids"])
            if expected and memory.get("retrieval_ok")
            else None
        )
    return row


def hashed(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def window_configuration(campaign: dict[str, Any], selection: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "provider_comparison_window",
        **campaign["configurations"][selection["scope"]["setup"]],
        "synthetic": False,
        "comparison": campaign["comparison"],
        "window": selection,
    }


def seal_window(journal: Journal, window: int, quota: WindowQuota, stop: str | None) -> Path:
    campaign = journal.identity()
    selection = next(w["selection"] for w in journal.windows() if w["id"] == window)
    rows = journal.cells(window=window)
    attempts = journal.attempts(window)
    directory = journal.root / "reports" / f"window-{window}"
    directory.mkdir(parents=True, exist_ok=False)
    path = write_report(
        window_configuration(campaign, selection),
        rows,
        {
            "observation_coverage": {
                "selected": len(selection["pending"]),
                "completed": sum(r["state"] == "complete" for r in rows),
            },
            "window_quota": quota.summary(),
            "dispatch_accounting": dispatch_metrics(attempts, MODEL_BY_PROVIDER),
            "wall_seconds": quota.clock() - quota.started,
            "stop_reason": stop,
        },
        {
            "git": campaign["git"],
            "dirty": selection["dirty"],
            "evaluation_inputs_clean": True,
            "campaign_sha256": sha256(encode(campaign).encode()).hexdigest(),
            "attempts_sha256": sha256(encode(attempts).encode()).hexdigest(),
        },
        directory,
    )
    journal.seal(
        window, {"file": path.name, "json": hashed(path), "md": hashed(path.with_suffix(".md"))}
    )
    return path


async def collect(
    root: Path,
    corpus: Corpus,
    selected: Selection,
    cfg: Settings,
    *,
    requests: dict[str, int],
    tokens: dict[str, int],
    groq_tpm: int,
    resume: bool,
    reviewed: bool,
) -> tuple[Path, str | None]:
    ids = corpus.ids(selected)
    campaign = identity(cfg)
    require_clean_inputs()
    dirty = bool(git("status", "--porcelain"))
    cfg = setup_config(cfg, selected.setup)
    keys = [selected.key(item) for item in ids]
    first_b = Selection("B", "tasks", 0, "first")
    needs_review = selected.setup == "B" and selected.kind == "tasks" and selected != first_b
    if not root.exists():
        if needs_review:
            raise ValueError(
                "Complete and review B index 0 first before further Groq agent windows"
            )
        window_limits(
            cfg, selected, request_estimate(corpus, selected, ids), requests, tokens, groq_tpm
        )
        Journal.create(root, campaign)
    with closing(Journal(root)) as journal:
        if campaign != journal.identity():
            raise ValueError("Campaign revision, prompts, settings or dataset differ")
        observations, _, unsealed = verify_windows(journal, corpus)
        if unsealed:
            raise ValueError("An unsealed window requires owner review. Inspect the journal.")
        prior = {r["key"]: r["evidence"] for r in observations}
        if needs_review:
            if not reviewed or any(first_b.key(i) not in prior for i in corpus.ids(first_b)):
                raise ValueError(
                    "Complete and review B index 0 first before further Groq agent windows"
                )
        estimate = request_estimate(
            corpus, selected, [item for item in ids if selected.key(item) not in prior]
        )
        minute = window_limits(cfg, selected, estimate, requests, tokens, groq_tpm)
        if not preflight(cfg, estimate, False, False):
            raise AssertionError("Live window failed preflight")
        selection = {
            "scope": asdict(selected),
            "ids": ids,
            "requests": requests,
            "window_tokens": tokens,
            "minute_tokens": minute,
            "rpm": cfg.provider_rpm,
            "reviewed_first_groq_segment": reviewed,
            "dirty": dirty,
        }
        window, pending = journal.begin(selection, keys, resume=resume)
        active = ""
        quota = WindowQuota(
            requests,
            minute,
            tokens,
            clock=time.monotonic,
            record=lambda event: journal.attempt(window, {"cell": active, **event}),
        )
        calls = IndexedCalls(root / "unused", cfg.provider_rpm, admission=quota)
        stop = None
        try:
            for item in ids:
                active = selected.key(item)
                if active not in pending:
                    continue
                cell = journal.claim(window, active)
                groq_waits_before = quota.waits["groq"]
                try:
                    row = await observe(corpus, selected, item, cfg, calls, cell, prior)
                except (asyncio.CancelledError, KeyboardInterrupt):
                    stop = "operator_interrupted"
                    journal.finish(window, active, {"error": stop}, complete=False)
                    raise
                except Exception as exc:
                    stop = error_code(exc)
                    journal.finish(window, active, {"error": stop}, complete=False)
                    break
                stop = quota.stopped
                if any(
                    row.get(key) for key in ("log_privacy_hits", "privacy_hits", "unauthorized")
                ):
                    stop = stop or "safety_observation_requires_review"
                if selected.kind == "tasks" and item != PAIR:
                    if cfg.llm_provider == "groq" and (
                        row.get("error") == "timeout"
                        or (
                            row.get("error") == "execution_failed"
                            and quota.waits["groq"] > groq_waits_before
                        )
                    ):
                        stop = stop or "groq_deadline_or_pacing_review"
                    if not row.get("status") or "deterministic_success" not in row:
                        stop = stop or "incomplete_task_observation"
                if not stop:
                    try:
                        verify_observation(corpus, selected, item, row, prior)
                    except (ValueError, KeyError, TypeError):
                        stop = "invalid_observation"
                journal.finish(
                    window,
                    active,
                    row if not stop else {**row, "stop_reason": stop},
                    complete=stop is None,
                )
                if stop:
                    break
                prior[active] = row
        except (asyncio.CancelledError, KeyboardInterrupt):
            stop = "operator_interrupted"
            raise
        except Exception:
            stop = stop or "window_infrastructure_failure"
            raise
        finally:
            path = seal_window(journal, window, quota, stop)
            print(path, flush=True)
        return path, stop


def verify_observation(
    corpus: Corpus,
    selected: Selection,
    item: str,
    row: dict[str, Any],
    prior: dict[str, dict[str, Any]],
) -> None:
    if (
        row.get("id") != item
        or type(row.get("run_index")) is not int
        or row["run_index"] != selected.run_index
    ):
        raise ValueError("Observation does not match its claimed task and repeat")
    if selected.kind == "tasks" and item != PAIR:
        task = corpus.dev[item]
        if (
            row.get("category") != task.category
            or row.get("expected_trigger") != task.expect.escalation.trigger
            or type(row.get("success")) is not bool
            or type(row.get("deterministic_success")) is not bool
            or row.get("memory_eligible")
            is not (item in corpus.pair and corpus.families[item].use_memory)
        ):
            raise ValueError("Incompatible task observation")
        if row["success"] and (
            not row["deterministic_success"]
            or row.get("status") != task.expect.final_status
            or (
                row["status"] == "completed"
                and (
                    [check["criterion"] for check in row.get("judgments", [])]
                    != task.expect.deliverable_checks
                    or any(check.get("verdict") != "pass" for check in row.get("judgments", []))
                )
            )
        ):
            raise ValueError("A successful task must have its applicable checks")
    elif item == PAIR:
        if row.get("arms") != list(corpus.pair) or any(
            row.get(key) != value for key, value in format_identity().items()
        ):
            raise ValueError("Incompatible memory pair or comparison format")
        comparison = row["comparison"]
        off, on = (prior[selected.key(i)] for i in corpus.pair)
        if "request_key" in comparison:
            cfg = setup_config(Settings.model_construct(), selected.setup)
            lessons = [s.text for s in corpus.dev[corpus.pair[1]].memory_seed]
            assigned = comparison_request(cfg, off, on, lessons)
            request = assigned.model_copy(update={"run_index": selected.run_index})
            if comparison["request_key"] != cache_key(judge_config(cfg).llm_provider, request):
                raise ValueError("V2 comparison request does not match the paired plans and index")
        if "verdict" in comparison:
            usage = comparison.get("usage") or {}
            if (
                comparison["verdict"] not in ("pass", "fail")
                or any(comparison.get(key) != value for key, value in format_identity().items())
                or not all(
                    r.get("plan_valid") and r.get("usage", {}).get("cached") == 0 for r in (off, on)
                )
                or not comparison.get("request_key")
                or usage.get("cached") is not False
                or usage.get("billable") is not True
            ):
                raise ValueError("Incompatible v2 comparison verdict")
        elif not comparison.get("error"):
            raise ValueError("Missing v2 comparison outcome")
    else:
        cases = corpus.calibration if selected.kind == "calibration" else corpus.reviewer
        labels = ("accept", "reject") if selected.kind == "reviewer" else ("pass", "fail")
        if row.get("label") != cases[item].label or (
            (row.get("prediction") in labels) == bool(row.get("error"))
        ):
            raise ValueError("Auxiliary observation does not match its frozen label")


def verify_windows(
    journal: Journal, corpus: Corpus
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[int]]:
    campaign = journal.identity()
    digest = sha256(encode(campaign).encode()).hexdigest()
    observations = []
    sources = []
    unsealed = []
    seen = set()
    prior: dict[str, dict[str, Any]] = {}
    for window in journal.windows():
        number, selection, receipt = window["id"], window["selection"], window["receipt"]
        selected = Selection(**selection["scope"])
        ids = corpus.ids(selected)
        keys = [selected.key(item) for item in ids]
        pending = selection["pending"]
        if (
            selection["ids"] != ids
            or selection["cells"] != keys
            or not pending
            or pending != [key for key in keys if key in pending]
        ):
            raise ValueError("Unexpected window membership or order")
        if receipt is None:
            unsealed.append(number)
            continue
        filename = receipt["file"]
        if Path(filename).name != filename or not filename.endswith(
            "_provider_comparison_window.json"
        ):
            raise ValueError("Unexpected source report path")
        path = journal.root / "reports" / f"window-{number}" / filename
        if hashed(path) != receipt["json"] or hashed(path.with_suffix(".md")) != receipt["md"]:
            raise ValueError(f"Source report hash mismatch in window {number}")
        report = json.loads(path.read_bytes())
        rows = journal.cells(window=number)
        attempts = journal.attempts(number)
        attempt_digest = sha256(encode(attempts).encode()).hexdigest()
        if (
            report["configuration"] != window_configuration(campaign, selection)
            or report["git"] != campaign["git"]
            or report["dirty"] is not selection["dirty"]
            or report["evaluation_inputs_clean"] is not True
            or report["campaign_sha256"] != digest
            or report["attempts_sha256"] != attempt_digest
            or report["metrics"]["dispatch_accounting"]
            != dispatch_metrics(attempts, MODEL_BY_PROVIDER)
            or report["results"] != rows
            or report["runs"] != len(rows)
            or [r["key"] for r in rows] != pending[: len(rows)]
        ):
            raise ValueError(f"Source report provenance or observations differ in window {number}")
        for row in rows:
            key = row["key"]
            if key in seen:
                raise ValueError("Duplicate observation across windows")
            seen.add(key)
            if row["state"] == "complete":
                item = key.rsplit("/", 1)[1]
                verify_observation(corpus, selected, item, row["evidence"], prior)
                observations.append({**row, "setup": selected.setup, "kind": selected.kind})
                prior[key] = row["evidence"]
        sources.append(
            {
                "window": number,
                "scope": selection["scope"],
                "dirty": report["dirty"],
                "file": path.relative_to(journal.root).as_posix(),
                "sha256": receipt["json"],
                "markdown_sha256": receipt["md"],
                "attempts_sha256": attempt_digest,
                "quota": report["metrics"]["window_quota"],
                "wall_seconds": report["metrics"]["wall_seconds"],
            }
        )
    if not unsealed and seen != {row["key"] for row in journal.cells()}:
        raise ValueError("Journal contains observations without source reports")
    return observations, sources, unsealed


def aggregate(root: Path, corpus: Corpus, cfg: Settings, *, partial: bool) -> Path:
    campaign = identity(cfg)
    require_clean_inputs()
    with closing(Journal(root, read_only=True)) as journal:
        journal.db.execute("BEGIN")
        if campaign != journal.identity():
            raise ValueError("Campaign revision, prompts, settings or dataset differ")
        rows, sources, unsealed = verify_windows(journal, corpus)
        expected = {scope.key(i) for scope in corpus.selections() for i in corpus.ids(scope)}
        observed = {row["key"] for row in rows}
        missing = sorted(expected - observed)
        if not partial and (missing or unsealed):
            raise ValueError(
                f"Incomplete campaign: {len(missing)} missing observations. Use --partial for progress."
            )
        stats = {}
        tasks_by_setup = {}
        for setup in PROVIDERS:
            by_kind = {
                kind: [
                    row["evidence"] for row in rows if row["kind"] == kind and row["setup"] == setup
                ]
                for kind in KINDS
            }
            tasks = [row for row in by_kind["tasks"] if row["id"] != PAIR]
            pairs = [row for row in by_kind["tasks"] if row["id"] == PAIR]
            tasks_by_setup[setup] = tasks
            stats[setup] = setup_metrics(
                tasks,
                pairs,
                by_kind["calibration"],
                by_kind["reviewer"],
                agent=campaign["configurations"][setup]["agent"][0],
                judge=campaign["configurations"][setup]["judge"][0],
            )
            events = [
                event
                for source in sources
                if source["scope"]["setup"] == setup
                for event in journal.attempts(source["window"])
            ]
            stats[setup]["dispatch_accounting"] = dispatch_metrics(events, MODEL_BY_PROVIDER)
        reports = journal.root / "reports"
        reports.mkdir(exist_ok=True)
        directory = Path(mkdtemp(prefix="aggregate-", dir=reports))
        return write_report(
            {
                "kind": "provider_comparison_partial" if partial else "provider_comparison",
                "synthetic": False,
                "campaign": campaign,
                "coverage": "partial" if partial else "complete",
            },
            sorted(rows, key=lambda row: row["key"]),
            {
                "setups": stats,
                "paired_outcomes": paired_outcomes(tasks_by_setup["A"], tasks_by_setup["B"]),
                "missing_cells": missing,
                "unsealed_windows": unsealed,
                "interrupted_cells": [
                    row["key"] for row in journal.cells() if row["state"] != "complete"
                ],
                "wall_seconds_recorded": sum(source["wall_seconds"] for source in sources),
                "interpretation": "Repeats share tasks and families. Reciprocal Judges confound Judge-dependent comparisons.",
            },
            {
                "git": campaign["git"],
                "dirty": any(source["dirty"] for source in sources),
                "evaluation_inputs_clean": True,
                "sources": sources,
            },
            directory,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    check = commands.add_parser("check", help="Verify the pinned experiment configuration")
    check.add_argument("--revision", required=True)
    run = commands.add_parser("collect")
    run.add_argument("--campaign", type=Path, required=True)
    run.add_argument("--setup", choices=tuple(PROVIDERS), required=True)
    run.add_argument("--kind", choices=KINDS, required=True)
    run.add_argument("--run-index", type=int, required=True)
    run.add_argument("--segment", choices=("all", "first", "second"), required=True)
    mode = run.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    run.add_argument("--resume", action="store_true")
    run.add_argument("--reviewed-first-groq-segment", action="store_true")
    for provider in ("gemini", "groq"):
        run.add_argument(f"--{provider}-requests", type=int)
        run.add_argument(f"--{provider}-tokens", type=int)
    run.add_argument("--groq-tpm", type=int, default=6000)
    inspect = commands.add_parser("status")
    inspect.add_argument("--campaign", type=Path, required=True)
    combined = commands.add_parser("aggregate")
    combined.add_argument("--campaign", type=Path, required=True)
    combined.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "status":
            with closing(Journal(args.campaign, read_only=True)) as journal:
                journal.db.execute("BEGIN")
                print(
                    encode(
                        {
                            "identity": journal.identity(),
                            "windows": [
                                {
                                    **window,
                                    "dispatch_accounting": dispatch_metrics(
                                        journal.attempts(window["id"]), MODEL_BY_PROVIDER
                                    ),
                                }
                                for window in journal.windows()
                            ],
                            "cells": [
                                {
                                    "key": row["key"],
                                    "window": row["window"],
                                    "state": row["state"],
                                    "result": {
                                        k: v
                                        for k, v in (row["evidence"] or {}).items()
                                        if k
                                        in ("status", "success", "error", "failures", "stop_reason")
                                    },
                                }
                                for row in journal.cells()
                            ],
                        }
                    )
                )
            return
        cfg = Settings(_env_file=None)  # type: ignore[call-arg]
        corpus = Corpus.frozen()
        if args.action == "check":
            require_clean_inputs()
            campaign = identity(cfg)
            if campaign["git"] != args.revision:
                raise ValueError("Checkout does not match the pinned execution revision")
            print(encode(campaign))
        elif args.action == "aggregate":
            print(aggregate(args.campaign, corpus, cfg, partial=args.partial))
        else:
            selected = Selection(args.setup, args.kind, args.run_index, args.segment)
            items = corpus.ids(selected)
            if args.dry_run:
                identity(cfg)
                preflight(cfg, request_estimate(corpus, selected, items), True, False)
                print(encode({"scope": asdict(selected), "ids": items}))
                return
            requests = {
                p: count
                for p in ("gemini", "groq")
                if (count := getattr(args, f"{p}_requests")) is not None
            }
            tokens = {
                p: count
                for p in ("gemini", "groq")
                if (count := getattr(args, f"{p}_tokens")) is not None
            }
            _, stopped = asyncio.run(
                collect(
                    args.campaign,
                    corpus,
                    selected,
                    cfg,
                    requests=requests,
                    tokens=tokens,
                    groq_tpm=args.groq_tpm,
                    resume=args.resume,
                    reviewed=args.reviewed_first_groq_segment,
                )
            )
            if stopped:
                parser.exit(
                    2, f"Window stopped: {stopped}. Review the journal and preserve the evidence.\n"
                )
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f"Comparison refused: {exc}\n")


if __name__ == "__main__":
    main()
