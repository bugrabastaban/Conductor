"""One checkpoint thread per task, with a single coordinator between worker waves."""

import asyncio
from collections.abc import Callable, Sequence
from typing import Any, cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from conductor.agents.plan_validation import ready_subtasks, topological_order, validate_plan
from conductor.agents.specialists import Meter, SpecialistLoop, digest
from conductor.agents.supervisor import InvalidPlan, Supervisor
from conductor.config.settings import Settings
from conductor.graph.state import Job, State, Usage
from conductor.schemas import SubtaskStatus
from conductor.tools.schemas import ToolFailure


def summarize(state: State) -> State:
    usages = [state.get("planning_usage", Usage())]
    warnings: list[str] = []
    for key in sorted(state.get("outcomes", {})):
        outcome = state["outcomes"][key]
        usages.append(outcome.usage)
        warnings.extend(f"{key}: {warning}" for warning in outcome.warnings)
    return usage_summary(usages, warnings)


def usage_summary(usages: Sequence[Usage], warnings: list[str]) -> State:
    totals = Usage(
        tokens_in=sum(u.tokens_in for u in usages),
        tokens_out=sum(u.tokens_out for u in usages),
        cost_usd=sum(u.cost_usd for u in usages),
        cached_calls=sum(u.cached_calls for u in usages),
        missing=any(u.missing for u in usages),
        unknown_price=any(u.unknown_price for u in usages),
    )
    if totals.missing:
        warnings.append("Provider usage unavailable for one or more calls; totals are incomplete.")
    if totals.unknown_price:
        warnings.append("Model price unavailable; unpriced usage contributes zero cost.")
    if totals.cached_calls:
        warnings.append(f"{totals.cached_calls} cached LLM response(s) excluded from live usage.")
    return {"totals": totals, "warnings": warnings}


async def run_graph(
    task_id: str,
    goal: str,
    config: Settings,
    supervisor: Supervisor,
    loop: SpecialistLoop,
    saver: BaseCheckpointSaver[Any],
    persist: Callable[[State], None],
    meters: dict[str, Meter] | None = None,
) -> State:
    accounting = meters if meters is not None else {}
    workers: set[asyncio.Task[Any]] = set()

    def new_meter(key: str) -> Meter:
        meter = Meter(config.llm_model)
        accounting[key] = meter
        return meter

    def intake(state: State) -> State:
        return {"approvals": [], "memories": [], "claimed": [], "outcomes": {}}

    async def plan(state: State) -> State:
        meter = new_meter("supervisor")
        try:
            draft = await supervisor.plan(state["goal"], observe=meter.observe)
            return {"plan": draft.plan, "planning_usage": meter.usage}
        except InvalidPlan:
            return {"error": "invalid_plan", "planning_usage": meter.usage}

    def validate(state: State) -> State:
        if state.get("error"):
            return {}
        if not validate_plan(state["plan"], max_subtasks=config.max_subtasks).valid:
            return {"error": "invalid_plan"}
        if state["plan"].confidence < config.plan_confidence_min:
            return {"error": "approval_required"}
        return {}

    async def execute(state: State) -> State:
        loop.check()
        outcomes = state["outcomes"]
        done = {key for key, item in outcomes.items() if item.status == SubtaskStatus.DONE}
        ready = [sub.id for sub in ready_subtasks(state["plan"], done) if sub.id not in outcomes]
        claimed = ready[: config.max_parallel]
        error = None
        if any(item.status == SubtaskStatus.FAILED for item in outcomes.values()):
            error = "subtask_failed"
            claimed = []
        elif not claimed and len(outcomes) < len(state["plan"].subtasks):
            error = "blocked_dependencies"
        update: State = {"claimed": claimed, "error": error, **summarize(state)}
        persist({**state, **update})
        return update

    def dispatch(state: State) -> list[Send] | str:
        if not state["claimed"]:
            return "synthesis"
        terminal = topological_order(state["plan"])[-1].id
        return [
            Send(
                sub.specialist.value,
                Job(
                    task_id=task_id,
                    goal=state["goal"],
                    subtask=sub,
                    terminal=sub.id == terminal,
                    dependencies={key: state["outcomes"][key].result for key in sub.depends_on},
                ),
            )
            for sub in state["plan"].subtasks
            if sub.id in state["claimed"]
        ]

    async def worker(state: Job) -> State:
        task = asyncio.current_task()
        assert task is not None
        workers.add(task)
        try:
            outcome = await loop.run(state, new_meter(state.subtask.id))
            loop.check()
            return {"outcomes": {state.subtask.id: outcome}}
        finally:
            workers.discard(task)

    async def synthesis(state: State) -> State:
        update = summarize(state)
        if "plan" in state:
            ordered = topological_order(state["plan"])
            terminal = state.get("outcomes", {}).get(ordered[-1].id)
            use_prior = state.get("error") or (
                terminal and terminal.status == SubtaskStatus.SKIPPED
            )
            candidates = reversed(ordered) if use_prior else reversed(ordered[-1:])
            for sub in candidates:
                outcome = state.get("outcomes", {}).get(sub.id)
                if outcome and outcome.report_hash:
                    try:
                        content = loop.workspace.read("report.md", loop.check)
                    except ToolFailure:
                        break
                    if content.strip() and digest(content) == outcome.report_hash:
                        update["result"] = content
                        return update
        if not state.get("error"):
            update["error"] = "report_unverified"
        return update

    async def deliver(state: State) -> State:
        loop.check()
        persist(state)
        return {}

    builder = StateGraph(State)
    builder.add_node("intake", intake)
    builder.add_node("plan", plan)
    builder.add_node("validate_plan", validate)
    builder.add_node("execute", execute)
    builder.add_node("synthesis", synthesis)
    builder.add_node("deliver", deliver)
    builder.add_edge(START, "intake")
    builder.add_edge("intake", "plan")
    builder.add_edge("plan", "validate_plan")
    builder.add_conditional_edges(
        "validate_plan", lambda s: "synthesis" if s.get("error") else "execute"
    )
    for name in ("researcher", "analyst", "writer"):
        builder.add_node(name, worker, input_schema=Job)
        builder.add_edge(name, "execute")
    builder.add_conditional_edges("execute", dispatch)
    builder.add_edge("synthesis", "deliver")
    builder.add_edge("deliver", END)
    graph = builder.compile(checkpointer=saver)
    try:
        result = await graph.ainvoke(
            {"task_id": task_id, "goal": goal},
            {
                "configurable": {"thread_id": task_id},
                "max_concurrency": config.max_parallel,
                "recursion_limit": 50,
            },
        )
        return cast(State, result)
    finally:
        pending = tuple(workers)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
