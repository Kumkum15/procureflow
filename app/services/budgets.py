from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.domain.enums import Role
from app.domain.fiscal_year import current_fiscal_year
from app.models import Budget, User
from app.services.pagination import count_rows


async def list_budgets(
    db: AsyncSession, viewer: User, limit: int, offset: int
) -> tuple[list[Budget], int]:
    query = select(Budget)
    if viewer.role == Role.MANAGER:
        query = query.where(Budget.department_id == viewer.department_id)
    total = await count_rows(db, query)
    budgets = await db.scalars(
        query.options(joinedload(Budget.department))
        .order_by(Budget.fiscal_year.desc(), Budget.id)
        .limit(limit)
        .offset(offset)
    )
    return list(budgets), total


async def get_current_budget(
    db: AsyncSession, department_id: int, *, lock: bool = False
) -> Budget | None:
    query = select(Budget).where(
        Budget.department_id == department_id, Budget.fiscal_year == current_fiscal_year()
    )
    if lock:
        # populate_existing replaces any copy this session read before it got the lock.
        query = query.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(query)
