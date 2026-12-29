from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models import AuditLog
from app.services.pagination import count_rows


def record(
    db: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction, so it commits with the change or not at all."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
        )
    )


async def list_logs(db: AsyncSession, limit: int, offset: int) -> tuple[list[AuditLog], int]:
    query = select(AuditLog)
    total = await count_rows(db, query)
    rows = await db.scalars(
        query.options(joinedload(AuditLog.actor))
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total
