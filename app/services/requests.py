from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.domain.enums import RequestStatus, Role
from app.errors import NotFound
from app.models import (
    ApprovalDecision,
    PurchaseRequest,
    Recommendation,
    SupplierQuote,
    User,
)
from app.services import audit
from app.services.pagination import count_rows


async def create_request(db: AsyncSession, requester: User, text: str) -> PurchaseRequest:
    request = PurchaseRequest(
        requester_id=requester.id,
        department_id=requester.department_id,
        raw_text=text,
        status=RequestStatus.PROCESSING,
    )
    db.add(request)
    await db.flush()
    audit.record(
        db,
        actor_id=requester.id,
        action="request_created",
        entity_type="purchase_request",
        entity_id=request.id,
    )
    await db.commit()
    return request


async def list_requests(
    db: AsyncSession, viewer: User, status: RequestStatus | None, limit: int, offset: int
) -> tuple[list[PurchaseRequest], int]:
    query = visible_to(viewer, select(PurchaseRequest))
    if status:
        query = query.where(PurchaseRequest.status == status)
    total = await count_rows(db, query)
    rows = await db.scalars(
        query.options(joinedload(PurchaseRequest.requester), joinedload(PurchaseRequest.department))
        .order_by(PurchaseRequest.created_at.desc(), PurchaseRequest.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


async def get_request(db: AsyncSession, viewer: User, request_id: int) -> PurchaseRequest:
    recommendation = joinedload(PurchaseRequest.recommendation)
    request = await db.scalar(
        visible_to(viewer, select(PurchaseRequest))
        .where(PurchaseRequest.id == request_id)
        .options(
            joinedload(PurchaseRequest.requester),
            joinedload(PurchaseRequest.department),
            joinedload(PurchaseRequest.purchase_order),
            joinedload(PurchaseRequest.decision).joinedload(ApprovalDecision.manager),
            recommendation.joinedload(Recommendation.supplier),
            recommendation.joinedload(Recommendation.quote),
            recommendation.joinedload(Recommendation.alternative_quote).joinedload(
                SupplierQuote.supplier
            ),
        )
    )
    if request is None:
        # The same answer for "missing" and "not yours", so IDs cannot be probed.
        raise NotFound("Request not found.")
    return request


def visible_to(viewer: User, query: Select[Any]) -> Select[Any]:
    """Limit a query that includes PurchaseRequest to the rows this user may see."""
    if viewer.role == Role.EMPLOYEE:
        return query.where(PurchaseRequest.requester_id == viewer.id)
    if viewer.role == Role.MANAGER:
        return query.where(PurchaseRequest.department_id == viewer.department_id)
    return query
