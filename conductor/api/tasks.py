from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from conductor.graph.service import TaskService
from conductor.schemas import Task, TaskCreate, TaskStatus

router = APIRouter()


def service(request: Request) -> TaskService:
    instance: TaskService = request.app.state.task_service
    return instance


Service = Annotated[TaskService, Depends(service)]


@router.post("/tasks", status_code=201)
async def create(body: TaskCreate, runner: Service) -> Task:
    async with runner.lifecycle:
        return runner.submit(body)


@router.get("/tasks")
async def tasks(
    runner: Service,
    status: TaskStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> list[Task]:
    return runner.tasks.list(status, limit, cursor)


@router.get("/tasks/{task_id}")
async def detail(task_id: str, runner: Service) -> Task:
    task = runner.tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return task
