from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, Db, PageParams, PathId, require_roles
from app.domain.enums import Role
from app.models import SupplierQuote, User
from app.schemas.common import Page
from app.schemas.supplier import QuoteOut, QuoteUpdate, SupplierOut
from app.services import suppliers

router = APIRouter(tags=["suppliers"])

Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]


@router.get("/suppliers")
async def get_suppliers(_: CurrentUser, db: Db, page: PageParams) -> Page[SupplierOut]:
    rows, total = await suppliers.list_suppliers(db, page.limit, page.offset)
    items = [SupplierOut.model_validate(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.get("/suppliers/{supplier_id}/quotes")
async def get_quotes(
    supplier_id: PathId, _: CurrentUser, db: Db, page: PageParams
) -> Page[QuoteOut]:
    rows, total = await suppliers.list_quotes(db, supplier_id, page.limit, page.offset)
    items = [QuoteOut.model_validate(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.patch("/quotes/{quote_id}", response_model=QuoteOut)
async def patch_quote(quote_id: PathId, body: QuoteUpdate, admin: Admin, db: Db) -> SupplierQuote:
    return await suppliers.update_quote(db, admin, quote_id, body.model_dump(exclude_unset=True))
