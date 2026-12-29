from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import Db, PageParams, require_roles
from app.domain.enums import Role
from app.models import User
from app.schemas.audit import AuditLogOut
from app.schemas.common import Page
from app.services import audit

router = APIRouter(prefix="/audit-logs", tags=["audit"])

Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]


@router.get("")
async def get_audit_logs(_: Admin, db: Db, page: PageParams) -> Page[AuditLogOut]:
    rows, total = await audit.list_logs(db, page.limit, page.offset)
    items = [AuditLogOut.from_model(row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)
