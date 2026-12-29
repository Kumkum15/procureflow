"""Changes to a request while the agent works on it. Each one is safe to repeat."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DECIDED, ProgressStep, RequestStatus
from app.errors import Conflict, NotFound
from app.models import PurchaseRequest, User
from app.services import audit

# Longer than the worker's job timeout, so a run that is still active is not "lost".
LOST_AFTER = timedelta(minutes=3)
RECOVERY_BATCH = 100


async def lock_request(db: AsyncSession, request_id: int) -> PurchaseRequest:
    rows = await db.scalars(
        select(PurchaseRequest)
        .where(PurchaseRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return rows.one()


async def start_step(db: AsyncSession, request_id: int, step: ProgressStep) -> PurchaseRequest:
    request = await lock_request(db, request_id)
    request.progress_step = step
    await db.commit()
    return request


async def save_details(db: AsyncSession, request_id: int, **details: Any) -> None:
    request = await lock_request(db, request_id)
    for name, value in details.items():
        setattr(request, name, value)
    await db.commit()


async def ask_question(db: AsyncSession, request_id: int, question: str) -> None:
    request = await lock_request(db, request_id)
    if request.question is not None:
        return
    request.status = RequestStatus.NEEDS_INFO
    request.question = question
    audit.record(
        db,
        actor_id=None,
        action="question_asked",
        entity_type="purchase_request",
        entity_id=request.id,
        details={"question": question},
    )
    await db.commit()


async def submit_answer(
    db: AsyncSession, requester: User, request_id: int, answer: str
) -> PurchaseRequest:
    request = await db.scalar(
        select(PurchaseRequest)
        .where(PurchaseRequest.id == request_id, PurchaseRequest.requester_id == requester.id)
        .with_for_update()
    )
    if request is None:
        raise NotFound("Request not found.")
    if request.status != RequestStatus.NEEDS_INFO:
        raise Conflict("This request is not waiting for an answer.")
    request.status = RequestStatus.PROCESSING
    request.answer = answer
    audit.record(
        db,
        actor_id=requester.id,
        action="question_answered",
        entity_type="purchase_request",
        entity_id=request.id,
    )
    await db.commit()
    return request


async def finish(db: AsyncSession, request_id: int) -> None:
    request = await lock_request(db, request_id)
    request.progress_step = None
    await db.commit()


async def find_lost_runs(db: AsyncSession) -> list[int]:
    """Requests whose next step is due but whose job never ran, e.g. because Redis was down."""
    decided_but_paused = and_(
        PurchaseRequest.status.in_(DECIDED), PurchaseRequest.progress_step.is_not(None)
    )
    rows = await db.scalars(
        select(PurchaseRequest.id)
        .where(
            or_(PurchaseRequest.status == RequestStatus.PROCESSING, decided_but_paused),
            PurchaseRequest.updated_at < datetime.now(UTC) - LOST_AFTER,
        )
        .order_by(PurchaseRequest.id)
        .limit(RECOVERY_BATCH)
    )
    return list(rows)
