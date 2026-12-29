from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from app.api import (
    audit_logs,
    auth,
    budgets,
    health,
    invoices,
    purchase_orders,
    requests,
    suppliers,
)
from app.db import engine
from app.error_handlers import add_error_handlers
from app.queue import create_queue
from app.web import routes as web
from app.web.templating import FOLDER

SECURITY_HEADERS = {
    # Only our own files may load. This blocks injected scripts even if escaping ever failed.
    "Content-Security-Policy": (
        "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
# FastAPI's built-in API docs page loads its scripts from a CDN.
DOCS_PATHS = {"/docs", "/redoc"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.redis = create_queue()
    yield
    await app.state.redis.aclose()
    await engine.dispose()


app = FastAPI(title="ProcureFlow", lifespan=lifespan)
add_error_handlers(app)


@app.middleware("http")
async def add_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    if request.url.path not in DOCS_PATHS:
        response.headers.update(SECURITY_HEADERS)
    return response


api = APIRouter(prefix="/api/v1")
for module in (
    health,
    auth,
    budgets,
    suppliers,
    requests,
    purchase_orders,
    invoices,
    audit_logs,
):
    api.include_router(module.router)
app.include_router(api)
app.include_router(web.router)
app.mount("/static", StaticFiles(directory=FOLDER / "static"), name="static")
