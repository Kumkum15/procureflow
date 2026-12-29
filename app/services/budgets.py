from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.domain.enums import Role
from app.models import Budget, User


async def list_budgets(
    db: AsyncSession, viewer: User, limit: int, offset: int
) -> tuple[list[Budget], int]:
    query = select(Budget)
    if viewer.role == Role.MANAGER:
        query = query.where(Budget.department_id == viewer.department_id)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    budgets = await db.scalars(
        query.options(joinedload(Budget.department))
        .order_by(Budget.fiscal_year.desc(), Budget.id)
        .limit(limit)
        .offset(offset)
    )
    return list(budgets), total or 0
