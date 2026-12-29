from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.domain.enums import InvoiceStatus, MismatchType
from app.domain.invoice_matching import normalise_invoice_number
from app.domain.money import parse_rupees
from app.models import Invoice
from app.schemas.common import Paise, reject_null_character

RowId = Annotated[int, Field(ge=1, le=2**31 - 1)]
Quantity = Annotated[int, Field(gt=0, le=1_000_000)]
InvoiceNumber = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
    AfterValidator(reject_null_character),
    AfterValidator(normalise_invoice_number),
]
RupeeText = Annotated[Paise, BeforeValidator(parse_rupees)]


class InvoiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_order_id: RowId
    supplier_id: RowId
    invoice_number: InvoiceNumber
    quantity: Quantity
    unit_price_paise: Paise
    total_paise: Paise


class InvoiceForm(BaseModel):
    """The web form, where finance types rupees."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: RowId
    invoice_number: InvoiceNumber
    quantity: Quantity
    unit_price: RupeeText
    total: RupeeText

    def for_order(self, purchase_order_id: int) -> InvoiceInput:
        return InvoiceInput(
            purchase_order_id=purchase_order_id,
            supplier_id=self.supplier_id,
            invoice_number=self.invoice_number,
            quantity=self.quantity,
            unit_price_paise=self.unit_price,
            total_paise=self.total,
        )


class MismatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: MismatchType
    expected: str
    actual: str


class InvoiceOut(BaseModel):
    id: int
    invoice_number: str
    purchase_order_id: int
    po_number: str
    supplier: str
    quantity: int
    unit_price_paise: int
    total_paise: int
    status: InvoiceStatus
    duplicate_of_id: int | None
    mismatches: list[MismatchOut]
    created_at: datetime

    @classmethod
    def from_model(cls, invoice: Invoice) -> "InvoiceOut":
        return cls(
            id=invoice.id,
            invoice_number=invoice.invoice_number,
            purchase_order_id=invoice.purchase_order_id,
            po_number=invoice.purchase_order.po_number,
            supplier=invoice.supplier.name,
            quantity=invoice.quantity,
            unit_price_paise=invoice.unit_price_paise,
            total_paise=invoice.total_paise,
            status=invoice.status,
            duplicate_of_id=invoice.duplicate_of_id,
            mismatches=[MismatchOut.model_validate(item) for item in invoice.mismatches],
            created_at=invoice.created_at,
        )
