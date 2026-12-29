import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.domain.enums import Category
from app.models import PurchaseRequest
from app.services.analysis import analyse_request, save_recommendation
from app.services.requests import create_request
from tests.conftest import get_user


async def make_pending_request(
    db: AsyncSession,
    requester: str = "employee",
    quantity: int = 20,
    category: Category = Category.LAPTOP,
    max_unit_price_paise: int | None = 60_000 * 100,
    needed_within_days: int | None = 14,
) -> int:
    """Create a request and take it to pending_approval through the real services."""
    request = await create_request(db, await get_user(db, requester), "test request")
    set_details(request, category, quantity, max_unit_price_paise, needed_within_days)
    await db.commit()
    await save_recommendation(db, request.id, await analyse_request(db, request), "Because.")
    return request.id


def set_details(
    request: PurchaseRequest,
    category: Category = Category.LAPTOP,
    quantity: int = 20,
    max_unit_price_paise: int | None = None,
    needed_within_days: int | None = None,
) -> None:
    request.category = category
    request.quantity = quantity
    request.max_unit_price_paise = max_unit_price_paise
    request.needed_within_days = needed_within_days


async def wait_for_blocked_queries(expected: int) -> None:
    """Return once this many queries are waiting for a lock, proving they really overlap."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with SessionLocal() as db, asyncio.timeout(10):
        while await db.scalar(query) < expected:
            await db.rollback()
            await asyncio.sleep(0.02)
