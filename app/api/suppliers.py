from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.cache import cached_json, invalidate_suppliers
from app.dependencies import CurrentUser, Db, PageParams, PathId, Redis, require_roles
from app.domain.enums import Role
from app.models import SupplierQuote, User
from app.schemas.common import Page
from app.schemas.supplier import QuoteOut, QuoteUpdate, SupplierOut
from app.services import suppliers

router = APIRouter(tags=["suppliers"])

Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]


@router.get("/suppliers", response_model=Page[SupplierOut])
async def get_suppliers(_: CurrentUser, db: Db, redis: Redis, page: PageParams) -> Response:
    async def load() -> Page[SupplierOut]:
        rows, total = await suppliers.list_suppliers(db, page.limit, page.offset)
        items = [SupplierOut.model_validate(row) for row in rows]
        return Page(items=items, total=total, limit=page.limit, offset=page.offset)

    return _json(await cached_json(redis, f"list:{page.limit}:{page.offset}", load))


@router.get("/suppliers/{supplier_id}/quotes", response_model=Page[QuoteOut])
async def get_quotes(
    supplier_id: PathId, _: CurrentUser, db: Db, redis: Redis, page: PageParams
) -> Response:
    async def load() -> Page[QuoteOut]:
        rows, total = await suppliers.list_quotes(db, supplier_id, page.limit, page.offset)
        items = [QuoteOut.model_validate(row) for row in rows]
        return Page(items=items, total=total, limit=page.limit, offset=page.offset)

    name = f"quotes:{supplier_id}:{page.limit}:{page.offset}"
    return _json(await cached_json(redis, name, load))


@router.patch("/quotes/{quote_id}", response_model=QuoteOut)
async def patch_quote(
    quote_id: PathId, body: QuoteUpdate, admin: Admin, db: Db, redis: Redis
) -> SupplierQuote:
    changes = body.model_dump(exclude_unset=True)
    quote = await suppliers.update_quote(db, admin, quote_id, changes)
    await invalidate_suppliers(redis)
    return quote


def _json(content: str) -> Response:
    return Response(content, media_type="application/json")
