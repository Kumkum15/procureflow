from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.errors import NotFound
from app.models import PurchaseOrder, User
from app.services.pagination import count_rows
from app.services.requests import visible_to


async def list_purchase_orders(
    db: AsyncSession, viewer: User, limit: int, offset: int
) -> tuple[list[PurchaseOrder], int]:
    query = visible_to(viewer, select(PurchaseOrder).join(PurchaseOrder.request))
    total = await count_rows(db, query)
    rows = await db.scalars(
        query.options(joinedload(PurchaseOrder.supplier))
        .order_by(PurchaseOrder.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


async def get_purchase_order(db: AsyncSession, viewer: User, order_id: int) -> PurchaseOrder:
    order = await db.scalar(
        visible_to(viewer, select(PurchaseOrder).join(PurchaseOrder.request))
        .where(PurchaseOrder.id == order_id)
        .options(joinedload(PurchaseOrder.supplier))
    )
    if order is None:
        raise NotFound("Purchase order not found.")
    return order
