"""The only code that approves a request or creates a purchase order."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import Decision, RequestStatus
from app.domain.money import format_rupees
from app.errors import Conflict, NotFound, PermissionDenied
from app.models import ApprovalDecision, PurchaseOrder, PurchaseRequest, Recommendation, User
from app.services import audit
from app.services.budgets import get_current_budget


async def decide(
    db: AsyncSession, manager: User, request_id: int, decision: Decision, comment: str
) -> PurchaseRequest:
    """Record the decision, budget reservation, PO and audit rows in one transaction.

    Locks are always taken in the same order, request then budget, so approvals cannot deadlock.
    """
    request = await _lock_request(db, manager, request_id)
    if request.requester_id == manager.id:
        raise PermissionDenied("You cannot decide on your own request.")
    # A second decision fails here: it waited for the lock, then sees the final status.
    request.status = RequestStatus(decision.value)
    db.add(
        ApprovalDecision(
            request_id=request.id, manager_id=manager.id, decision=decision, comment=comment
        )
    )
    audit.record(
        db,
        actor_id=manager.id,
        action=f"request_{decision.value}",
        entity_type="purchase_request",
        entity_id=request.id,
        details={"comment": comment},
    )
    if decision == Decision.APPROVED:
        await _reserve_budget_and_create_po(db, manager, request)
    await db.commit()
    return request


async def _lock_request(db: AsyncSession, manager: User, request_id: int) -> PurchaseRequest:
    request = await db.scalar(
        select(PurchaseRequest)
        .where(
            PurchaseRequest.id == request_id,
            PurchaseRequest.department_id == manager.department_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if request is None:
        raise NotFound("Request not found.")
    return request


async def _reserve_budget_and_create_po(
    db: AsyncSession, manager: User, request: PurchaseRequest
) -> None:
    recommendation = (
        await db.scalars(select(Recommendation).where(Recommendation.request_id == request.id))
    ).one()
    budget = await get_current_budget(db, request.department_id, lock=True)
    if budget is None:
        raise Conflict("This department has no budget for the current fiscal year.")
    available = budget.total_paise - budget.reserved_paise
    if recommendation.total_paise > available:
        raise Conflict(
            f"Not enough budget: the order costs {format_rupees(recommendation.total_paise)} "
            f"but only {format_rupees(available)} is available."
        )
    budget.reserved_paise += recommendation.total_paise
    order = PurchaseOrder(
        po_number=f"PO-{budget.fiscal_year}-{request.id:06d}",
        request_id=request.id,
        supplier_id=recommendation.supplier_id,
        budget_id=budget.id,
        quantity=recommendation.quantity,
        unit_price_paise=recommendation.unit_price_paise,
        total_paise=recommendation.total_paise,
    )
    db.add(order)
    await db.flush()
    audit.record(
        db,
        actor_id=manager.id,
        action="purchase_order_created",
        entity_type="purchase_order",
        entity_id=order.id,
        details={"request_id": request.id, "total_paise": order.total_paise},
    )
