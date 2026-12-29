from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import Db, PageParams, require_roles
from app.domain.enums import Role
from app.models import User
from app.schemas.budget import BudgetOut
from app.schemas.common import Page
from app.services.budgets import list_budgets

router = APIRouter(prefix="/budgets", tags=["budgets"])

BudgetViewer = Annotated[User, Depends(require_roles(Role.MANAGER, Role.FINANCE, Role.ADMIN))]


@router.get("")
async def get_budgets(viewer: BudgetViewer, db: Db, page: PageParams) -> Page[BudgetOut]:
    budgets, total = await list_budgets(db, viewer, page.limit, page.offset)
    return Page(
        items=[BudgetOut.from_model(budget) for budget in budgets],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )
