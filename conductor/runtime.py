"""Injectable sources of time and identifiers."""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4


class Clock(Protocol):
    def now(self) -> datetime: ...


class RealClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    def __init__(self, instant: datetime) -> None:
        if instant.utcoffset() is None:
            raise ValueError("Fixed time must include a time zone")
        self._instant = instant.astimezone(UTC)

    def now(self) -> datetime:
        return self._instant


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class RealIdGenerator:
    def new_id(self) -> str:
        return str(uuid4())


class FixedIdGenerator:
    def __init__(self, ids: Iterable[str]) -> None:
        self._ids = iter(ids)

    def new_id(self) -> str:
        try:
            return next(self._ids)
        except StopIteration as error:
            raise RuntimeError("No fixed identifiers remain") from error
