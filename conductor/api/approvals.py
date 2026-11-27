"""Human approval endpoints for the single-user local service."""

from fastapi import APIRouter, HTTPException

from conductor.api.tasks import Service
from conductor.db.approvals import AlreadyResolved, Resolution
from conductor.schemas import Approval, ApprovalStatus

router = APIRouter(prefix="/approvals")


@router.get("")
async def approvals(
    runner: Service, status: ApprovalStatus | None = None, task_id: str | None = None
) -> list[Approval]:
    return runner.approvals.find(status, task_id)


@router.get("/{key}")
async def detail(key: str, runner: Service) -> Approval:
    try:
        return runner.approvals.get(key)
    except KeyError:
        raise HTTPException(404, "approval_not_found") from None


@router.post("/{key}")
async def resolve(key: str, body: Resolution, runner: Service) -> Approval:
    async with runner.lifecycle:
        try:
            record = runner.approvals.resolve(key, body)
        except KeyError:
            raise HTTPException(404, "approval_not_found") from None
        except AlreadyResolved:
            raise HTTPException(409, "already_resolved") from None
        except ValueError:
            raise HTTPException(422, "invalid_payload") from None
        runner.fill()
        return record
