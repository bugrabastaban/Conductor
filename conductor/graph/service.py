"""Own the persistent queue and all graph workers for one API lifespan."""

import asyncio
import logging
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from conductor.agents.specialists import Meter, SpecialistLoop
from conductor.agents.supervisor import Supervisor
from conductor.config.settings import Settings
from conductor.db.approvals import Approvals
from conductor.db.tasks import Tasks
from conductor.graph.report import TaskWorkspace
from conductor.graph.state import State
from conductor.graph.workflow import run_graph, usage_summary
from conductor.llm.base import LLMProvider
from conductor.llm.live import LiveCalls, ReplayMiss, RetryExhausted
from conductor.schemas import Task, TaskCreate
from conductor.tools.builtins import make_tool_executor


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
    ) -> None:
        self.tasks, self.settings, self.calls, self.factory = tasks, settings, calls, factory
        self.approvals = Approvals(tasks, settings.max_subtasks)
        self.saver, self.workspace, self.time = saver, workspace, monotonic
        self.active: set[asyncio.Task[None]] = set()
        self.closing = False

    def start(self) -> None:
        self.tasks.recover()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.fill()

    def submit(self, body: TaskCreate) -> Task:
        task = self.tasks.create(body)
        self.fill()
        return task

    def fill(self) -> None:
        while not self.closing and len(self.active) < self.settings.max_concurrent_tasks:
            task = self.tasks.claim()
            if task is None:
                break
            worker = asyncio.create_task(self.run(task))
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

    async def run(self, task: Task) -> None:
        started = self.time()
        deadline = started + self.settings.task_timeout_s
        closed = False
        meters: dict[str, Meter] = {}
        latest: State = {}

        def check() -> None:
            if closed or self.closing:
                raise asyncio.CancelledError
            if self.time() >= deadline:
                raise TimeoutError

        def progress(state: State) -> None:
            nonlocal latest
            check()
            latest = state
            self.tasks.progress(task.id, state, (self.time() - started) * 1000)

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
            async with asyncio.timeout(self.settings.task_timeout_s):
                state = await run_graph(
                    task.id,
                    task.goal,
                    self.settings,
                    supervisor,
                    loop,
                    self.saver,
                    progress,
                    meters,
                )
                check()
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
            usages = [meter.usage for meter in meters.values()]
            warnings = [
                w for result in latest.get("outcomes", {}).values() for w in result.warnings
            ]
            warnings.append("Execution stopped early; usage includes only observed responses.")
            state = {**latest, **usage_summary(usages, warnings), **state}
        self.tasks.progress(task.id, state, (self.time() - started) * 1000, final=True)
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
