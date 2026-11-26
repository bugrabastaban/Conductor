"""Aggregate the recorded evidence for a task creation cohort."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import fsum
from statistics import fmean

from sqlalchemy import select

from conductor.db.models import ApprovalRow, TaskRow, TraceEventRow
from conductor.schemas import ApprovalTrigger, Schema, TaskStatus
from conductor.trace.read import TERMINAL_STATUSES
from conductor.trace.recorder import DatabaseTraceRecorder, sanitized, trace_snapshot


class AnalyticsSummary(Schema):
    task_counts_by_status: dict[str, int]
    total_tasks: int
    terminal_tasks: int
    success_rate: float | None
    mean_task_duration_ms: float | None
    p50_task_duration_ms: float | None
    p95_task_duration_ms: float | None
    mean_cost_usd_per_task: float | None
    cost_usd_by_agent: dict[str, float]
    cost_usd_by_model: dict[str, float]
    unattributed_cost_usd: float
    tool_usage_counts: dict[str, int]
    tool_failure_rates: dict[str, float | None]
    tool_failure_samples: dict[str, int]
    escalation_rate: float | None
    escalation_rate_by_trigger: dict[str, float | None]
    mean_human_wait_ms: float | None
    human_wait_samples: int
    review_reject_rate: float | None
    review_samples: int
    tasks_with_trace_root: int
    live_llm_latency_samples: int
    mean_live_llm_latency_ms: float | None


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def percentile(sorted_values: list[float], p: float) -> float | None:
    if not sorted_values:
        return None
    position = (len(sorted_values) - 1) * p
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def summary(
    recorder: DatabaseTraceRecorder, start: datetime | None, end: datetime | None
) -> AnalyticsSummary:
    cohort = select(TaskRow.id)
    if start is not None:
        cohort = cohort.where(TaskRow.created_at >= start)
    if end is not None:
        cohort = cohort.where(TaskRow.created_at < end)
    by_agent: defaultdict[str, float] = defaultdict(float)
    by_model: defaultdict[str, float] = defaultdict(float)
    ledger: defaultdict[str, float] = defaultdict(float)
    attributed: defaultdict[str, float] = defaultdict(float)
    tools: Counter[str] = Counter()
    tool_samples: Counter[str] = Counter()
    tool_errors: Counter[str] = Counter()
    escalated: set[str] = set()
    by_trigger: defaultdict[str, set[str]] = defaultdict(set)
    waits: list[float] = []
    live_latencies: list[float] = []
    roots: set[str] = set()
    reviews = rejects = 0
    with recorder.sessions() as session:
        rows = session.execute(
            select(TaskRow.id, TaskRow.status, TaskRow.duration_ms, TaskRow.cost_usd).where(
                TaskRow.id.in_(cohort)
            )
        ).all()
        statuses = Counter(row.status for row in rows)
        durations = sorted(row.duration_ms for row in rows if row.status in TERMINAL_STATUSES)
        events = session.scalars(
            select(TraceEventRow).where(
                TraceEventRow.task_id.in_(cohort),
                TraceEventRow.type.in_(("task_created", "llm_call", "tool_call", "review")),
            )
        )
        for row in events:
            event = sanitized(trace_snapshot(row), recorder.secrets)
            if event.type == "llm_call":
                if event.meta.get("cached") is True or event.meta.get("billable") is False:
                    continue
                model = event.meta.get("model")
                ledger[event.task_id] += event.cost_usd
                if event.agent:
                    by_agent[event.agent] += event.cost_usd
                if isinstance(model, str):
                    by_model[model] += event.cost_usd
                if event.agent and isinstance(model, str):
                    attributed[event.task_id] += event.cost_usd
                if event.meta.get("billable") is True or event.status == "ok":
                    live_latencies.append(event.latency_ms)
            elif event.type == "tool_call":
                tools[event.name] += 1
                if event.status in ("ok", "error"):
                    tool_samples[event.name] += 1
                    tool_errors[event.name] += event.status == "error"
            elif event.type == "review":
                verdict = event.meta.get("verdict")
                if verdict in ("accept", "reject"):
                    reviews += 1
                    rejects += verdict == "reject"
            else:
                roots.add(event.task_id)
        for approval in session.scalars(select(ApprovalRow).where(ApprovalRow.task_id.in_(cohort))):
            by_trigger[approval.trigger].add(approval.task_id)
            if approval.level != "notify":
                escalated.add(approval.task_id)
                if approval.status == "resolved" and approval.resolved_at is not None:
                    delta = aware(approval.resolved_at) - aware(approval.created_at)
                    waits.append(max(0.0, delta.total_seconds() * 1000))
    n = len(rows)
    costs = {row.id: ledger[row.id] if row.id in roots else row.cost_usd for row in rows}
    return AnalyticsSummary(
        task_counts_by_status={s.value: statuses[s.value] for s in TaskStatus},
        total_tasks=n,
        terminal_tasks=len(durations),
        success_rate=rate(statuses["completed"], len(durations)),
        mean_task_duration_ms=fmean(durations) if durations else None,
        p50_task_duration_ms=percentile(durations, 0.50),
        p95_task_duration_ms=percentile(durations, 0.95),
        mean_cost_usd_per_task=fsum(costs.values()) / n if n else None,
        cost_usd_by_agent=dict(sorted(by_agent.items())),
        cost_usd_by_model=dict(sorted(by_model.items())),
        unattributed_cost_usd=fsum(max(0.0, cost - attributed[key]) for key, cost in costs.items()),
        tool_usage_counts=dict(sorted(tools.items())),
        tool_failure_rates={
            tool: rate(tool_errors[tool], tool_samples[tool]) for tool in sorted(tools)
        },
        tool_failure_samples={tool: tool_samples[tool] for tool in sorted(tools)},
        escalation_rate=rate(len(escalated), n),
        escalation_rate_by_trigger={
            trigger.value: rate(len(by_trigger[trigger.value]), n) for trigger in ApprovalTrigger
        },
        mean_human_wait_ms=fmean(waits) if waits else None,
        human_wait_samples=len(waits),
        review_reject_rate=rate(rejects, reviews),
        review_samples=reviews,
        tasks_with_trace_root=len(roots),
        live_llm_latency_samples=len(live_latencies),
        mean_live_llm_latency_ms=fmean(live_latencies) if live_latencies else None,
    )
