"""One checkpoint thread per task, with a single coordinator between worker waves."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import nullcontext
from typing import Any, Protocol, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from conductor.agents import (
    RESEARCHER_PROMPT_VERSION,
    REVIEWER_PROMPT_VERSION,
    REVIEWER_REQUIREMENTS_VERSIONS,
    WRITER_PROMPT_VERSION,
)
from conductor.agents.plan_validation import ready_subtasks, topological_order, validate_plan
from conductor.agents.reviewer import assess
from conductor.agents.specialists import Meter, SpecialistLoop
from conductor.agents.supervisor import PROMPT_VERSION, InvalidPlan, Supervisor
from conductor.config.settings import Settings
from conductor.db.approvals import Intent
from conductor.graph.decisions import apply_decisions, requests
from conductor.graph.requirements import StepRequirements, delivery_recipient, step_requirements
from conductor.graph.state import RETRYABLE_EXECUTION_ERRORS, Job, Outcome, State, Usage
from conductor.llm.base import StructuredOutputError
from conductor.memory.service import MemoryService
from conductor.schemas import (
    Approval,
    ApprovalTrigger,
    Specialist,
    Subtask,
    SubtaskStatus,
    TraceStatus,
    TraceType,
)
from conductor.tools.schemas import ToolFailure
from conductor.trace.context import CURRENT_NODE, TaskTrace
from conductor.trace.redaction import safe_trace


class GraphStep(Protocol):
    def __call__(self, state: State, config: RunnableConfig) -> State | Awaitable[State]: ...


def delivery_scope(
    state: State, subtask: Subtask, requirements: StepRequirements | None
) -> tuple[bool, str | None]:
    if requirements is not None:
        dependency = requirements.upstream_report_id
        if dependency is None:
            return False, None
    else:
        if len(subtask.depends_on) != 1:
            return False, None
        dependency = subtask.depends_on[0]
        writer = next(sub for sub in state["plan"].subtasks if sub.id == dependency)
        if delivery_recipient(subtask, writer, qualified=False) is None:
            return False, None
    report = state["outcomes"].get(dependency)
    if report and report.status == "done" and report.review and report.review.verdict == "accept":
        return True, report.report_hash
    return True, None


def summarize(state: State) -> State:
    usages = [state.get("planning_usage", Usage())]
    warnings = list(state.get("memory_warnings", []))
    for key in sorted(state.get("outcomes", {})):
        outcome = state["outcomes"][key]

        warnings.extend(f"{key}: {warning}" for warning in outcome.warnings)
    usages.extend(record.usage for record in state.get("history", {}).values())
    return usage_summary(usages, warnings)


def usage_summary(usages: Sequence[Usage], warnings: list[str]) -> State:
    totals = Usage(
        tokens_in=sum(u.tokens_in for u in usages),
        tokens_out=sum(u.tokens_out for u in usages),
        cost_usd=sum(u.cost_usd for u in usages),
        cached_calls=sum(u.cached_calls for u in usages),
        missing=any(u.missing for u in usages),
        unknown_price=any(u.unknown_price for u in usages),
        estimated=any(u.estimated for u in usages),
    )
    if totals.missing:
        warnings.append("Provider usage unavailable for one or more calls; totals are incomplete.")
    if totals.unknown_price:
        warnings.append("Model price unavailable; unpriced usage contributes zero cost.")
    if totals.estimated:
        warnings.append(
            "Token counts include deterministic estimates when provider usage was missing."
        )
    if totals.cached_calls:
        warnings.append(f"{totals.cached_calls} cached LLM response(s) excluded from live usage.")
    return {"totals": totals, "warnings": warnings}


def latest_outcomes(state: State) -> dict[str, Outcome]:
    outcomes: dict[str, Outcome] = {}
    for key, record in sorted(
        state.get("history", {}).items(),
        key=lambda item: (
            item[1].attempt,
            item[0].endswith(":human"),
            item[0].endswith(":review"),
            int(item[0].split(":")[2]) if len(item[0].split(":")) == 4 else 0,
            item[0].endswith(":work"),
        ),
    ):
        outcomes[key.split(":")[0]] = record
    return outcomes


async def run_graph(
    task_id: str,
    goal: str,
    config: Settings,
    supervisor: Supervisor,
    loop: SpecialistLoop,
    saver: BaseCheckpointSaver[Any],
    persist: Callable[[State], None],
    meters: dict[str, Meter] | None = None,
    *,
    read_decision: Callable[[str], Approval] | None = None,
    resume: bool = False,
    trace: TaskTrace | None = None,
    memory: MemoryService | None = None,
    user_id: str = "demo",
) -> State:
    accounting = meters if meters is not None else {}
    workers: set[asyncio.Task[Any]] = set()

    def new_meter(key: str) -> Meter:
        meter = Meter(config.llm_model)
        accounting[key] = meter
        return meter

    def planning_version(state: State) -> str:
        return state.get(
            "supervisor_prompt_version",
            PROMPT_VERSION if state.get("writer_prompt_version") == "v3" else "v1",
        )

    def intake(state: State) -> State:
        return {
            "approvals": [],
            "memories": [],
            "claimed": [],
            "outcomes": {},
            "history": {},
            "supervisor_prompt_version": config.supervisor_prompt_version
            if WRITER_PROMPT_VERSION == "v3"
            else "v1",
            "writer_prompt_version": WRITER_PROMPT_VERSION,
            "reviewer_prompt_version": REVIEWER_PROMPT_VERSION
            if WRITER_PROMPT_VERSION == "v3"
            else "v1",
        }

    async def retrieve_memory(state: State) -> State:
        assert memory is not None
        node = CURRENT_NODE.get()
        try:
            memories = await memory.retrieve(
                user_id, state["goal"], config.memory_top_k, config.memory_min_relevance
            )
        except Exception:
            if node is not None:
                node.emit(
                    TraceType.MEMORY_RETRIEVED,
                    "memory_retrieved",
                    "result",
                    status="warning",
                    output={"code": "memory_retrieval_failed"},
                )
            return {
                "memory_warnings": ["Memory retrieval failed. Planning continued without memory."]
            }
        if node is not None:
            node.emit(
                TraceType.MEMORY_RETRIEVED,
                "memory_retrieved",
                "result",
                output={
                    "count": len(memories),
                    "items": [
                        {
                            "id": item.id,
                            "task_id": item.task_id,
                            "kind": item.kind,
                            "text": item.text,
                        }
                        for item in memories
                    ],
                },
            )
        return {"memories": [*memories]}

    async def plan(state: State) -> State:
        meter = new_meter("supervisor")
        try:
            draft = await supervisor.plan(
                state["goal"],
                state.get("memories", []),
                observe=meter.observe,
                prompt_version=planning_version(state),
            )
            return {"plan": draft.plan, "planning_usage": meter.usage}
        except InvalidPlan:
            return {"error": "invalid_plan", "planning_usage": meter.usage}

    def validate(state: State) -> State:
        if state.get("error"):
            return {}
        if not validate_plan(state["plan"], max_subtasks=config.max_subtasks).valid:
            return {"error": "invalid_plan"}
        if state["plan"].confidence < config.plan_confidence_min:
            intent = Intent(
                task_id=task_id,
                trigger=ApprovalTrigger.LOW_PLAN_CONFIDENCE,
                occurrence="plan",
                proposal=state["plan"].model_dump(mode="json"),
                reasoning="Validated plan is below the confidence threshold.",
            )
            return {"intents": [intent.model_dump(mode="json")]}
        return {}

    async def execute(state: State) -> State:
        loop.check()
        loop.executor.bind_validated_plan(task_id, state["plan"])
        outcomes = latest_outcomes(state)
        state = {**state, "outcomes": outcomes}
        done = {key for key, item in outcomes.items() if item.status == SubtaskStatus.DONE}
        ready = [
            sub.id
            for sub in ready_subtasks(state["plan"], done)
            if sub.id not in outcomes
            or outcomes[sub.id].status in (SubtaskStatus.PENDING, SubtaskStatus.IN_REVIEW)
        ]
        claimed = ready[: config.max_parallel]
        error = None
        if any(
            item.status == SubtaskStatus.FAILED or item.error == "required_report_skipped"
            for item in outcomes.values()
        ):
            error = next((item.error for item in outcomes.values() if item.error), "subtask_failed")
            claimed = []
        elif not claimed and len(outcomes) < len(state["plan"].subtasks):
            error = "blocked_dependencies"
        update: State = {
            "outcomes": outcomes,
            "claimed": claimed,
            "error": error,
            **summarize(state),
        }
        intents = requests(state)
        for intent in intents:
            if intent["trigger"] == "low_review_score":
                key = str(intent["subtask_id"])
                candidate = outcomes[key]
                if candidate.report_hash:
                    intent["proposal"] = loop.workspace.candidate(
                        key, candidate.attempt, candidate.report_hash
                    )
        update["intents"] = intents
        persist({**state, **update})
        return update

    def dispatch(state: State) -> list[Send] | str:
        if state.get("intents"):
            return "await_decision"
        if not state["claimed"]:
            return "synthesis"
        terminal = topological_order(state["plan"])[-1].id
        sends = []
        for sub in state["plan"].subtasks:
            if sub.id not in state["claimed"]:
                continue
            prior = state["outcomes"].get(sub.id)
            continuing = prior is not None and prior.continuation is not None
            reviewing = prior is not None and prior.status == SubtaskStatus.IN_REVIEW
            records = [
                v
                for k, v in state["history"].items()
                if k.startswith(sub.id + ":") and k.endswith(":work")
            ]
            previous_evidence = [
                entry
                for record in sorted(records, key=lambda r: r.attempt)
                for entry in record.evidence
            ][-12:]
            deps = {key: state["outcomes"][key].evidence for key in sub.depends_on}
            reviewer_version = state.get("reviewer_prompt_version")
            requirements = (
                step_requirements(state["plan"], sub)
                if reviewer_version in REVIEWER_REQUIREMENTS_VERSIONS
                else None
            )
            delivery_only, upstream_report_hash = delivery_scope(state, sub, requirements)
            sends.append(
                Send(
                    "reviewer" if reviewing else sub.specialist.value,
                    Job(
                        task_id=task_id,
                        goal=state["goal"],
                        subtask=sub,
                        terminal=sub.id == terminal,
                        writer_prompt_version=state.get("writer_prompt_version", "v1"),
                        reviewer_prompt_version=reviewer_version,
                        requirements=requirements,
                        delivery_only=delivery_only,
                        upstream_report_hash=upstream_report_hash,
                        deliveries=prior.deliveries if prior else [],
                        dependencies={key: state["outcomes"][key].result for key in sub.depends_on},
                        continuation=prior if continuing else None,
                        attempt=(prior.attempt + int(not reviewing and not continuing))
                        if prior
                        else 1,
                        failures=prior.failures if prior else 0,
                        review_cycles=prior.review_cycles if prior else 0,
                        feedback=prior.feedback[:2000] if prior and prior.feedback else None,
                        previous_output=(prior.revision_excerpt or prior.result.output[:4000])
                        if prior
                        else None,
                        prior_evidence=previous_evidence,
                        dependency_evidence=deps,
                        candidate=prior if reviewing else None,
                        gated=prior.gated if prior else False,
                        email_invocation=prior.email_invocation if prior else None,
                    ),
                )
            )
        return sends

    async def worker(state: Job) -> State:
        task = asyncio.current_task()
        assert task is not None
        workers.add(task)
        reviewing = state.candidate is not None
        key = f"{state.subtask.id}:{state.attempt}"
        if state.continuation:
            key += f":{state.continuation.result.tool_calls_used}"
        key += ":review" if reviewing else ":work"
        agent = "reviewer" if reviewing else state.subtask.specialist.value
        version = (
            state.reviewer_prompt_version or ("v2" if state.writer_prompt_version == "v3" else "v1")
            if reviewing
            else state.writer_prompt_version
            if agent == "writer"
            else RESEARCHER_PROMPT_VERSION
            if agent == "researcher"
            else "v1"
        )
        scope = (
            trace.node(
                agent,
                f"step:{key}",
                agent=agent,
                version=version,
                metadata={
                    "subtask_id": state.subtask.id,
                    "attempt": state.attempt,
                    "review_cycles": state.review_cycles,
                },
            )
            if trace is not None
            else nullcontext()
        )
        try:
            with scope as node:
                if not reviewing:
                    with loop.workspace.attempt(
                        state.subtask.id,
                        state.attempt,
                        writer_version=state.writer_prompt_version,
                        reviewer_version=state.reviewer_prompt_version,
                    ):
                        outcome = await loop.run(state, new_meter(key))
                    if outcome.status == SubtaskStatus.DONE:
                        outcome.status = SubtaskStatus.IN_REVIEW
                    elif (
                        outcome.status == SubtaskStatus.FAILED
                        and outcome.error in RETRYABLE_EXECUTION_ERRORS
                        and outcome.failures <= config.max_subtask_retries
                    ):
                        # Preserve the failure without starting another delivery attempt.
                        if loop.has_confirmed_delivery(state, outcome.deliveries):
                            outcome.warnings.append(
                                "Simulated delivery succeeded. A new execution attempt needs human approval."
                            )
                        else:
                            outcome.status = SubtaskStatus.PENDING
                            outcome.revision_excerpt = state.previous_output
                            hint = "Try a different approach using the observed errors."
                            if outcome.error == "report_write_missing":
                                hint += " Write the assigned report to report.md in this attempt before returning Finish."
                            elif (
                                state.requirements is not None
                                and outcome.error == "delivery_unverified"
                            ):
                                hint += " The assigned delivery requires a successful authorized tool receipt."
                            outcome.feedback = (hint + " " + (state.feedback or "")[:1800]).strip()
                else:
                    outcome = await review(state, new_meter(key))
                loop.check()
                if node is not None:
                    if outcome.continuation is not None:
                        node.status = TraceStatus.ESCALATED
                    elif outcome.status == SubtaskStatus.FAILED:
                        node.status = TraceStatus.ERROR
                    elif outcome.status == SubtaskStatus.PENDING:
                        node.status = TraceStatus.WARNING
                        node.emit(
                            TraceType.NODE,
                            "review_revision" if reviewing else "specialist_retry",
                            "retry",
                            status="warning",
                            output={"next_attempt": state.attempt + 1, "error": outcome.error},
                        )
                    if outcome.error is not None:
                        node.emit(
                            TraceType.ERROR,
                            outcome.error,
                            "failure",
                            status="error",
                            output={"code": outcome.error},
                        )
                return {"history": {key: outcome}}
        finally:
            workers.discard(task)

    async def review(job: Job, meter: Meter) -> Outcome:
        assert job.candidate is not None
        candidate = job.candidate.model_copy(deep=True)
        candidate.usage = meter.usage
        try:
            loop.check()
            requirements = job.requirements
            if requirements is not None and requirements.report and not candidate.report_hash:
                raise ToolFailure("report_unverified", "No verified report for this attempt.")
            report = (
                loop.workspace.candidate(job.subtask.id, job.attempt, candidate.report_hash)
                if candidate.report_hash
                else None
            )
            if candidate.delivery_report_hash:
                loop.workspace.verified_report(candidate.delivery_report_hash)
            evidence: dict[str, object] = {
                "expected_output": job.subtask.expected_output,
                "assignment": job.subtask.description,
                "candidate": candidate.result.model_dump(),
                "report": report,
                "observations": job.prior_evidence,
                "dependencies": {k: v.model_dump() for k, v in job.dependencies.items()},
                "dependency_observations": job.dependency_evidence,
                "delivery_warnings": candidate.warnings,
            }
            review_version = job.reviewer_prompt_version or (
                "v2" if job.writer_prompt_version == "v3" else "v1"
            )
            receipts = candidate.deliveries
            if requirements is not None:
                receipts = [
                    receipt
                    for receipt in candidate.deliveries
                    if loop.executor.confirms_delivery(
                        receipt.authorization(job.task_id, job.subtask.id), receipt.receipt
                    )
                ]
                if requirements.delivery and not receipts:
                    candidate.status = SubtaskStatus.FAILED
                    candidate.error = "delivery_unverified"
                    return candidate
                evidence["requirements"] = {
                    "verified_report": requirements.report,
                    "authorized_simulated_delivery": requirements.delivery,
                }
                evidence.pop("observations")
                evidence["current_observations"] = candidate.evidence
                evidence["revision_observations"] = [
                    entry for entry in job.prior_evidence if entry.get("attempt") != job.attempt
                ]
            if review_version == "v2" or review_version in REVIEWER_REQUIREMENTS_VERSIONS:
                evidence["authorized_delivery_receipts"] = [
                    {
                        "approval_id": delivery.approval_id,
                        "occurrence": delivery.occurrence,
                        "recipient": safe_trace(delivery.arguments.to),
                        "receipt": delivery.receipt.model_dump(mode="json"),
                    }
                    for delivery in receipts
                ]
            try:
                result = await assess(
                    config,
                    loop.calls,
                    loop.factory,
                    evidence,
                    meter.observe,
                    prompt_version=review_version,
                    email_delivery_deferred=(
                        requirements is None
                        and job.subtask.specialist == Specialist.WRITER
                        and report is not None
                        and loop.executor.sensitive_eligible(
                            job.task_id, job.subtask.id, "send_email"
                        )
                        and candidate.email_invocation != "executed"
                    ),
                )
            except TimeoutError as error:
                loop.check()
                raise RuntimeError("Reviewer provider timed out") from error
            loop.check()
            node = CURRENT_NODE.get()
            if node is not None:
                node.emit(
                    TraceType.REVIEW,
                    "review",
                    "verdict",
                    status="ok" if result.verdict == "accept" else "warning",
                    output=result.model_dump(mode="json"),
                    meta={"verdict": result.verdict, "score": result.score},
                )
            candidate.review = result
            candidate.feedback = result.feedback
            if result.verdict == "reject":
                candidate.revision_excerpt = (report or candidate.result.output)[:4000]
            if result.verdict == "accept":
                if candidate.report_hash:
                    loop.workspace.publish(job.subtask.id, job.attempt, candidate.report_hash)
                candidate.status = SubtaskStatus.DONE
                candidate.evidence = (
                    [e for group in job.dependency_evidence.values() for e in group]
                    + job.prior_evidence
                )[-24:]
            elif job.review_cycles < config.max_review_cycles:
                candidate.status = SubtaskStatus.PENDING
                candidate.review_cycles += 1
            else:
                candidate.status = SubtaskStatus.FAILED
                candidate.error = "review_exhausted"
        except TimeoutError:
            raise
        except ToolFailure:
            candidate.status = SubtaskStatus.FAILED
            candidate.error = "report_unverified"
        except Exception as error:
            if isinstance(error, StructuredOutputError):
                meter.observe(error.usage)
            else:
                meter.observe(None)
            candidate.status = SubtaskStatus.FAILED
            candidate.error = "review_failed"
        return candidate

    async def synthesis(state: State) -> State:
        update = summarize(state)
        if "plan" in state:
            ordered = topological_order(state["plan"])
            terminal = state.get("outcomes", {}).get(ordered[-1].id)
            if not state.get("error") and terminal:
                delivery_report = terminal.delivery_report_hash
                if terminal.status == SubtaskStatus.SKIPPED:
                    subtask = ordered[-1]
                    requirements = (
                        step_requirements(state["plan"], subtask)
                        if state.get("reviewer_prompt_version") in REVIEWER_REQUIREMENTS_VERSIONS
                        else None
                    )
                    _, delivery_report = delivery_scope(state, subtask, requirements)
                    if not delivery_report:
                        update["error"] = "report_unverified"
                if delivery_report:
                    try:
                        update["result"] = loop.workspace.verified_report(delivery_report)
                    except ToolFailure:
                        update["error"] = "report_unverified"
                    return update
            use_prior = state.get("error") or (
                terminal and terminal.status == SubtaskStatus.SKIPPED
            )
            candidates = reversed(ordered) if use_prior else reversed(ordered[-1:])
            for sub in candidates:
                outcome = state.get("outcomes", {}).get(sub.id)
                if outcome and outcome.status == SubtaskStatus.DONE and outcome.report_hash:
                    try:
                        content = loop.workspace.verified_report(outcome.report_hash)
                    except ToolFailure:
                        break
                    update["result"] = content
                    return update
        if not state.get("error"):
            update["error"] = "report_unverified"
        return update

    async def deliver(state: State) -> State:
        loop.check()
        persist(state)
        return {}

    def await_decision(state: State) -> State:
        interrupt([Intent.model_validate(raw).id for raw in state["intents"]])
        if read_decision is None:
            raise RuntimeError("Approval repository unavailable")
        return apply_decisions(state, read_decision, loop.workspace)

    def traced_sync(
        name: str,
        entry: Callable[[State], State],
    ) -> GraphStep:
        def invoke(state: State, config: RunnableConfig) -> State:
            if trace is None:
                return entry(state)
            step = config.get("metadata", {}).get("langgraph_step", 0)
            with trace.node(name, f"graph:{name}:{step}") as node:
                try:
                    result = entry(state)
                except GraphInterrupt:
                    node.status = TraceStatus.ESCALATED
                    raise
                if result.get("error"):
                    node.status = TraceStatus.ERROR
                return result

        return invoke

    def traced_async(
        name: str,
        entry: Callable[[State], Awaitable[State]],
    ) -> GraphStep:
        async def invoke(state: State, config: RunnableConfig) -> State:
            if trace is None:
                return await entry(state)
            step = config.get("metadata", {}).get("langgraph_step", 0)
            agent = "supervisor" if name == "plan" else None
            version = planning_version(state) if agent else None
            with trace.node(name, f"graph:{name}:{step}", agent=agent, version=version) as node:
                result = await entry(state)
                if result.get("error"):
                    node.status = TraceStatus.ERROR
                return result

        return invoke

    builder = StateGraph(State)
    builder.add_node("await_decision", traced_sync("await_decision", await_decision))
    builder.add_conditional_edges(
        "await_decision", lambda s: "synthesis" if s.get("rejected") else "execute"
    )
    builder.add_node("intake", traced_sync("intake", intake))
    builder.add_node("plan", traced_async("plan", plan))
    builder.add_node("validate_plan", traced_sync("validate_plan", validate))
    builder.add_node("execute", traced_async("execute", execute))
    builder.add_node("synthesis", traced_async("synthesis", synthesis))
    builder.add_node("deliver", traced_async("deliver", deliver))
    builder.add_edge(START, "intake")
    if memory is not None:
        builder.add_node("retrieve_memory", traced_async("retrieve_memory", retrieve_memory))
        builder.add_edge("intake", "retrieve_memory")
        builder.add_edge("retrieve_memory", "plan")
    else:
        builder.add_edge("intake", "plan")
    builder.add_edge("plan", "validate_plan")
    builder.add_conditional_edges(
        "validate_plan",
        lambda s: (
            "synthesis" if s.get("error") else "await_decision" if s.get("intents") else "execute"
        ),
    )
    for name in ("researcher", "analyst", "writer", "reviewer"):
        builder.add_node(name, worker, input_schema=Job)
        builder.add_edge(name, "execute")
    builder.add_conditional_edges("execute", dispatch)
    builder.add_edge("synthesis", "deliver")
    builder.add_edge("deliver", END)
    graph = builder.compile(checkpointer=saver)
    try:
        graph_config: RunnableConfig = {
            "configurable": {"thread_id": task_id},
            "max_concurrency": config.max_parallel,
            "recursion_limit": 12
            + 12
            * config.max_subtasks
            * (1 + config.max_review_cycles + config.max_subtask_retries),
        }
        initial: State | Command[Any] | None = {"task_id": task_id, "goal": goal}
        if resume:
            snapshot = await graph.aget_state(graph_config)
            if not snapshot.next:
                return cast(State, snapshot.values)
            restored = cast(State, snapshot.values)
            if (
                "plan" in restored
                and validate_plan(restored["plan"], max_subtasks=config.max_subtasks).valid
            ):
                loop.executor.bind_validated_plan(task_id, restored["plan"])
            initial = Command(resume=True) if snapshot.interrupts else None
        result = await graph.ainvoke(initial, graph_config, durability="sync")
        return cast(State, result)
    finally:
        pending = tuple(workers)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
