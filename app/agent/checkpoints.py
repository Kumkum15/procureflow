"""Where paused runs are stored. Run this module once per deployment to create the tables."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import make_url

from app.config import get_settings

# LangGraph owns these tables, so they stay out of the schema that Alembic manages.
SCHEMA = "langgraph"
CONNECTION_OPTIONS = {
    "autocommit": True,
    "prepare_threshold": 0,
    "row_factory": dict_row,
    "options": f"-c search_path={SCHEMA}",
}


def _dsn() -> str:
    url = make_url(get_settings().database_url).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


@asynccontextmanager
async def open_checkpointer() -> AsyncIterator[AsyncPostgresSaver]:
    async with AsyncConnectionPool(
        _dsn(), kwargs=CONNECTION_OPTIONS, min_size=1, max_size=5, open=False
    ) as pool:
        yield AsyncPostgresSaver(pool)


async def create_tables() -> None:
    async with await psycopg.AsyncConnection.connect(_dsn(), **CONNECTION_OPTIONS) as connection:
        await connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        await AsyncPostgresSaver(connection).setup()


if __name__ == "__main__":
    asyncio.run(create_tables())
