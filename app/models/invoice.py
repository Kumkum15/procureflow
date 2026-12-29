from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import InvoiceStatus, MismatchType
from app.models.base import Base, CreatedAt, enum_column
from app.models.purchase import PurchaseOrder
from app.models.supplier import Supplier


class Invoice(CreatedAt, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        # Duplicates are kept as evidence, so only the first use of a number must be unique.
        Index(
            "uq_invoices_original_number",
            "supplier_id",
            "invoice_number",
            unique=True,
            postgresql_where=text("duplicate_of_id IS NULL"),
        ),
        CheckConstraint(
            "quantity > 0 AND unit_price_paise > 0 AND total_paise > 0", name="amounts_positive"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    invoice_number: Mapped[str] = mapped_column(String(50))
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    # As printed on the invoice. It may be wrong, which is what matching checks.
    total_paise: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[InvoiceStatus] = mapped_column(enum_column(InvoiceStatus, "status"))
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    entered_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    purchase_order: Mapped[PurchaseOrder] = relationship()
    supplier: Mapped[Supplier] = relationship()
    mismatches: Mapped[list["InvoiceMismatch"]] = relationship()


class InvoiceMismatch(Base):
    __tablename__ = "invoice_mismatches"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    type: Mapped[MismatchType] = mapped_column(enum_column(MismatchType, "type"))
    expected: Mapped[str] = mapped_column(String(200))
    actual: Mapped[str] = mapped_column(String(200))
