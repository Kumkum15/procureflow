import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import engine
from app.models import Base, Budget, SupplierQuote, User
from app.seed import seed
from app.services import audit
from tests.conftest import PASSWORD, get_user


async def test_migrations_match_the_models() -> None:
    async with engine.connect() as connection:
        differences = await connection.run_sync(
            lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
        )
    assert differences == []


async def test_database_refuses_to_overspend_a_budget(db: AsyncSession) -> None:
    budget = (await db.scalars(select(Budget).limit(1))).one()
    budget.reserved_paise = budget.total_paise + 1
    with pytest.raises(IntegrityError, match="reserved_within_total"):
        await db.commit()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'changed'",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
    ],
)
async def test_audit_log_is_append_only(db: AsyncSession, statement: str) -> None:
    audit.record(db, actor_id=None, action="test", entity_type="test")
    await db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text(statement))


async def test_seed_can_run_twice(db: AsyncSession) -> None:
    before = await db.scalar(select(func.count()).select_from(User))
    assert await seed(db, PASSWORD) is False
    assert await db.scalar(select(func.count()).select_from(User)) == before


async def test_seeded_values(db: AsyncSession) -> None:
    user = await get_user(db, "employee")
    assert user.password_hash.startswith("$argon2id$")
    price = await db.scalar(
        select(SupplierQuote.unit_price_paise).where(SupplierQuote.product_name == "NovaBook 14")
    )
    assert price == 57_500 * 100
