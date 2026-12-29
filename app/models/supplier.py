from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import Category
from app.models.base import Base, enum_column


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (CheckConstraint("rating BETWEEN 0 AND 5", name="rating_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    is_active: Mapped[bool] = mapped_column(server_default=true())

    quotes: Mapped[list["SupplierQuote"]] = relationship(back_populates="supplier")


class SupplierQuote(Base):
    __tablename__ = "supplier_quotes"
    __table_args__ = (
        UniqueConstraint("supplier_id", "category"),
        Index(None, "category", "unit_price_paise"),
        CheckConstraint("unit_price_paise > 0", name="price_positive"),
        CheckConstraint("delivery_days >= 0", name="delivery_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    category: Mapped[Category] = mapped_column(enum_column(Category, "category"))
    product_name: Mapped[str] = mapped_column(String(150))
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    delivery_days: Mapped[int]
    notes: Mapped[str] = mapped_column(Text, server_default="")

    supplier: Mapped[Supplier] = relationship(back_populates="quotes")
