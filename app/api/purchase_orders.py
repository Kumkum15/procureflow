from fastapi import APIRouter

from app.dependencies import CurrentUser, Db, PageParams, PathId
from app.schemas.common import Page
from app.schemas.purchase import PurchaseOrderOut
from app.services import purchase_orders

router = APIRouter(prefix="/purchase-orders", tags=["purchase orders"])


@router.get("")
async def get_purchase_orders(
    viewer: CurrentUser, db: Db, page: PageParams
) -> Page[PurchaseOrderOut]:
    rows, total = await purchase_orders.list_purchase_orders(db, viewer, page.limit, page.offset)
    items = [PurchaseOrderOut.from_model(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.get("/{order_id}")
async def get_purchase_order(order_id: PathId, viewer: CurrentUser, db: Db) -> PurchaseOrderOut:
    return PurchaseOrderOut.from_model(
        await purchase_orders.get_purchase_order(db, viewer, order_id)
    )
