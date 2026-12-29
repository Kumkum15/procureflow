import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import make_url, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.checkpoints import create_tables
from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Base, User
from app.queue import create_queue
from app.seed import seed

PASSWORD = "test-password-123"
CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
Login = Callable[[str], Awaitable[AsyncClient]]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    """Build a fresh test database with the real migrations, not create_all()."""
    url = make_url(get_settings().database_url)
    # These tests wipe tables, so refuse to run against anything else.
    assert url.database.endswith("_test"), "Tests must use a database ending in _test"
    name = sql.Identifier(url.database)
    admin_url = url.set(drivername="postgresql", database="postgres")
    with psycopg.connect(
        admin_url.render_as_string(hide_password=False), autocommit=True
    ) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
    command.upgrade(Config("alembic.ini"), "head")
    asyncio.run(create_tables())
    yield


@pytest.fixture(autouse=True)
async def seeded_data(migrated_database: None) -> AsyncIterator[None]:
    async with SessionLocal() as db:
        await _clear_tables(db)
        await seed(db, PASSWORD)
    queue = create_queue()
    await queue.flushdb()
    await queue.aclose()
    yield


async def _clear_tables(db: AsyncSession) -> None:
    names = [table.name for table in Base.metadata.sorted_tables]
    names += [f"langgraph.{name}" for name in CHECKPOINT_TABLES]
    tables = ", ".join(names)
    # Superuser-only switch that disables triggers, needed to clear the append-only audit log.
    await db.execute(text("SET LOCAL session_replication_role = replica"))
    await db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await db.commit()


@pytest.fixture(scope="session")
async def running_app() -> AsyncIterator[None]:
    async with app.router.lifespan_context(app):
        yield


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client(running_app: None) -> AsyncIterator[AsyncClient]:
    async with _new_client() as client:
        yield client


@pytest.fixture
async def login(running_app: None) -> AsyncIterator[Login]:
    """Return a function giving a separate logged-in client for each demo user."""
    clients: list[AsyncClient] = []

    async def _login(name: str) -> AsyncClient:
        client = _new_client()
        clients.append(client)
        response = await client.post(
            "/api/v1/auth/login", json={"email": email(name), "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return client

    yield _login
    for client in clients:
        await client.aclose()


def _new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def email(name: str) -> str:
    return f"{name}@procureflow.example"


async def get_user(db: AsyncSession, name: str) -> User:
    return (await db.scalars(select(User).where(User.email == email(name)))).one()
