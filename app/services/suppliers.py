from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import Category
from app.domain.scoring import Offer
from app.errors import NotFound
from app.models import Supplier, SupplierQuote, User
from app.services import audit
from app.services.pagination import count_rows


async def list_suppliers(db: AsyncSession, limit: int, offset: int) -> tuple[list[Supplier], int]:
    query = select(Supplier)
    total = await count_rows(db, query)
    rows = await db.scalars(query.order_by(Supplier.name).limit(limit).offset(offset))
    return list(rows), total


async def list_quotes(
    db: AsyncSession, supplier_id: int, limit: int, offset: int
) -> tuple[list[SupplierQuote], int]:
    if await db.get(Supplier, supplier_id) is None:
        raise NotFound("Supplier not found.")
    query = select(SupplierQuote).where(SupplierQuote.supplier_id == supplier_id)
    total = await count_rows(db, query)
    rows = await db.scalars(query.order_by(SupplierQuote.id).limit(limit).offset(offset))
    return list(rows), total


async def update_quote(
    db: AsyncSession, admin: User, quote_id: int, changes: dict[str, Any]
) -> SupplierQuote:
    quote = await db.scalar(
        select(SupplierQuote).where(SupplierQuote.id == quote_id).with_for_update()
    )
    if quote is None:
        raise NotFound("Quote not found.")
    before = {field: getattr(quote, field) for field in changes}
    for field, value in changes.items():
        setattr(quote, field, value)
    audit.record(
        db,
        actor_id=admin.id,
        action="quote_updated",
        entity_type="supplier_quote",
        entity_id=quote.id,
        details={"before": before, "after": changes},
    )
    await db.commit()
    return quote


async def load_offers(db: AsyncSession, category: Category) -> list[Offer]:
    rows = await db.execute(
        select(SupplierQuote, Supplier)
        .join(SupplierQuote.supplier)
        .where(SupplierQuote.category == category, Supplier.is_active)
    )
    return [
        Offer(
            quote_id=quote.id,
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            unit_price_paise=quote.unit_price_paise,
            delivery_days=quote.delivery_days,
            rating=supplier.rating,
        )
        for quote, supplier in rows
    ]


async def load_notes(db: AsyncSession, quote_ids: list[int]) -> dict[int, str]:
    rows = await db.execute(
        select(SupplierQuote.id, SupplierQuote.notes).where(SupplierQuote.id.in_(quote_ids))
    )
    return {quote_id: notes for quote_id, notes in rows}
