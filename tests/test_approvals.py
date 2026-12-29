import asyncio

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.domain.enums import Category, Role
from app.models import ApprovalDecision, AuditLog, Budget, PurchaseOrder, SupplierQuote
from app.services.requests import create_request
from tests.conftest import Login, get_user
from tests.helpers import make_pending_request, wait_for_blocked_queries

LAPTOPS_20 = 20 * 59_800 * 100


async def decide(client: AsyncClient, request_id: int, decision: str = "approved") -> Response:
    return await client.post(
        f"/api/v1/requests/{request_id}/decision", json={"decision": decision, "comment": "ok"}
    )


async def engineering_budget(db: AsyncSession) -> Budget:
    user = await get_user(db, "manager")
    query = select(Budget).where(Budget.department_id == user.department_id)
    return (await db.scalars(query.execution_options(populate_existing=True))).one()


async def count(db: AsyncSession, model: type) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def test_approval_reserves_budget_and_creates_po(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db)
    manager = await login("manager")

    response = await decide(manager, request_id)

    assert (response.status_code, response.json()["status"]) == (200, "approved")
    assert (await engineering_budget(db)).reserved_paise == LAPTOPS_20
    orders = (await manager.get("/api/v1/purchase-orders")).json()["items"]
    assert [(o["request_id"], o["total_paise"]) for o in orders] == [(request_id, LAPTOPS_20)]
    detail = (await manager.get(f"/api/v1/requests/{request_id}")).json()
    assert detail["purchase_order_id"] == orders[0]["id"]
    assert (detail["decision"]["manager"], detail["decision"]["comment"]) == ("Ravi Manager", "ok")
    actions = (await db.scalars(select(AuditLog.action).order_by(AuditLog.id))).all()
    assert actions[-2:] == ["request_approved", "purchase_order_created"]


async def test_rejection_creates_nothing(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db)
    response = await decide(await login("manager"), request_id, "rejected")

    assert (response.status_code, response.json()["status"]) == (200, "rejected")
    assert (await engineering_budget(db)).reserved_paise == 0
    assert await count(db, PurchaseOrder) == 0


@pytest.mark.parametrize(
    ("user", "status"),
    [("employee", 403), ("finance", 403), ("admin", 403), ("ops.manager", 404)],
)
async def test_only_a_manager_of_the_department_can_decide(
    login: Login, db: AsyncSession, user: str, status: int
) -> None:
    request_id = await make_pending_request(db)
    assert (await decide(await login(user), request_id)).status_code == status
    assert await count(db, ApprovalDecision) == 0


@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_manager_cannot_decide_own_request(
    login: Login, db: AsyncSession, decision: str
) -> None:
    request_id = await make_pending_request(db, requester="manager")
    own = await decide(await login("manager"), request_id, decision)
    assert own.status_code == 403
    assert "your own request" in own.json()["error"]["message"]
    assert (await decide(await login("manager2"), request_id, decision)).status_code == 200


async def test_promoted_employee_cannot_approve_old_request(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db)
    (await get_user(db, "employee")).role = Role.MANAGER
    await db.commit()
    assert (await decide(await login("employee"), request_id)).status_code == 403


async def test_request_still_processing_cannot_be_approved(login: Login, db: AsyncSession) -> None:
    request = await create_request(db, await get_user(db, "employee"), "x")
    assert (await decide(await login("manager"), request.id)).status_code == 409


@pytest.mark.parametrize("second", ["approved", "rejected"])
async def test_a_decision_is_final(login: Login, db: AsyncSession, second: str) -> None:
    request_id = await make_pending_request(db)
    manager = await login("manager")
    await decide(manager, request_id)

    assert (await decide(manager, request_id, second)).status_code == 409
    assert await count(db, PurchaseOrder) == 1
    assert (await engineering_budget(db)).reserved_paise == LAPTOPS_20


@pytest.mark.parametrize(("spare_paise", "status"), [(0, 200), (-1, 409)])
async def test_budget_limit_is_exact(
    login: Login, db: AsyncSession, spare_paise: int, status: int
) -> None:
    request_id = await make_pending_request(db)
    (await engineering_budget(db)).total_paise = LAPTOPS_20 + spare_paise
    await db.commit()

    client = await login("manager")
    assert (await decide(client, request_id)).status_code == status
    detail = (await client.get(f"/api/v1/requests/{request_id}")).json()
    # A refused approval must undo everything, leaving the request open.
    assert detail["status"] == ("approved" if status == 200 else "pending_approval")
    assert await count(db, ApprovalDecision) == int(status == 200)


async def test_missing_budget_blocks_approval(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db)
    await db.delete(await engineering_budget(db))
    await db.commit()
    assert (await decide(await login("manager"), request_id)).status_code == 409


async def test_simultaneous_approvals_cannot_overspend(login: Login, db: AsyncSession) -> None:
    first, second = await make_pending_request(db), await make_pending_request(db)
    clients = await login("manager"), await login("manager2")
    (await engineering_budget(db)).total_paise = LAPTOPS_20 * 2 - 1
    await db.commit()

    # Holding the budget row makes both approvals reach it before either can finish.
    async with SessionLocal() as blocker:
        await blocker.execute(select(Budget).with_for_update())
        approvals = [
            asyncio.create_task(decide(client, request_id))
            for client, request_id in zip(clients, (first, second), strict=True)
        ]
        await wait_for_blocked_queries(2)
        await blocker.rollback()
    responses = await asyncio.gather(*approvals)

    assert sorted(r.status_code for r in responses) == [200, 409]
    refused = next(r for r in responses if r.status_code == 409)
    assert "Not enough budget" in refused.json()["error"]["message"]
    assert (await engineering_budget(db)).reserved_paise == LAPTOPS_20
    assert await count(db, PurchaseOrder) == 1


async def test_simultaneous_approval_of_one_request_creates_one_po(
    login: Login, db: AsyncSession
) -> None:
    request_id = await make_pending_request(db, quantity=1)
    clients = await login("manager"), await login("manager2")

    async with SessionLocal() as blocker:
        await blocker.execute(select(Budget).with_for_update())
        approvals = [asyncio.create_task(decide(client, request_id)) for client in clients]
        await wait_for_blocked_queries(2)
        await blocker.rollback()
    responses = await asyncio.gather(*approvals)

    assert sorted(r.status_code for r in responses) == [200, 409]
    assert await count(db, PurchaseOrder) == 1
    assert (await engineering_budget(db)).reserved_paise == 59_800 * 100


async def test_po_uses_the_price_the_manager_saw(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db, quantity=1, category=Category.LAPTOP)
    for quote in await db.scalars(select(SupplierQuote)):
        quote.unit_price_paise *= 2
    await db.commit()
    await decide(await login("manager"), request_id)
    assert (await db.scalars(select(PurchaseOrder))).one().unit_price_paise == 59_800 * 100


@pytest.mark.parametrize("comment", ["", "   ", "x" * 1001])
async def test_comment_is_required(login: Login, db: AsyncSession, comment: str) -> None:
    request_id = await make_pending_request(db)
    response = await (await login("manager")).post(
        f"/api/v1/requests/{request_id}/decision",
        json={"decision": "approved", "comment": comment},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("viewer", "visible"),
    [("employee", True), ("manager", True), ("finance", True), ("admin", True),
     ("ops.employee", False), ("ops.manager", False)],
)  # fmt: skip
async def test_who_can_see_a_purchase_order(
    login: Login, db: AsyncSession, viewer: str, visible: bool
) -> None:
    await decide(await login("manager"), await make_pending_request(db))
    client = await login(viewer)
    assert (await client.get("/api/v1/purchase-orders")).json()["total"] == int(visible)
    order_id = (await db.scalars(select(PurchaseOrder.id))).one()
    detail = await client.get(f"/api/v1/purchase-orders/{order_id}")
    assert detail.status_code == (200 if visible else 404)
