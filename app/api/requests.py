from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.dependencies import CurrentUser, Db, PageParams, PathId, Redis, require_roles
from app.domain.enums import RequestStatus, Role
from app.models import User
from app.queue import enqueue_advance
from app.rate_limit import limit_ai
from app.schemas.common import Page
from app.schemas.purchase import (
    AnswerInput,
    DecisionInput,
    RequestDetail,
    RequestInput,
    RequestState,
    RequestSummary,
)
from app.services import approvals, progress, requests

router = APIRouter(prefix="/requests", tags=["requests"])


async def require_requester(
    user: Annotated[User, Depends(require_roles(Role.EMPLOYEE, Role.MANAGER))], redis: Redis
) -> User:
    """For endpoints that start AI work, so each use counts towards the user's limit."""
    await limit_ai(redis, user.id)
    return user


Requester = Annotated[User, Depends(require_requester)]
Approver = Annotated[User, Depends(require_roles(Role.MANAGER))]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_request(
    body: RequestInput, requester: Requester, db: Db, redis: Redis
) -> RequestState:
    request = await requests.create_request(db, requester, body.text)
    await enqueue_advance(redis, request.id)
    return RequestState(id=request.id, status=request.status)


@router.get("")
async def get_requests(
    viewer: CurrentUser, db: Db, page: PageParams, status: RequestStatus | None = None
) -> Page[RequestSummary]:
    rows, total = await requests.list_requests(db, viewer, status, page.limit, page.offset)
    items = [RequestSummary.from_model(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.get("/{request_id}")
async def get_request(request_id: PathId, viewer: CurrentUser, db: Db) -> RequestDetail:
    return RequestDetail.from_model(await requests.get_request(db, viewer, request_id))


@router.post("/{request_id}/answer", status_code=status.HTTP_202_ACCEPTED)
async def answer(
    request_id: PathId, body: AnswerInput, requester: Requester, db: Db, redis: Redis
) -> RequestState:
    request = await progress.submit_answer(db, requester, request_id, body.answer)
    await enqueue_advance(redis, request.id)
    return RequestState(id=request.id, status=request.status)


@router.post("/{request_id}/decision")
async def decide(
    request_id: PathId, body: DecisionInput, manager: Approver, db: Db, redis: Redis
) -> RequestState:
    request = await approvals.decide(db, manager, request_id, body.decision, body.comment)
    await enqueue_advance(redis, request.id)
    return RequestState(id=request.id, status=request.status)
