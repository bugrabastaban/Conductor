"""Trace reads and SSE over committed database cursors."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from conductor.api.tasks import Service
from conductor.graph.service import TaskService
from conductor.trace.read import TraceTree, committed, historic, is_terminal, tree

router = APIRouter()
LastEvent = Annotated[str | None, Header(alias="Last-Event-ID")]


def parse_cursor(value: str | None, task_id: str | None) -> tuple[str, int, int]:
    if value is None or value == "":
        return ("h" if task_id is not None else "e", 0, 0)
    match = re.fullmatch(r"e:(\d{1,10})", value, flags=re.ASCII)
    if match:
        return "e", int(match[1]), 0
    match = re.fullmatch(r"h:(\d{1,10}):([01])", value, flags=re.ASCII)
    if match and task_id is not None:
        return "h", int(match[1]), int(match[2])
    raise HTTPException(422, "Invalid Last-Event-ID")


async def frames(
    runner: TaskService,
    task_id: str | None,
    cursor: tuple[str, int, int],
    disconnected: Callable[[], Awaitable[bool]],
    *,
    wait: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AsyncIterator[str]:
    phase, position, part = cursor
    recorder = runner.tasks.trace
    idle = 0
    while not await disconnected():
        if phase == "h" and task_id is not None:
            old = await asyncio.to_thread(historic, recorder, task_id, position, part)
            if old:
                for item in old:
                    if await disconnected():
                        return
                    _, position, part = parse_cursor(item.cursor, task_id)
                    yield f"id: {item.cursor}\nevent: {item.kind}\ndata: {json.dumps(item.data)}\n\n"
                continue
            phase, position = "e", 0
        # Sample terminal state before the last page. A finished worker can
        # still have a terminal diagnostic to commit after the status update.
        at_end = (
            task_id is not None
            and not any(job.get_name() == task_id for job in runner.active)
            and await asyncio.to_thread(is_terminal, recorder, task_id)
        )
        page = await asyncio.to_thread(committed, recorder, task_id, position)
        if page:
            idle = 0
            for item in page:
                if await disconnected():
                    return
                _, position, _ = parse_cursor(item.cursor, task_id)
                yield f"id: {item.cursor}\nevent: {item.kind}\ndata: {json.dumps(item.data)}\n\n"
            continue
        if at_end:
            return
        await wait(0.25)
        idle += 1
        if idle == 60:
            idle = 0
            yield ": keep-alive\n\n"


async def ensure_task(task_id: str, runner: TaskService) -> None:
    if await asyncio.to_thread(runner.tasks.get, task_id) is None:
        raise HTTPException(404, "Task not found")


@router.get("/tasks/{task_id}/trace")
async def task_trace(task_id: str, runner: Service) -> TraceTree:
    await ensure_task(task_id, runner)
    return await asyncio.to_thread(tree, runner.tasks.trace, task_id)


def stream(
    request: Request,
    runner: TaskService,
    task_id: str | None,
    last_event_id: str | None,
) -> StreamingResponse:
    cursor = parse_cursor(last_event_id, task_id)
    return StreamingResponse(
        frames(runner, task_id, cursor, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/tasks/{task_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def task_events(
    task_id: str,
    request: Request,
    runner: Service,
    last_event_id: LastEvent = None,
) -> StreamingResponse:
    await ensure_task(task_id, runner)
    return stream(request, runner, task_id, last_event_id)


@router.get(
    "/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def global_events(
    request: Request,
    runner: Service,
    last_event_id: LastEvent = None,
) -> StreamingResponse:
    return stream(request, runner, None, last_event_id)
