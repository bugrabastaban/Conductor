"""Memory inspection and local development reset endpoints."""

from fastapi import APIRouter, HTTPException, Response

from conductor.api.tasks import Service
from conductor.memory.store import MemoryStore
from conductor.schemas import Memory

router = APIRouter()


def memory_store(runner: Service) -> MemoryStore:
    if runner.memory is None:
        raise HTTPException(503, "memory_unavailable")
    return runner.memory.store


@router.get("/memories")
async def memories(
    runner: Service, user_id: str | None = None, q: str | None = None
) -> list[Memory]:
    async with runner.lifecycle:
        return memory_store(runner).list(user_id, q)


@router.delete("/memories/{id}", status_code=204)
async def delete_memory(id: str, runner: Service) -> Response:
    async with runner.lifecycle:
        if not memory_store(runner).delete(id):
            raise HTTPException(404, "memory_not_found")
        return Response(status_code=204)


@router.delete("/users/{user_id}/memories")
async def delete_user_memories(user_id: str, runner: Service) -> dict[str, int]:
    async with runner.lifecycle:
        return {"deleted": memory_store(runner).clear(user_id)}


@router.post("/admin/reset")
async def reset(runner: Service) -> dict[str, bool]:
    if runner.settings.env != "dev":
        raise HTTPException(403, "reset_disabled")
    await runner.reset()
    return {"ok": True}
