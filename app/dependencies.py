import hmac
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import Depends, Path, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.domain.enums import Role
from app.errors import NotAuthenticated, PermissionDenied
from app.models import User
from app.security import decode_access_token
from app.services.auth import get_active_user
from app.session import ACCESS_COOKIE

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_redis(request: Request) -> ArqRedis:
    return request.app.state.redis


Db = Annotated[AsyncSession, Depends(get_db)]
Redis = Annotated[ArqRedis, Depends(get_redis)]
# The upper limit is the largest PostgreSQL integer; beyond it the query itself would fail.
PathId = Annotated[int, Path(ge=1, le=2**31 - 1)]


async def get_current_user(request: Request, db: Db) -> User:
    token = decode_access_token(request.cookies.get(ACCESS_COOKIE, ""))
    if token is None:
        raise NotAuthenticated("Please log in.")
    # Checked here so no authenticated endpoint can forget CSRF protection.
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not hmac.compare_digest(sent.encode(), token.csrf_token.encode()):
            raise PermissionDenied("Missing or invalid CSRF token.")
    # Loaded on every request so a role change or deactivation applies immediately.
    user = await get_active_user(db, token.user_id)
    if user is None:
        raise NotAuthenticated("Please log in.")
    request.state.csrf_token = token.csrf_token  # pages put it in their forms
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed: Role) -> Callable[[User], Awaitable[User]]:
    async def check_role(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDenied("Your role does not allow this action.")
        return user

    return check_role


@dataclass(frozen=True)
class Pagination:
    limit: Annotated[int, Query(ge=1, le=100)] = 20
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0


PageParams = Annotated[Pagination, Depends()]
