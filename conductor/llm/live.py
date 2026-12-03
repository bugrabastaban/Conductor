"""Shared quota, retry, and replay policy for outbound calls."""

import asyncio
import hashlib
import json
import math
import os
import random
import tempfile
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal, Protocol, TypeVar

from pydantic import ValidationError

from conductor.llm.base import (
    CallResult,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderError,
    StructuredOutputError,
)
from conductor.schemas import TraceType
from conductor.trace.context import CURRENT_NODE
from conductor.trace.cost import charge


class ReplayMiss(LookupError):
    pass


class AttemptReservation(Protocol):
    def finish(self, result: CallResult | None, error: BaseException | None) -> None: ...


class AttemptAdmission(Protocol):
    def reserve(
        self, provider: str, identity: Mapping[str, object], now: float, *, request_key: str
    ) -> AttemptReservation | float: ...


class RetryExhausted(RuntimeError):
    def __init__(
        self,
        reason: Literal["attempt_limit", "wait_budget"],
        attempts_made: int,
        last_http_status: int | None,
    ) -> None:
        self.reason = reason
        self.attempts_made = attempts_made
        self.last_http_status = last_http_status
        # LangGraph stores repr(exception) in the pending error write.
        super().__init__(reason, attempts_made, last_http_status)


Result = TypeVar("Result", bound=CallResult)


def _identity(request: LLMRequest) -> dict[str, object]:
    identity = request.model_dump(mode="json")
    if request.response_schema is not None:
        identity["response_schema"] = request.response_schema.model_json_schema()
    return identity


def _digest(provider: str, identity: Mapping[str, object]) -> str:
    canonical = json.dumps(
        {**identity, "provider": provider}, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def cache_key(provider: str, request: LLMRequest) -> str:
    return _digest(provider, _identity(request))


def _store(path: Path, result: CallResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        staging.write_text(result.model_dump_json(), encoding="utf-8")
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


class LiveCalls:
    """Share one instance across all runs on the backend event loop."""

    def __init__(
        self,
        cache_dir: Path,
        rpm: Mapping[str, int],
        *,
        mode: Literal["live", "replay"] = "live",
        max_attempts: int = 4,
        max_wait: float = 120,
        monotonic: Callable[[], float] = time.monotonic,
        wall_time: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
        admission: AttemptAdmission | None = None,
    ) -> None:
        if mode not in ("live", "replay"):
            raise ValueError("Unknown call mode")
        if max_attempts < 1 or not math.isfinite(max_wait) or max_wait < 0:
            raise ValueError("Invalid retry limits")
        if any(limit < 1 for limit in rpm.values()):
            raise ValueError("RPM must be positive")
        self.cache_dir = cache_dir
        self.rpm = dict(rpm)
        self.mode = mode
        self.max_attempts = max_attempts
        self.max_wait = max_wait
        self.clock = monotonic
        self.wall_time = wall_time
        self.sleep = sleep
        self.jitter = jitter
        self.admission = admission
        self._attempts: dict[str, deque[float]] = {}

    def _retry_delay(self, error: ProviderError, attempt: int) -> float:
        hint = error.retry_after or ""
        try:
            seconds = float(hint)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(hint).timestamp() - self.wall_time()
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        return max(float(1 << min(attempt, 6)) + self.jitter(), seconds)

    async def _wait(
        self, delay: float, remaining: float, attempts: int, last_status: int | None
    ) -> float:
        if delay > remaining:
            raise RetryExhausted("wait_budget", attempts, last_status) from None
        started = self.clock()
        await self.sleep(delay)
        spent = max(delay, self.clock() - started)
        if spent > remaining:
            raise RetryExhausted("wait_budget", attempts, last_status) from None
        return remaining - spent

    async def _acquire(
        self,
        provider: str,
        identity: Mapping[str, object],
        remaining: float,
        attempts: int,
        last_status: int | None,
        *,
        request_key: str,
    ) -> tuple[float, AttemptReservation | None]:
        if provider not in self.rpm:
            raise ValueError("No RPM limit configured for provider")
        history = self._attempts.setdefault(provider, deque())
        while True:
            now = self.clock()
            while history and history[0] <= now - 60:
                history.popleft()
            if len(history) < self.rpm[provider]:
                reservation = (
                    self.admission.reserve(provider, identity, now, request_key=request_key)
                    if self.admission
                    else None
                )
                if isinstance(reservation, float):
                    remaining = await self._wait(reservation, remaining, attempts, last_status)
                    continue
                # Atomic between awaits on the shared event loop.
                history.append(now)
                return remaining, reservation
            remaining = await self._wait(history[0] + 60 - now, remaining, attempts, last_status)

    async def generate(
        self,
        provider: str,
        request: LLMRequest,
        factory: Callable[[], LLMProvider],
        *,
        protect: Callable[[LLMResponse], LLMResponse] | None = None,
        prompt_preview: str | None = None,
    ) -> LLMResponse:
        async def invoke() -> LLMResponse:
            return await factory().generate(request)

        original_text: str | None = None

        def validate(response: LLMResponse) -> LLMResponse:
            nonlocal original_text
            response.validated(request)
            if protect is None:
                return response
            original_text = response.text
            return protect(response)

        identity = _identity(request)
        node = CURRENT_NODE.get()
        if node is None:
            return await self.call(
                provider,
                identity,
                invoke,
                LLMResponse,
                validate=validate,
            )
        request_key = _digest(provider, identity)
        key = f"llm:{node.next_call()}:{request_key}"
        prompt = json.dumps(
            {"messages": identity["messages"], "tools": identity["tools"]}, ensure_ascii=False
        )
        trace_input = {"messages": identity["messages"], "tools": identity["tools"]}
        if prompt_preview is not None:
            # Preserve the actual user message at the front of the bounded trace preview.
            trace_input = {"planner_user_message": prompt_preview, **trace_input}
        started = self.clock()

        def observe(result: LLMResponse) -> None:
            output = {
                "text": result.text,
                "tool_calls": [entry.model_dump(mode="json") for entry in result.tool_calls],
            }
            costs = charge(
                request.model,
                result.tokens_in,
                result.tokens_out,
                prompt=prompt,
                response=original_text
                if original_text is not None
                else result.text or json.dumps(output["tool_calls"]),
                cached=result.cached,
            )
            record = node.emit(
                TraceType.LLM_CALL,
                "generate",
                key,
                billable=not result.cached,
                input=trace_input,
                output=output,
                latency_ms=0 if result.cached else result.latency_ms,
                tokens_in=costs.tokens_in,
                tokens_out=costs.tokens_out,
                cost_usd=costs.cost_usd,
                meta={
                    "model": request.model,
                    "provider": provider,
                    "cached": result.cached,
                    "billable": not result.cached,
                    "tokens_estimated": costs.estimated,
                    "usage_incomplete": costs.incomplete,
                    "unknown_model": costs.unknown_model,
                },
            )
            if costs.unknown_model:
                node.emit(
                    TraceType.ERROR,
                    "unpriced_model",
                    f"{key}:unpriced:{record}",
                    status="warning",
                    meta={"model": request.model, "provider": provider},
                )

        def record_http_failure(attempt: int, error: ProviderError, latency: int) -> None:
            node.emit(
                TraceType.LLM_CALL,
                "provider_attempt_failed",
                f"{key}:http:{attempt}",
                billable=True,
                status="error",
                latency_ms=latency,
                meta={
                    "model": request.model,
                    "provider": provider,
                    "http_status": error.status,
                    "provider_attempt": attempt,
                    "billable": False,
                    **error.diagnostic(request_key),
                },
            )

        try:
            return await self.call(
                provider,
                identity,
                invoke,
                LLMResponse,
                validate=validate,
                observe=observe,
                on_http_error=record_http_failure,
            )
        except StructuredOutputError as error:
            usage = error.usage
            cached = bool(usage and usage.cached)
            costs = charge(
                request.model,
                usage.tokens_in if usage else None,
                usage.tokens_out if usage else None,
                prompt=prompt if usage else None,
                response=error.received,
                cached=cached,
            )
            record = node.emit(
                TraceType.LLM_CALL,
                "invalid_structured_output",
                key,
                billable=usage is not None and not cached,
                status="error",
                input=trace_input,
                output={
                    "text": error.received if protect is None else None,
                    "code": "invalid_structured_output",
                },
                latency_ms=0 if cached else max(0, (self.clock() - started) * 1000),
                tokens_in=costs.tokens_in,
                tokens_out=costs.tokens_out,
                cost_usd=costs.cost_usd,
                meta={
                    "model": request.model,
                    "provider": provider,
                    "cached": cached,
                    "billable": usage is not None and not cached,
                    "tokens_estimated": costs.estimated,
                    "usage_incomplete": costs.incomplete,
                    "unknown_model": costs.unknown_model and usage is not None,
                },
            )
            if costs.unknown_model and usage is not None:
                node.emit(
                    TraceType.ERROR,
                    "unpriced_model",
                    f"{key}:unpriced:{record}",
                    status="warning",
                    meta={"model": request.model, "provider": provider},
                )
            raise
        except Exception as error:
            reason = (
                "replay_cache_miss"
                if isinstance(error, ReplayMiss)
                else "llm_retry_exhausted"
                if isinstance(error, RetryExhausted)
                else "llm_call_failed"
            )
            node.emit(
                TraceType.ERROR,
                reason,
                f"{key}:error",
                status="error",
                meta={"provider": provider, "model": request.model},
            )
            raise

    async def call(
        self,
        provider: str,
        identity: Mapping[str, object],
        invoke: Callable[[], Awaitable[Result]],
        result_type: type[Result],
        *,
        validate: Callable[[Result], Result] | None = None,
        observe: Callable[[Result], None] | None = None,
        on_http_error: Callable[[int, ProviderError, int], None] | None = None,
    ) -> Result:
        """Invoke a lazy, single-attempt LLM or search callback on a live cache miss."""
        request_key = _digest(provider, identity)
        path = self.cache_dir / (request_key + ".json")
        try:
            cached = path.read_bytes()
        except FileNotFoundError:
            if self.mode == "replay":
                raise ReplayMiss(f"No cached response for {path.stem}") from None
        else:
            try:
                hit = result_type.model_validate_json(cached)
            except ValidationError:
                raise ValueError("Invalid provider cache entry") from None
            hit = hit.model_copy(update={"cached": True})
            if validate is not None:
                hit = validate(hit)
            if observe is not None:
                observe(hit)
            return hit

        remaining = self.max_wait
        last_status = None
        for attempt in range(self.max_attempts):
            remaining, reservation = await self._acquire(
                provider, identity, remaining, attempt, last_status, request_key=request_key
            )
            start = self.clock()
            try:
                raw: Result | None = None
                try:
                    raw = await invoke()
                    response = validate(raw) if validate is not None else raw
                except BaseException as failure:
                    if reservation is not None:
                        reservation.finish(raw, failure)
                    raise
                else:
                    if reservation is not None:
                        reservation.finish(raw, None)
            except ProviderError as exc:
                if on_http_error is not None:
                    on_http_error(attempt + 1, exc, round(max(0, self.clock() - start) * 1000))
                if exc.status != 429 and not 500 <= exc.status < 600:
                    raise
                last_status = int(exc.status)
                if attempt + 1 >= self.max_attempts:
                    raise RetryExhausted("attempt_limit", attempt + 1, last_status) from None
                remaining = await self._wait(
                    self._retry_delay(exc, attempt), remaining, attempt + 1, last_status
                )
                continue
            result = response.model_copy(
                update={"latency_ms": round((self.clock() - start) * 1000), "cached": False}
            )
            if observe is not None:
                observe(result)
            _store(path, result)
            return result
        raise AssertionError("Unreachable attempt count")
