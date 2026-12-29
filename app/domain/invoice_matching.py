"""Compare an invoice with its purchase order. Every difference is reported, not just the first."""

from dataclasses import dataclass

from app.domain.enums import MismatchType
from app.domain.money import format_rupees


@dataclass(frozen=True)
class Billing:
    """The facts that must agree between a purchase order and an invoice."""

    supplier_id: int
    supplier_name: str
    quantity: int
    unit_price_paise: int
    total_paise: int


@dataclass(frozen=True)
class Mismatch:
    type: MismatchType
    expected: str
    actual: str


def find_mismatches(
    order: Billing, invoice: Billing, invoice_number: str, *, is_duplicate: bool
) -> list[Mismatch]:
    found = []
    if invoice.supplier_id != order.supplier_id:
        found.append(Mismatch(MismatchType.SUPPLIER, order.supplier_name, invoice.supplier_name))
    if invoice.quantity != order.quantity:
        found.append(Mismatch(MismatchType.QUANTITY, str(order.quantity), str(invoice.quantity)))
    if invoice.unit_price_paise != order.unit_price_paise:
        found.append(
            _money(MismatchType.UNIT_PRICE, order.unit_price_paise, invoice.unit_price_paise)
        )
    if invoice.total_paise != order.total_paise:
        found.append(_money(MismatchType.TOTAL, order.total_paise, invoice.total_paise))
    if is_duplicate:
        found.append(
            Mismatch(MismatchType.DUPLICATE_NUMBER, "A new invoice number", invoice_number)
        )
    return found


def normalise_invoice_number(text: str) -> str:
    """Make "inv 001" and "INV  001 " the same number, so a duplicate cannot hide."""
    return " ".join(text.split()).upper()


def _money(kind: MismatchType, expected: int, actual: int) -> Mismatch:
    return Mismatch(kind, format_rupees(expected), format_rupees(actual))
