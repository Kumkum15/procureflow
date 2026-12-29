from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api import auth, budgets, health, purchase_orders, requests, suppliers
from app.db import engine
from app.domain.state_machine import InvalidTransition
from app.errors import AppError, app_error_handler, invalid_transition_handler
from app.queue import create_queue


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.redis = create_queue()
    yield
    await app.state.redis.aclose()
    await engine.dispose()


app = FastAPI(title="ProcureFlow", lifespan=lifespan)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(InvalidTransition, invalid_transition_handler)

api = APIRouter(prefix="/api/v1")
for module in (health, auth, budgets, suppliers, requests, purchase_orders):
    api.include_router(module.router)
app.include_router(api)
