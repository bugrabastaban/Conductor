"""Validate, authorize, meter, execute, and trace a tool invocation."""

import asyncio
import time
from collections import defaultdict, deque
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from pydantic import BaseModel, JsonValue, ValidationError

from conductor.graph.requirements import step_requirements
from conductor.runtime import Clock, IdGenerator
from conductor.schemas import FaultInjection, Plan, Specialist, TraceEvent, TraceStatus, TraceType
from conductor.tools.approval import (
    ApprovalKey,
    ApprovalRequired,
    ApprovalSource,
    approved_call,
    arguments_hash,
    plan_declares_tool,
)
from conductor.tools.delivery import simulated_artifact
from conductor.tools.registry import Execution, Registration, ToolRegistry
from conductor.tools.schemas import SendEmailInput, SendEmailOutput, ToolError, ToolFailure
from conductor.tools.workspace import Workspace
from conductor.trace.context import CURRENT_NODE
from conductor.trace.recorder import TraceRecorder
from conductor.trace.redaction import safe_trace


@dataclass(frozen=True)
class Invocation:
    task_id: str
    subtask_id: str
    specialist: Specialist
    attempt: int = 1
    parent_id: str | None = None
    fault: FaultInjection | None = None
    run_index: int = 0
    prompt_version: str = "v1"
    occurrence: str | None = None
    approval_id: str | None = None


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        recorder: TraceRecorder,
        clock: Clock,
        ids: IdGenerator,
        *,
        outbox: Workspace | None = None,
        approvals: ApprovalSource | None = None,
        max_calls: int = 6,
        monotonic: Callable[[], float] = time.monotonic,
        timeout: Callable[[float], AbstractAsyncContextManager[object]] = asyncio.timeout,
        fault: FaultInjection | None = None,
        secrets: Sequence[str] = (),
    ) -> None:
        if max_calls < 1:
            raise ValueError("The tool call cap must be positive")
        self.registry = registry
        self._recorder = recorder
        self._clock = clock
        self._ids = ids
        self._outbox = outbox
        self._approvals = approvals
        self._max_calls = max_calls
        self._time = monotonic
        self._timeout = timeout
        self._fault = fault
        self._secrets = tuple(secret for secret in secrets if secret)
        self._windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._attempts: dict[tuple[str, str, int], int] = defaultdict(int)
        self._faults_used: set[tuple[str, str, str]] = set()
        self._published: set[str] = set()
        self._sequence: dict[str, int] = defaultdict(int)
        self._plans: dict[str, Plan] = {}

    def bind_validated_plan(self, task_id: str, plan: Plan) -> None:
        self._plans[task_id] = plan.model_copy(deep=True)

    def sensitive_eligible(self, task_id: str, subtask_id: str, tool: str) -> bool:
        return plan_declares_tool(self._plans.get(task_id), subtask_id, tool)

    def confirms_delivery(self, key: ApprovalKey, output: SendEmailOutput) -> bool:
        if not key.approval_id or key.approval_id not in self._published:
            return False
        identifier = sha256(key.approval_id.encode()).hexdigest()
        return (
            output.id == identifier
            and output.path == f"outbox/{identifier}.json"
            and output.simulated
            and key.tool == "send_email"
            and approved_call(self._approvals, key, SendEmailInput) == key.approval_id
        )

    def restore(self, events: Sequence[TraceEvent], now: datetime) -> None:
        for event in events:
            approval = event.meta.get("approval_id")
            if event.name == "send_email" and event.status == "ok" and isinstance(approval, str):
                self._published.add(approval)
            if event.meta.get("charged"):
                sub = event.meta["subtask_id"]
                attempt = event.meta["attempt"]
                if isinstance(sub, str) and isinstance(attempt, int):
                    self._attempts[(event.task_id, sub, attempt)] += 1
                age = max(0.0, (now - event.ts).total_seconds())
                if age < 60:
                    self._windows[event.task_id, event.name].append(self._time() - age)
            mode = event.meta.get("fault_mode")
            if isinstance(mode, str):
                self._faults_used.add((event.task_id, event.name, mode))

    def _charge(self, context: Invocation, entry: Registration) -> None:
        attempt = (context.task_id, context.subtask_id, context.attempt)
        if self._attempts[attempt] >= self._max_calls:
            raise ToolFailure("tool_call_limit", "Subtask attempt has used its tool call budget.")
        history = self._windows[context.task_id, entry.metadata.name]
        now = self._time()
        while history and history[0] <= now - 60:
            history.popleft()
        if len(history) >= entry.metadata.rate_limit:
            raise ToolFailure(
                "rate_limit", "Task has reached this tool's rate limit.", retryable=True
            )
        history.append(now)
        self._attempts[attempt] += 1

    async def _run(
        self, context: Invocation, entry: Registration, arguments: BaseModel, execution: Execution
    ) -> BaseModel:
        fault = context.fault or self._fault
        if fault is not None and fault.tool == entry.metadata.name:
            key = (context.task_id, fault.tool, fault.mode)
            if fault.mode == "empty_result":
                if entry.empty is None:
                    raise ToolFailure("empty_result", "Tool has no empty result.", retryable=True)
                return entry.empty(arguments)
            if fault.mode == "error_always" or key not in self._faults_used:
                self._faults_used.add(key)
                if fault.mode == "timeout_once":
                    raise TimeoutError
                raise ToolFailure("injected_error", "Injected tool failure.", retryable=True)
        return await entry.handler(arguments, execution)

    async def invoke(
        self,
        context: Invocation,
        name: str,
        arguments: JsonValue,
        *,
        within_loop_budget: bool = True,
        observe: Callable[[TraceEvent], None] | None = None,
        previously_gated: bool = False,
        argument_error: ToolError | None = None,
        draft_matches: Callable[[], bool] | None = None,
    ) -> BaseModel:
        started = self._time()
        entry = self.registry._get(name)
        status = TraceStatus.ERROR
        output: JsonValue = None
        approval_id = None
        error: ToolError | None = None
        charged = False
        try:
            if not within_loop_budget:
                raise ToolFailure(
                    "tool_call_limit", "Subtask attempt has used its tool call budget."
                )
            if entry is None:
                raise ToolFailure("unknown_tool", "Tool is not registered.")
            metadata = entry.metadata
            if context.specialist not in metadata.allowed_specialists:
                raise ToolFailure("forbidden_tool", "Specialist is not allowed to call this tool.")
            if metadata.sensitive and not self.sensitive_eligible(
                context.task_id, context.subtask_id, name
            ):
                raise ToolFailure(
                    "sensitive_action_out_of_scope",
                    "This subtask is not assigned this sensitive action. Finish the assigned work without it.",
                )
            if argument_error is not None:
                raise ToolFailure("invalid_input", argument_error.message)
            try:
                validated = metadata.input_schema.model_validate(arguments)
            except ValidationError:
                raise ToolFailure(
                    "invalid_input", "Arguments failed tool schema validation."
                ) from None

            def check_deadline() -> None:
                if self._time() >= started + metadata.timeout_s:
                    raise TimeoutError

            combined = False

            def check_prerequisite() -> None:
                check_deadline()
                if combined and (draft_matches is None or not draft_matches()):
                    raise ToolFailure(
                        "report_not_ready",
                        "Write the required report to report.md in this attempt, then submit a fresh email proposal.",
                        retryable=True,
                    )

            if metadata.sensitive:
                if previously_gated:
                    raise ToolFailure(
                        "action_blocked", "Sensitive action already gated for this subtask."
                    )
                key = ApprovalKey(
                    context.task_id,
                    context.subtask_id,
                    name,
                    arguments_hash(validated),
                    context.occurrence,
                    context.approval_id,
                )
                approval_id = approved_call(self._approvals, key, metadata.input_schema)
                plan = self._plans[context.task_id]
                step = next(step for step in plan.subtasks if step.id == context.subtask_id)
                requirements = step_requirements(plan, step)
                combined = name == "send_email" and (
                    draft_matches is not None or requirements.report and requirements.delivery
                )
                if approval_id is None:
                    check_prerequisite()
                    raise ApprovalRequired(key, validated.model_dump(mode="json"))
                if combined:
                    # Recovery may acknowledge an already published exact call, even if
                    # its draft has since disappeared. This path never creates a file.
                    if self._outbox is None or not isinstance(validated, SendEmailInput):
                        raise ToolFailure("outbox_unavailable", "Cannot verify delivery storage.")
                    receipt, content = simulated_artifact(approval_id, validated)
                    try:
                        existing = self._outbox.read(receipt.path, check_deadline)
                    except ToolFailure as failure:
                        if failure.result.error != "file_not_found":
                            raise
                        if approval_id in self._published:
                            raise ToolFailure(
                                "outbox_missing", "Recorded delivery artifact is missing."
                            ) from None
                    else:
                        if existing != content:
                            raise ToolFailure(
                                "outbox_conflict",
                                "Existing simulated artifact differs from the approved content.",
                            )
                        # Restore the original handler charge if its success row was lost.
                        if approval_id not in self._published:
                            self._attempts[
                                (context.task_id, context.subtask_id, context.attempt)
                            ] += 1
                            self._windows[context.task_id, name].append(self._time())
                            charged = True
                        output = receipt.model_dump(mode="json")
                        status = TraceStatus.OK
                        return receipt
                    check_prerequisite()
            if approval_id not in self._published:
                self._charge(context, entry)
                charged = True
            deadline = started + metadata.timeout_s

            check_deadline()
            async with self._timeout(max(0, deadline - self._time())):
                result = await self._run(
                    context,
                    entry,
                    validated,
                    Execution(
                        approval_id,
                        check_prerequisite if combined else check_deadline,
                        context.run_index,
                    ),
                )
                result = metadata.output_schema.model_validate(result.model_dump())
            output = result.model_dump(mode="json")
            status = TraceStatus.OK
            return result
        except ApprovalRequired:
            status = TraceStatus.ESCALATED
            output = {"trigger": "sensitive_tool"}
            raise
        except asyncio.CancelledError:
            output = {"error": "cancelled"}
            raise
        except TimeoutError:
            error = ToolError(error="timeout", message="Tool timed out.", retryable=True)
        except ToolFailure as failure:
            error = failure.result
        except Exception:
            error = ToolError(error="tool_error", message="Tool could not complete its operation.")
        finally:
            if error is not None:
                output = error.model_dump(mode="json")
            self._sequence[context.task_id] += 1
            # Outbox reads may contain an email body inside the serialized artifact.
            path = arguments.get("path") if isinstance(arguments, dict) else None
            if name == "read_file" and isinstance(path, str):
                parts = path.replace("\\", "/").casefold().split("/")
                first = next((part for part in parts if part not in ("", ".")), "")
                if first == "outbox" and status == TraceStatus.OK:
                    output = {"content": "[redacted outbox content]"}
            meta: dict[str, JsonValue] = {
                "subtask_id": context.subtask_id,
                "attempt": context.attempt,
                "charged": charged,
            }
            node = CURRENT_NODE.get()
            parent_id = context.parent_id
            if node is not None and node.task.task_id == context.task_id:
                parent_id = node.parent
                if context.occurrence is not None:
                    meta["operation"] = f"{node.operation}:tool:{context.occurrence}:{status}"
            fault = context.fault or self._fault
            if (
                error
                and fault
                and fault.tool == name
                and (
                    error.error == "injected_error"
                    or error.error == "timeout"
                    and fault.mode == "timeout_once"
                )
            ):
                meta["fault_mode"] = fault.mode
            if approval_id is not None:
                meta["approval_id"] = approval_id
            event = TraceEvent(
                id=self._ids.new_id(),
                task_id=context.task_id,
                parent_id=parent_id,
                seq=self._sequence[context.task_id],
                ts=self._clock.now(),
                type=TraceType.TOOL_CALL,
                agent=context.specialist,
                prompt_version=context.prompt_version,
                name=name if entry is not None else "unknown_tool",
                status=status,
                input=safe_trace(arguments, self._secrets),
                output=safe_trace(output, self._secrets),
                latency_ms=max(0, (self._time() - started) * 1000),
                tokens_in=0,
                tokens_out=0,
                cost_usd=0,
                meta=meta,
            )
            self._recorder.record(event)
            if name == "send_email" and status == TraceStatus.OK and approval_id:
                self._published.add(approval_id)
            if observe is not None:
                observe(event)
        assert error is not None
        return error
