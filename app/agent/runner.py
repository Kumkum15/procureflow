import logging
from typing import Any

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from sqlalchemy import text

from app.db import SessionLocal
from app.domain.enums import DECIDED, RequestStatus
from app.models import PurchaseRequest
from app.services.analysis import fail_request

logger = logging.getLogger(__name__)
LOCK_NAMESPACE = 1


async def advance_request(graph: CompiledStateGraph, request_id: int) -> None:
    """Move a request's run as far as it can go: start it, resume it, or do nothing.

    What to do is worked out from the database, so a repeated or late job is harmless.
    """
    async with SessionLocal() as db:
        # Released with this transaction, or by PostgreSQL if the worker dies.
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :id)"),
            {"namespace": LOCK_NAMESPACE, "id": request_id},
        )
        request = await db.get(PurchaseRequest, request_id)
        if request is None or request.status == RequestStatus.FAILED:
            return
        try:
            await _run(graph, request)
        except Exception:
            logger.exception("Agent run failed for request %s", request_id)
            # Failing it, instead of retrying forever, also limits what a bug can cost.
            async with SessionLocal() as fail_db:
                await fail_request(
                    fail_db, request_id, "Something went wrong. Please submit the request again."
                )


async def _run(graph: CompiledStateGraph, request: PurchaseRequest) -> None:
    config = thread_config(request.id)
    snapshot = await graph.aget_state(config)
    if not snapshot.values and not snapshot.next:
        await graph.ainvoke({"request_id": request.id}, config)
    elif snapshot.interrupts:
        if _person_has_replied(snapshot, request):
            await graph.ainvoke(Command(resume=True), config)
    elif snapshot.next:
        # The last worker died between two steps, so continue from its checkpoint.
        await graph.ainvoke(None, config)


def thread_config(request_id: int) -> dict[str, Any]:
    return {"configurable": {"thread_id": f"request-{request_id}"}}


def _person_has_replied(snapshot: StateSnapshot, request: PurchaseRequest) -> bool:
    if snapshot.next == ("wait_for_answer",):
        return request.answer is not None
    return request.status in DECIDED
