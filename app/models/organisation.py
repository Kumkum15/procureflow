from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import Role
from app.models.base import Base, CreatedAt, enum_column


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class User(CreatedAt, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(enum_column(Role, "role"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    is_active: Mapped[bool] = mapped_column(server_default=true())

    department: Mapped[Department] = relationship()


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("department_id", "fiscal_year"),
        CheckConstraint("total_paise >= 0", name="total_not_negative"),
        CheckConstraint(
            "reserved_paise >= 0 AND reserved_paise <= total_paise", name="reserved_within_total"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    fiscal_year: Mapped[int]
    total_paise: Mapped[int] = mapped_column(BigInteger)
    reserved_paise: Mapped[int] = mapped_column(BigInteger, server_default="0")

    department: Mapped[Department] = relationship()
