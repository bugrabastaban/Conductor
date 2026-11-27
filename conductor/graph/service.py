"""Own the persistent queue and all graph workers for one API lifespan."""

import asyncio
import logging
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import ValidationError

from conductor.agents.specialists import Meter, SpecialistLoop
from conductor.agents.supervisor import Supervisor
from conductor.config.settings import Settings
from conductor.db.approvals import Approvals, Intent
from conductor.db.tasks import Tasks
from conductor.graph.decisions import requests
from conductor.graph.report import TaskWorkspace
from conductor.graph.state import State, Usage
from conductor.graph.workflow import latest_outcomes, run_graph, summarize, usage_summary
from conductor.llm.base import LLMProvider, StructuredOutputError
from conductor.llm.live import LiveCalls, ReplayMiss, RetryExhausted
from conductor.memory.service import EXTRACT_VERSION, Extraction, MemoryService
from conductor.schemas import ApprovalTrigger, Task, TaskCreate, TraceStatus, TraceType
from conductor.tools.builtins import make_tool_executor
from conductor.trace.context import TaskTrace


class TaskService:
    def __init__(
        self,
        tasks: Tasks,
        settings: Settings,
        calls: LiveCalls,
        factory: Callable[[], LLMProvider],
        saver: BaseCheckpointSaver[Any],
        workspace: Path,
        monotonic: Callable[[], float] = time.monotonic,
        *,
        memory: MemoryService | None = None,
    ) -> None:
        self.tasks, self.settings, self.calls, self.factory = tasks, settings, calls, factory
        self.approvals = Approvals(tasks, settings.max_subtasks)
        self.saver, self.workspace, self.time = saver, workspace, monotonic
        self.active: set[asyncio.Task[None]] = set()
        self.closing = False
        self.resetting = False
        self.lifecycle = asyncio.Lock()
        self.memory = memory

    async def reconcile(self) -> None:
        if self.memory is not None:
            for task in self.tasks.pending_memory():
                await self.write_memory(task)
        for key in self.tasks.recoverable():
            cp = await self.saver.aget_tuple({"configurable": {"thread_id": key}})
            if cp is None:
                continue
            values = cp.checkpoint["channel_values"]
            checkpoint_state = cast(State, values)
            proposed = bool(
                values.get("plan")
                and requests({**checkpoint_state, "outcomes": latest_outcomes(checkpoint_state)})
            )
            if (
                proposed
                or values.get("intents")
                or any(a.level != "notify" for a in self.approvals.find(task_id=key))
            ):
                # A durable approval barrier stops the active clock at its checkpoint.
                interrupted = any(
                    channel == "__interrupt__" for _, channel, _ in cp.pending_writes or ()
                )
                end = (
                    datetime.fromisoformat(cp.checkpoint["ts"])
                    if interrupted
                    else self.tasks.clock.now()
                )
                self.tasks.requeue(key, end)

    def start(self) -> None:
        self.tasks.recover()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.fill()

    def submit(self, body: TaskCreate) -> Task:
        task = self.tasks.create(body)
        self.fill()
        return task

    def fill(self) -> None:
        while (
            not (self.closing or self.resetting)
            and len(self.active) < self.settings.max_concurrent_tasks
        ):
            task = self.tasks.claim()
            if task is None:
                break
            worker = asyncio.create_task(self.run(task), name=task.id)
            self.active.add(worker)
            worker.add_done_callback(self.finished)

    def finished(self, worker: asyncio.Task[None]) -> None:
        self.active.remove(worker)
        self.fill()

    async def close(self) -> None:
        self.closing = True
        workers = tuple(self.active)
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    async def reset(self) -> None:
        async with self.lifecycle:
            self.resetting = True
            try:
                # No new submissions or resolutions can schedule workers while this lock is held.
                if self.active:
                    await asyncio.wait(tuple(self.active))
                if self.memory is not None:
                    self.memory.store.clear()
                with self.tasks.sessions() as session:
                    sqlite = session.get_bind().dialect.name == "sqlite"
                if sqlite:
                    threads = {
                        checkpoint.config["configurable"]["thread_id"]
                        async for checkpoint in self.saver.alist(None)
                    }
                    for thread in threads:
                        await self.saver.adelete_thread(thread)
                self.tasks.reset()
            finally:
                self.resetting = False
                self.fill()

    async def write_memory(self, task: Task) -> None:
        if self.memory is None or not task.use_memory or task.status != "completed":
            return
        pending = self.tasks.memory_work(task.id)
        if pending is None:
            return
        created, staged = pending
        started = self.time()
        trace = TaskTrace(self.tasks.trace, task.id, self.tasks.clock, self.tasks.ids, self.time)
        warning = None
        code = None
        items = []
        with trace.node(
            "write_memory", "memory:write", agent="memory", version=EXTRACT_VERSION
        ) as node:
            try:
                async with asyncio.timeout(min(self.settings.task_timeout_s, 60)):
                    if staged is None:
                        tools: dict[str, list[str]] = {"ok": [], "error": []}
                        for event in self.tasks.tool_events(task.id):
                            if event.status in tools and event.name not in tools[event.status]:
                                tools[event.status].append(event.name)
                        lessons = await self.memory.extract(
                            task,
                            tools,
                            self.calls,
                            self.settings.llm_provider,
                            self.settings.llm_model,
                            self.factory,
                        )
                        self.tasks.stage_memory(
                            task.id, [lesson.model_dump(mode="json") for lesson in lessons]
                        )
                    else:
                        lessons = Extraction.model_validate({"items": staged}).items
                    items = await self.memory.publish(task, lessons, created)
            except (StructuredOutputError, ValidationError):
                code = "memory_extraction_invalid"
                warning = "Memory extraction returned invalid output."
            except Exception:
                code = "memory_write_failed"
                warning = "Memory could not be saved. The completed report remains available."
            if code:
                node.status = TraceStatus.WARNING
            elapsed = max(0.0, (self.time() - started) * 1000)
            state = self.measured(
                {
                    "task_id": task.id,
                    "totals": Usage(),
                    "warnings": [*task.warnings, *([warning] if warning else [])],
                }
            )
            self.tasks.finish_memory(
                task.id,
                state,
                task.totals.duration_ms + elapsed,
                self.tasks.event(
                    task.id,
                    TraceType.MEMORY_WRITTEN,
                    "memory_written",
                    node.status,
                    parent_id=node.parent,
                    agent="memory",
                    prompt_version=EXTRACT_VERSION,
                    latency_ms=elapsed,
                    output={
                        "count": len(items),
                        "ids": [item.id for item in items],
                        "code": code,
                    },
                ),
            )
            self.notify_budget({**state, "goal": task.goal}, task.totals.duration_ms + elapsed)

    def notify_budget(self, state: State, elapsed: float) -> None:
        cost = state.get("totals")
        if cost and cost.cost_usd > self.settings.soft_budget_usd:
            intent = Intent(
                task_id=state["task_id"],
                trigger=ApprovalTrigger.BUDGET_EXCEEDED,
                occurrence="budget",
                proposal={
                    "cost_usd": cost.cost_usd,
                    "soft_budget_usd": self.settings.soft_budget_usd,
                },
                reasoning="Observed notional cost exceeded the soft budget.",
            )
            self.approvals.materialize(
                {**state, "intents": [intent.model_dump(mode="json")]}, elapsed, waiting=False
            )

    def pause(self, state: State, elapsed: float) -> None:
        values = self.measured({**state, **summarize(state)})
        self.tasks.progress(state["task_id"], values, elapsed)
        self.notify_budget(values, elapsed)
        self.approvals.materialize(values, elapsed, waiting=True)

    def measured(self, state: State) -> State:
        key = state["task_id"]
        if "totals" not in state or self.tasks.trace.root(key) is None:
            return state
        calls = self.tasks.trace.events(key, kind="llm_call")
        billable = [call for call in calls if call.meta.get("billable") is True]
        usage = Usage(
            tokens_in=sum(call.tokens_in for call in billable),
            tokens_out=sum(call.tokens_out for call in billable),
            cost_usd=sum(call.cost_usd for call in billable),
            cached_calls=sum(call.meta.get("cached") is True for call in calls),
            missing=any(call.meta.get("usage_incomplete") is True for call in calls),
            unknown_price=any(call.meta.get("unknown_model") is True for call in billable),
            estimated=any(call.meta.get("tokens_estimated") is True for call in billable),
        )
        usage_warnings = (
            "Provider usage unavailable",
            "Model price unavailable",
            "Token counts include deterministic estimates",
        )
        warnings = [
            warning
            for warning in state.get("warnings", [])
            if not warning.startswith(usage_warnings)
            and not warning.endswith("cached LLM response(s) excluded from live usage.")
        ]
        return {**state, **usage_summary([usage], warnings)}

    async def run(self, task: Task) -> None:
        started = self.time()
        remaining = self.settings.task_timeout_s - task.totals.duration_ms / 1000
        deadline = started + remaining

        def elapsed() -> float:
            return task.totals.duration_ms + (self.time() - started) * 1000

        closed = False
        meters: dict[str, Meter] = {}
        latest: State = {}
        previous_usage = Usage()

        def check() -> None:
            if closed or self.closing:
                raise asyncio.CancelledError
            if self.time() >= deadline:
                raise TimeoutError

        def progress(state: State) -> None:
            nonlocal latest
            check()
            latest = self.measured(state)
            self.tasks.progress(task.id, latest, elapsed())
            self.notify_budget(latest, elapsed())

        state: State
        retry_error: RetryExhausted | None = None
        try:
            root = TaskWorkspace(self.workspace / task.id, check)
            executor = make_tool_executor(
                self.settings,
                self.calls,
                self.tasks,
                self.tasks.clock,
                self.tasks.ids,
                workspace=root,
                approvals=self.approvals,
                fault=self.settings.fault_injection
                if self.settings.tools_mode == "fixture"
                else None,
            )
            supervisor = Supervisor(
                self.calls,
                self.settings.llm_provider,
                self.settings.llm_model,
                self.factory,
                max_subtasks=self.settings.max_subtasks,
            )
            loop = SpecialistLoop(self.settings, self.calls, self.factory, executor, root, check)
            snapshot = await self.saver.aget_tuple({"configurable": {"thread_id": task.id}})
            if snapshot is not None:
                latest = cast(State, snapshot.checkpoint["channel_values"])
                previous_usage = summarize(latest)["totals"]
                if latest.get("intents") and any(
                    channel == "__interrupt__" for _, channel, _ in snapshot.pending_writes or ()
                ):
                    ids = [Intent.model_validate(raw).id for raw in latest["intents"]]
                    resolved = {
                        r.id for r in self.approvals.find(task_id=task.id) if r.status == "resolved"
                    }
                    if not resolved.issuperset(ids):
                        self.pause(latest, elapsed())
                        return
                executor.restore(self.tasks.tool_events(task.id), self.tasks.clock.now())
            check()
            async with asyncio.timeout(remaining):
                state = await run_graph(
                    task.id,
                    task.goal,
                    self.settings,
                    supervisor,
                    loop,
                    self.saver,
                    progress,
                    meters,
                    read_decision=self.approvals.get,
                    resume=snapshot is not None,
                    memory=self.memory if task.use_memory else None,
                    user_id=task.user_id,
                    trace=TaskTrace(
                        self.tasks.trace, task.id, self.tasks.clock, self.tasks.ids, self.time
                    ),
                )
                check()
                if state.get("intents"):
                    self.pause(state, elapsed())
                    return
        except TimeoutError:
            state = {"error": "timeout"}
        except ReplayMiss:
            state = {"error": "replay_cache_miss"}
        except RetryExhausted as error:
            retry_error = error
            state = {"error": "execution_failed"}
        except asyncio.CancelledError:
            # Recovery owns persisted planning/running rows after a service shutdown.
            raise
        except Exception:
            state = {"error": "execution_failed"}
        finally:
            closed = True
        if "totals" not in state:
            usages = [previous_usage, *(meter.usage for meter in meters.values())]
            warnings = [
                w for result in latest.get("outcomes", {}).values() for w in result.warnings
            ]
            warnings.append("Execution stopped early; usage includes only observed responses.")
            state = {**latest, **usage_summary(usages, warnings), **state}
        state = self.measured({**state, "task_id": task.id})
        self.tasks.progress(
            task.id,
            state,
            elapsed(),
            final=True,
            queue_memory=self.memory is not None and task.use_memory,
        )
        self.notify_budget({**state, "task_id": task.id, "goal": task.goal}, elapsed())
        if (
            self.memory is not None
            and task.use_memory
            and not state.get("error")
            and not state.get("rejected")
        ):
            completed = self.tasks.get(task.id)
            if completed is not None:
                await self.write_memory(completed)
        if retry_error is not None:
            model = self.settings.llm_model
            diagnostic: dict[str, str | int | None] = {
                "stage": "execution" if "plan" in latest else "plan",
                "provider": self.settings.llm_provider,
                "model": model
                if model in ("gemini-3.5-flash-lite", "openai/gpt-oss-120b")
                else "custom",
                "reason": retry_error.reason,
                "attempts_made": retry_error.attempts_made,
                "last_http_status": retry_error.last_http_status,
            }
            # Either diagnostic sink can fail independently after the terminal commit.
            with suppress(Exception):
                logging.getLogger(__name__).error(
                    "provider_retry_exhausted task_id=%s %s",
                    task.id,
                    diagnostic,
                    extra={"task_id": task.id, "diagnostic": diagnostic},
                )
            with suppress(Exception):
                self.tasks.record_terminal_error(task.id, diagnostic)
