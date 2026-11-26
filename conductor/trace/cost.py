"""Notional model pricing with an explicit fallback for missing counts."""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import TypedDict, cast


class Price(TypedDict):
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal


PRICING = cast(
    dict[str, Price],
    json.loads(
        (Path(__file__).parents[1] / "config" / "pricing.json").read_text(encoding="utf-8"),
        parse_float=Decimal,
        parse_int=Decimal,
    ),
)


@dataclass(frozen=True)
class Charge:
    tokens_in: int
    tokens_out: int
    cost_usd: float
    estimated: bool
    incomplete: bool
    unknown_model: bool


def estimate(text: str | None) -> int | None:
    if text is None:
        return None
    return (len(text.encode("utf-8", errors="replace")) + 3) // 4


def charge(
    model: str,
    tokens_in: int | None,
    tokens_out: int | None,
    *,
    prompt: str | None = None,
    response: str | None = None,
    cached: bool = False,
) -> Charge:
    if cached:
        return Charge(0, 0, 0.0, False, False, False)
    incoming = tokens_in if tokens_in is not None else estimate(prompt)
    outgoing = tokens_out if tokens_out is not None else estimate(response)
    estimated = (tokens_in is None and incoming is not None) or (
        tokens_out is None and outgoing is not None
    )
    price = PRICING.get(model)
    cost = (
        float(
            (
                (incoming or 0) * price["input_usd_per_million"]
                + (outgoing or 0) * price["output_usd_per_million"]
            )
            / 1_000_000
        )
        if price
        else 0.0
    )
    return Charge(
        incoming or 0,
        outgoing or 0,
        cost,
        estimated,
        incoming is None or outgoing is None,
        price is None,
    )
