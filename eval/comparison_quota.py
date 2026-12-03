"""Supervised, evaluation-only admission on shared provider attempts."""

import asyncio
import json
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from conductor.llm.base import CallResult, ProviderError, StructuredOutputError, TokenUsage


class QuotaStopped(RuntimeError):
    pass


def estimate_reservation(identity: Mapping[str, object]) -> int:
    # Include structured schemas and tools. This is a sizing heuristic.
    size = len(json.dumps(dict(identity), ensure_ascii=False).encode("utf-8"))
    return (size + 2) // 3 + 1024


@dataclass(frozen=True)
class Reservation:
    quota: "WindowQuota"
    provider: str
    number: int
    tokens: int
    request_key: str

    def finish(self, result: CallResult | None, error: BaseException | None) -> None:
        self.quota.settle(self, result, error)


class WindowQuota:
    def __init__(
        self,
        requests: Mapping[str, int],
        minute_tokens: Mapping[str, int],
        window_tokens: Mapping[str, int],
        *,
        clock: Callable[[], float],
        record: Callable[[dict[str, Any]], None],
        estimate: Callable[[Mapping[str, object]], int] = estimate_reservation,
    ) -> None:
        self.requests = dict(requests)
        self.minute_tokens = dict(minute_tokens)
        self.window_tokens = dict(window_tokens)
        self.clock = clock
        self.record = record
        self.estimate = estimate
        self.started = clock()
        self.attempts: Counter[str] = Counter()
        self.responses: Counter[str] = Counter()
        self.unknown_usage: Counter[str] = Counter()
        self.input_tokens: Counter[str] = Counter()
        self.output_tokens: Counter[str] = Counter()
        self.charged: Counter[str] = Counter()
        self.held: Counter[str] = Counter()
        self.waits: Counter[str] = Counter()
        self.errors: Counter[str] = Counter()
        self.retryable_streak: Counter[str] = Counter()
        self.recent: dict[str, deque[tuple[float, int]]] = defaultdict(deque)
        self.stopped: str | None = None

    def emit(self, event: dict[str, Any]) -> None:
        self.record({**event, "elapsed_s": round(self.clock() - self.started, 6)})

    def stop(self, reason: str) -> None:
        if self.stopped is None:
            self.stopped = reason
            self.emit({"event": "stop", "reason": reason})

    def refuse(self, reason: str) -> None:
        self.stop(reason)
        raise QuotaStopped(self.stopped)

    def reserve(
        self, provider: str, identity: Mapping[str, object], now: float, *, request_key: str
    ) -> Reservation | float:
        if self.stopped is not None:
            raise QuotaStopped(self.stopped)
        if self.attempts[provider] >= self.requests.get(provider, 0):
            self.refuse(f"{provider}_window_request_limit")
        tokens = self.estimate(identity)
        day = self.window_tokens.get(provider)
        if day is not None and self.charged[provider] + self.held[provider] + tokens > day:
            self.refuse(f"{provider}_window_token_limit")
        minute = self.minute_tokens.get(provider)
        if minute is not None:
            if tokens > minute:
                self.refuse(f"{provider}_request_exceeds_minute_allowance")
            recent = self.recent[provider]
            while recent and recent[0][0] <= now - 60:
                recent.popleft()
            if self.held[provider] + sum(charge for _, charge in recent) + tokens > minute:
                self.waits[provider] += 1
                # In-flight work can release its reservation before the next expiry.
                if self.held[provider]:
                    return 1.0
                return max(0.001, recent[0][0] + 60 - now)
        self.attempts[provider] += 1
        self.held[provider] += tokens
        number = self.attempts[provider]
        self.emit(
            {"event": "attempt", "provider": provider, "number": number, "reserved_tokens": tokens}
        )
        return Reservation(self, provider, number, tokens, request_key)

    def settle(
        self, reservation: Reservation, result: CallResult | None, error: BaseException | None
    ) -> None:
        provider, tokens = reservation.provider, reservation.tokens
        self.held[provider] -= tokens
        usage = result if isinstance(result, TokenUsage) else None
        if isinstance(error, StructuredOutputError) and usage is None:
            usage = error.usage
        incoming = usage.tokens_in if usage is not None else None
        outgoing = usage.tokens_out if usage is not None else None
        charge = tokens
        if incoming is not None and outgoing is not None:
            charge = incoming + outgoing
        else:
            self.unknown_usage[provider] += 1
        self.input_tokens[provider] += incoming if incoming is not None else 0
        self.output_tokens[provider] += outgoing if outgoing is not None else 0
        self.charged[provider] += max(charge, (incoming or 0) + (outgoing or 0))
        if provider in self.minute_tokens:
            self.recent[provider].append(
                (self.clock(), max(charge, (incoming or 0) + (outgoing or 0)))
            )

        status = error.status if isinstance(error, ProviderError) else None
        if error is None:
            outcome = "response"
            self.responses[provider] += 1
        elif isinstance(error, StructuredOutputError):
            outcome = "invalid_structured_output"
        elif status is not None:
            outcome = "http_error"
        elif isinstance(error, asyncio.CancelledError):
            outcome = "cancelled"
        else:
            outcome = "transport_or_request_error"
        diagnostic = (
            error.diagnostic(reservation.request_key) if isinstance(error, ProviderError) else {}
        )
        self.emit(
            {
                "event": "settled",
                "provider": provider,
                "number": reservation.number,
                "outcome": outcome,
                "http_status": status,
                "tokens_in": incoming,
                "tokens_out": outgoing,
                "budget_charge": max(charge, (incoming or 0) + (outgoing or 0)),
                **diagnostic,
            }
        )

        if error is not None:
            self.errors[outcome] += 1
        if status == 429 or (status is not None and 500 <= status < 600):
            self.retryable_streak[provider] += 1
            if self.retryable_streak[provider] >= 4:
                self.stop(f"{provider}_persistent_http_error")
        else:
            self.retryable_streak[provider] = 0
            if outcome in ("http_error", "transport_or_request_error", "cancelled"):
                self.stop(f"{provider}_{outcome}")
            if outcome in ("response", "invalid_structured_output") and (
                incoming is None or outgoing is None
            ):
                self.stop(f"{provider}_missing_usage")
        if charge > tokens and (provider in self.minute_tokens or provider in self.window_tokens):
            self.stop(f"{provider}_token_reservation_underestimated")

    def summary(self) -> dict[str, Any]:
        return {
            "attempts": dict(self.attempts),
            "successful_responses": dict(self.responses),
            "observed_input_tokens": dict(self.input_tokens),
            "observed_output_tokens": dict(self.output_tokens),
            "attempts_with_unknown_usage": dict(self.unknown_usage),
            "charged_budget_tokens": dict(self.charged),
            "in_flight_reserved_tokens": dict(self.held),
            "token_waits": dict(self.waits),
            "errors": dict(self.errors),
            "stop_reason": self.stopped,
        }
