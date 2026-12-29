from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from redis.asyncio import Redis

from app.api import auth, budgets, health
from app.config import get_settings
from app.db import engine
from app.errors import AppError, app_error_handler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
    yield
    await app.state.redis.aclose()
    await engine.dispose()


app = FastAPI(title="ProcureFlow", lifespan=lifespan)
app.add_exception_handler(AppError, app_error_handler)

api = APIRouter(prefix="/api/v1")
for module in (health, auth, budgets):
    api.include_router(module.router)
app.include_router(api)
