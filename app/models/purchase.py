from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.domain.enums import Category, Decision, RequestStatus
from app.domain.state_machine import check_transition
from app.models.base import Base, CreatedAt, enum_column
from app.models.organisation import Department, User
from app.models.supplier import Supplier, SupplierQuote


class PurchaseRequest(CreatedAt, Base):
    __tablename__ = "purchase_requests"
    __table_args__ = (
        Index(None, "department_id", "status", "created_at"),
        Index(None, "requester_id", "created_at"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("max_unit_price_paise > 0", name="max_price_positive"),
        CheckConstraint("needed_within_days > 0", name="deadline_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    raw_text: Mapped[str] = mapped_column(Text)
    status: Mapped[RequestStatus] = mapped_column(enum_column(RequestStatus, "status"))
    progress_step: Mapped[str | None] = mapped_column(String(50))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    question: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)

    # Empty until the agent has extracted them from raw_text.
    category: Mapped[Category | None] = mapped_column(enum_column(Category, "category"))
    quantity: Mapped[int | None]
    max_unit_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    needed_within_days: Mapped[int | None]

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    requester: Mapped[User] = relationship()
    department: Mapped[Department] = relationship()
    recommendation: Mapped["Recommendation | None"] = relationship(back_populates="request")
    decision: Mapped["ApprovalDecision | None"] = relationship(back_populates="request")
    purchase_order: Mapped["PurchaseOrder | None"] = relationship(back_populates="request")

    @validates("status")
    def _check_status_change(self, _: str, target: RequestStatus) -> RequestStatus:
        """Runs on every assignment, so no code path can skip the state machine."""
        check_transition(self.status, target)
        return target


class Recommendation(CreatedAt, Base):
    """The offer the manager saw. Prices are copied so later quote edits cannot change it."""

    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND unit_price_paise > 0", name="amounts_positive"),
        CheckConstraint("total_paise = quantity * unit_price_paise", name="total_correct"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("supplier_quotes.id"))
    alternative_quote_id: Mapped[int | None] = mapped_column(ForeignKey("supplier_quotes.id"))
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    total_paise: Mapped[int] = mapped_column(BigInteger)
    delivery_days: Mapped[int]
    scores: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    risks: Mapped[list[str]] = mapped_column(JSONB)
    explanation: Mapped[str] = mapped_column(Text)

    request: Mapped[PurchaseRequest] = relationship(back_populates="recommendation")
    supplier: Mapped[Supplier] = relationship()
    quote: Mapped[SupplierQuote] = relationship(foreign_keys=[quote_id])
    alternative_quote: Mapped[SupplierQuote | None] = relationship(
        foreign_keys=[alternative_quote_id]
    )


class ApprovalDecision(CreatedAt, Base):
    __tablename__ = "approval_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    manager_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[Decision] = mapped_column(enum_column(Decision, "decision"))
    comment: Mapped[str] = mapped_column(Text)

    request: Mapped[PurchaseRequest] = relationship(back_populates="decision")
    manager: Mapped[User] = relationship()


class PurchaseOrder(CreatedAt, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND unit_price_paise > 0", name="amounts_positive"),
        CheckConstraint("total_paise = quantity * unit_price_paise", name="total_correct"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    po_number: Mapped[str] = mapped_column(String(30), unique=True)
    # Unique, so even a bug in the approval code cannot create two POs for one request.
    request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id"))
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    total_paise: Mapped[int] = mapped_column(BigInteger)

    request: Mapped[PurchaseRequest] = relationship(back_populates="purchase_order")
    supplier: Mapped[Supplier] = relationship()
