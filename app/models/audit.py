from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt
from app.models.organisation import User


class AuditLog(CreatedAt, Base):
    """Append-only: a trigger in the migration rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "entity_type", "entity_id"), Index(None, "created_at"))

    id: Mapped[int] = mapped_column(primary_key=True)
    # Empty when the system acted, or when a login used an unknown email.
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(50))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")

    actor: Mapped[User | None] = relationship()
