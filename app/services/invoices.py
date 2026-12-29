from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.domain.enums import InvoiceStatus
from app.domain.invoice_matching import Billing, find_mismatches
from app.errors import NotFound
from app.models import Invoice, InvoiceMismatch, PurchaseOrder, Supplier, User
from app.schemas.invoice import InvoiceInput
from app.services import audit
from app.services.pagination import count_rows
from app.services.purchase_orders import get_purchase_order


async def enter_invoice(db: AsyncSession, user: User, data: InvoiceInput) -> Invoice:
    """Save the invoice with every difference found. A bad invoice is kept as evidence."""
    order = await get_purchase_order(db, user, data.purchase_order_id)
    supplier = await _lock_supplier(db, data.supplier_id)
    original_id = await _find_original(db, supplier.id, data.invoice_number)
    mismatches = find_mismatches(
        _order_billing(order),
        Billing(supplier.id, supplier.name, data.quantity, data.unit_price_paise, data.total_paise),
        data.invoice_number,
        is_duplicate=original_id is not None,
    )
    invoice = Invoice(
        **data.model_dump(),
        status=InvoiceStatus.MISMATCHED if mismatches else InvoiceStatus.MATCHED,
        duplicate_of_id=original_id,
        entered_by_id=user.id,
        mismatches=[
            InvoiceMismatch(type=item.type, expected=item.expected, actual=item.actual)
            for item in mismatches
        ],
    )
    db.add(invoice)
    await db.flush()
    audit.record(
        db,
        actor_id=user.id,
        action="invoice_entered",
        entity_type="invoice",
        entity_id=invoice.id,
        details={"purchase_order_id": order.id, "mismatches": [item.type for item in mismatches]},
    )
    await db.commit()
    return invoice


async def list_invoices(
    db: AsyncSession, limit: int, offset: int, purchase_order_id: int | None = None
) -> tuple[list[Invoice], int]:
    query = select(Invoice)
    if purchase_order_id is not None:
        query = query.where(Invoice.purchase_order_id == purchase_order_id)
    total = await count_rows(db, query)
    rows = await db.scalars(
        query.options(
            joinedload(Invoice.supplier),
            joinedload(Invoice.purchase_order),
            selectinload(Invoice.mismatches),
        )
        .order_by(Invoice.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


async def get_invoice(db: AsyncSession, invoice_id: int) -> Invoice:
    invoice = await db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            joinedload(Invoice.supplier),
            joinedload(Invoice.purchase_order),
            selectinload(Invoice.mismatches),
        )
    )
    if invoice is None:
        raise NotFound("Invoice not found.")
    return invoice


async def _lock_supplier(db: AsyncSession, supplier_id: int) -> Supplier:
    """Make invoices of one supplier wait in line, so two copies cannot both look original."""
    supplier = await db.scalar(
        select(Supplier).where(Supplier.id == supplier_id).with_for_update(key_share=True)
    )
    if supplier is None:
        raise NotFound("Supplier not found.")
    return supplier


async def _find_original(db: AsyncSession, supplier_id: int, invoice_number: str) -> int | None:
    return await db.scalar(
        select(Invoice.id).where(
            Invoice.supplier_id == supplier_id,
            Invoice.invoice_number == invoice_number,
            Invoice.duplicate_of_id.is_(None),
        )
    )


def _order_billing(order: PurchaseOrder) -> Billing:
    return Billing(
        order.supplier_id,
        order.supplier.name,
        order.quantity,
        order.unit_price_paise,
        order.total_paise,
    )
