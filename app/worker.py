"""Background worker. Start it with: arq app.worker.WorkerSettings"""

from contextlib import AsyncExitStack
from typing import Any

from arq import cron, func
from arq.connections import RedisSettings

from app.agent.checkpoints import open_checkpointer
from app.agent.graph import build_graph
from app.agent.llm.factory import create_llm
from app.agent.runner import advance_request
from app.config import get_settings
from app.db import SessionLocal, engine
from app.queue import ADVANCE_JOB, enqueue_advance
from app.services.progress import find_lost_runs


async def startup(ctx: dict[str, Any]) -> None:
    ctx["resources"] = AsyncExitStack()
    checkpointer = await ctx["resources"].enter_async_context(open_checkpointer())
    ctx["graph"] = build_graph(create_llm(get_settings()), checkpointer)


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["resources"].aclose()
    await engine.dispose()


async def advance(ctx: dict[str, Any], request_id: int) -> None:
    await advance_request(ctx["graph"], request_id)


async def recover_lost_runs(ctx: dict[str, Any]) -> None:
    async with SessionLocal() as db:
        request_ids = await find_lost_runs(db)
    for request_id in request_ids:
        await enqueue_advance(ctx["redis"], request_id)


class WorkerSettings:
    functions = [func(advance, name=ADVANCE_JOB)]
    cron_jobs = [cron(recover_lost_runs, second=0)]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    on_startup = startup
    on_shutdown = shutdown
    # Each job uses two database connections, and the pool allows 15.
    max_jobs = 5
    job_timeout = 120
    keep_result = 0
