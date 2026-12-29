from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models import AuditLog


class AuditLogOut(BaseModel):
    id: int
    actor: str | None
    action: str
    entity_type: str
    entity_id: int | None
    details: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_model(cls, log: AuditLog) -> "AuditLogOut":
        return cls(
            id=log.id,
            actor=log.actor.email if log.actor else None,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            details=log.details,
            created_at=log.created_at,
        )
