"""Aggregate the recorded evidence for a task creation cohort."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from math import fsum, isfinite
from statistics import fmean
from typing import cast

from sqlalchemy import select

from conductor.db.models import ApprovalRow, TaskRow, TraceEventRow
from conductor.schemas import ApprovalTrigger, Count, Measurement, Schema, TaskStatus, TraceType
from conductor.trace.read import TERMINAL_STATUSES
from conductor.trace.recorder import DatabaseTraceRecorder
from conductor.trace.redaction import safe_trace

MAX_DENSE_DAYS = 366


class EventLatency(Schema):
    event_type: TraceType
    p50_ms: Measurement
    p95_ms: Measurement
    sample_count: Count


class TaskDay(Schema):
    date: date
    count: Count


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
    latency_by_event_type: list[EventLatency]
    tasks_over_time: list[TaskDay]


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


def task_days(counts: Counter[date], start: datetime | None, end: datetime | None) -> list[TaskDay]:
    if not counts:
        return []
    first = start.astimezone(UTC).date() if start is not None else min(counts)
    last = max(counts)
    if end is not None:
        stop = end.astimezone(UTC)
        last = date.fromordinal(stop.date().toordinal() - (stop.time() == time.min))
    span = last.toordinal() - first.toordinal() + 1
    if span > MAX_DENSE_DAYS:
        return [TaskDay(date=day, count=count) for day, count in sorted(counts.items())]
    days = (date.fromordinal(i) for i in range(first.toordinal(), last.toordinal() + 1))
    return [TaskDay(date=day, count=counts[day]) for day in days]


def distributions(samples: dict[TraceType, list[float]]) -> list[EventLatency]:
    result = []
    for event_type, values in sorted(samples.items()):
        values.sort()
        p50, p95 = percentile(values, 0.50), percentile(values, 0.95)
        if p50 is not None and p95 is not None:
            result.append(
                EventLatency(
                    event_type=event_type, p50_ms=p50, p95_ms=p95, sample_count=len(values)
                )
            )
    return result


def metric_label(label: str, secrets: Sequence[str]) -> str:
    # Match the bounded label redaction applied by the trace view.
    return cast(str, safe_trace(label, secrets)) if len(label) <= 200 else "[redacted]"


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
    samples: defaultdict[TraceType, list[float]] = defaultdict(list)
    roots: set[str] = set()
    reviews = rejects = 0
    with recorder.sessions() as session:
        rows = session.execute(
            select(
                TaskRow.id,
                TaskRow.status,
                TaskRow.duration_ms,
                TaskRow.cost_usd,
                TaskRow.created_at,
            ).where(TaskRow.id.in_(cohort))
        ).all()
        statuses = Counter(row.status for row in rows)
        durations = sorted(row.duration_ms for row in rows if row.status in TERMINAL_STATUSES)
        events = session.execute(
            select(
                TraceEventRow.task_id,
                TraceEventRow.type,
                TraceEventRow.name,
                TraceEventRow.agent,
                TraceEventRow.status,
                TraceEventRow.cost_usd,
                TraceEventRow.latency_ms,
                TraceEventRow.meta,
                TraceEventRow.output["error"].as_string().label("tool_error"),
            ).where(
                TraceEventRow.task_id.in_(cohort),
                TraceEventRow.type.in_(("task_created", "llm_call", "tool_call", "review")),
            )
        )
        for event in events:
            safe_meta = safe_trace(event.meta, recorder.secrets)
            meta = safe_meta if isinstance(safe_meta, dict) else {}
            latency: float | None = event.latency_ms
            measured = latency is not None and isfinite(latency) and latency >= 0
            if event.type == "llm_call":
                billable = meta.get("billable")
                if meta.get("cached") is True or billable is False:
                    continue
                model = meta.get("model")
                agent = (
                    metric_label(event.agent, recorder.secrets) if event.agent is not None else None
                )
                ledger[event.task_id] += event.cost_usd
                if agent:
                    by_agent[agent] += event.cost_usd
                if isinstance(model, str):
                    by_model[model] += event.cost_usd
                if agent and isinstance(model, str):
                    attributed[event.task_id] += event.cost_usd
                if latency is not None and measured and (billable is True or event.status == "ok"):
                    live_latencies.append(latency)
                    if billable is True or ("billable" not in meta and latency > 0):
                        samples[TraceType.LLM_CALL].append(latency)
            elif event.type == "tool_call":
                name = metric_label(event.name, recorder.secrets)
                tools[name] += 1
                if event.status in ("ok", "error"):
                    tool_samples[name] += 1
                    tool_errors[name] += event.status == "error"
                    if (
                        latency is not None
                        and measured
                        and meta.get("charged") is True
                        and event.name != "send_email"
                        and event.tool_error != "replay_cache_miss"
                    ):
                        samples[TraceType.TOOL_CALL].append(latency)
            elif event.type == "review":
                verdict = meta.get("verdict")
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
        latency_by_event_type=distributions(samples),
        tasks_over_time=task_days(
            Counter(aware(row.created_at).astimezone(UTC).date() for row in rows), start, end
        ),
    )
