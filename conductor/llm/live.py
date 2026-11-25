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
from typing import Literal, TypeVar

from pydantic import ValidationError

from conductor.llm.base import CallResult, LLMProvider, LLMRequest, LLMResponse, ProviderError


class ReplayMiss(LookupError):
    pass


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
        self, provider: str, remaining: float, attempts: int, last_status: int | None
    ) -> float:
        if provider not in self.rpm:
            raise ValueError("No RPM limit configured for provider")
        history = self._attempts.setdefault(provider, deque())
        while True:
            now = self.clock()
            while history and history[0] <= now - 60:
                history.popleft()
            if len(history) < self.rpm[provider]:
                # Atomic between awaits on the shared event loop.
                history.append(now)
                return remaining
            remaining = await self._wait(history[0] + 60 - now, remaining, attempts, last_status)

    async def generate(
        self, provider: str, request: LLMRequest, factory: Callable[[], LLMProvider]
    ) -> LLMResponse:
        async def invoke() -> LLMResponse:
            return await factory().generate(request)

        return await self.call(
            provider,
            _identity(request),
            invoke,
            LLMResponse,
            validate=lambda response: response.validated(request),
        )

    async def call(
        self,
        provider: str,
        identity: Mapping[str, object],
        invoke: Callable[[], Awaitable[Result]],
        result_type: type[Result],
        *,
        validate: Callable[[Result], Result] | None = None,
    ) -> Result:
        """Invoke a lazy, single-attempt LLM or search callback on a live cache miss."""
        path = self.cache_dir / (_digest(provider, identity) + ".json")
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
            if validate is not None:
                hit = validate(hit)
            return hit.model_copy(update={"cached": True})

        remaining = self.max_wait
        last_status = None
        for attempt in range(self.max_attempts):
            remaining = await self._acquire(provider, remaining, attempt, last_status)
            start = self.clock()
            try:
                response = await invoke()
                if validate is not None:
                    response = validate(response)
            except ProviderError as exc:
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
            _store(path, result)
            return result
        raise AssertionError("Unreachable attempt count")
