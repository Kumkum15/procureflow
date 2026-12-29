from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import NotAuthenticated
from app.models import User
from app.security import verify_password
from app.services import audit


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.email == email))
    # Hashing is deliberately slow, so a thread keeps it from blocking other requests.
    password_ok = await run_in_threadpool(
        verify_password, password, user.password_hash if user else None
    )
    succeeded = user is not None and user.is_active and password_ok
    audit.record(
        db,
        actor_id=user.id if user else None,
        action="login_succeeded" if succeeded else "login_failed",
        entity_type="user",
        entity_id=user.id if user else None,
    )
    await db.commit()
    if not succeeded:
        raise NotAuthenticated("Incorrect email or password.")
    return user


async def get_active_user(db: AsyncSession, user_id: int) -> User | None:
    return await db.scalar(select(User).where(User.id == user_id, User.is_active))
