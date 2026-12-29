from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.dependencies import Db, PageParams, PathId, require_roles
from app.domain.enums import Role
from app.models import User
from app.schemas.common import Page
from app.schemas.invoice import InvoiceInput, InvoiceOut
from app.services import invoices

router = APIRouter(prefix="/invoices", tags=["invoices"])

Finance = Annotated[User, Depends(require_roles(Role.FINANCE))]
InvoiceViewer = Annotated[User, Depends(require_roles(Role.FINANCE, Role.ADMIN))]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_invoice(body: InvoiceInput, user: Finance, db: Db) -> InvoiceOut:
    invoice = await invoices.enter_invoice(db, user, body)
    return InvoiceOut.from_model(await invoices.get_invoice(db, invoice.id))


@router.get("")
async def get_invoices(_: InvoiceViewer, db: Db, page: PageParams) -> Page[InvoiceOut]:
    rows, total = await invoices.list_invoices(db, page.limit, page.offset)
    items = [InvoiceOut.from_model(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.get("/{invoice_id}")
async def get_invoice(invoice_id: PathId, _: InvoiceViewer, db: Db) -> InvoiceOut:
    return InvoiceOut.from_model(await invoices.get_invoice(db, invoice_id))
