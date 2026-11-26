"""Read-only task cohort analytics."""

from asyncio import to_thread
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from conductor.api.tasks import Service
from conductor.trace.analytics import AnalyticsSummary, summary

router = APIRouter()


@router.get("/analytics/summary")
async def analytics(
    runner: Service,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
) -> AnalyticsSummary:
    if any(bound is not None and bound.utcoffset() is None for bound in (start, end)):
        raise HTTPException(422, "Analytics bounds require a time zone")
    if start is not None and end is not None and start >= end:
        raise HTTPException(422, "Expected from before to")
    return await to_thread(
        summary,
        runner.tasks.trace,
        start.astimezone(UTC) if start else None,
        end.astimezone(UTC) if end else None,
    )
