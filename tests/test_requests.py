from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import engine
from app.domain.enums import Category, RequestStatus
from app.domain.state_machine import InvalidTransition
from app.models import AuditLog, PurchaseRequest, Supplier
from app.services.analysis import AnalysisFailed, analyse_request, fail_request
from app.services.requests import create_request
from tests.conftest import Login, get_user
from tests.helpers import make_pending_request, set_details

REQUESTS = "/api/v1/requests"


async def test_create_request_returns_202_and_is_audited(login: Login, db: AsyncSession) -> None:
    employee = await login("employee")
    response = await employee.post(REQUESTS, json={"text": "  20 laptops  "})

    assert response.status_code == 202
    assert response.json()["status"] == "processing"
    detail = (await employee.get(f"{REQUESTS}/{response.json()['id']}")).json()
    assert (detail["text"], detail["department"]) == ("20 laptops", "Engineering")
    log = await db.scalar(select(AuditLog).where(AuditLog.action == "request_created"))
    assert log.entity_id == response.json()["id"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"text": "   "},
        {"text": "x" * 1001},
        {"text": "bad\x00text"},
        {"text": "ok", "status": "approved"},
    ],
)
async def test_bad_request_input_is_rejected(login: Login, body: dict[str, str]) -> None:
    assert (await (await login("employee")).post(REQUESTS, json=body)).status_code == 422


@pytest.mark.parametrize(
    ("user", "status"), [("employee", 202), ("manager", 202), ("finance", 403), ("admin", 403)]
)
async def test_who_can_create_requests(login: Login, user: str, status: int) -> None:
    response = await (await login(user)).post(REQUESTS, json={"text": "2 monitors"})
    assert response.status_code == status


@pytest.mark.parametrize(
    ("viewer", "visible"),
    [
        ("employee", True),
        ("manager", True),
        ("finance", True),
        ("admin", True),
        ("ops.employee", False),
        ("ops.manager", False),
    ],
)
async def test_who_can_see_a_request(
    login: Login, db: AsyncSession, viewer: str, visible: bool
) -> None:
    request_id = await make_pending_request(db)
    client = await login(viewer)
    detail = await client.get(f"{REQUESTS}/{request_id}")
    listed = (await client.get(REQUESTS)).json()

    assert detail.status_code == (200 if visible else 404)
    assert listed["total"] == int(visible)


async def test_employee_cannot_see_a_colleagues_request(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db, requester="manager")
    assert (await (await login("employee")).get(f"{REQUESTS}/{request_id}")).status_code == 404


async def test_list_filters_and_paginates(login: Login, db: AsyncSession) -> None:
    pending = [await make_pending_request(db, quantity=1) for _ in range(3)]
    await create_request(db, await get_user(db, "employee"), "still processing")
    client = await login("manager")

    params = {"status": "pending_approval", "limit": 2}
    body = (await client.get(REQUESTS, params=params)).json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == pending[:0:-1]


@pytest.mark.parametrize("bad_id", [0, 2**31, "abc"])
async def test_impossible_ids_are_rejected(login: Login, bad_id: object) -> None:
    assert (await (await login("employee")).get(f"{REQUESTS}/{bad_id}")).status_code == 422


async def test_request_list_has_no_n_plus_1_queries(login: Login, db: AsyncSession) -> None:
    client = await login("finance")
    await make_pending_request(db, "employee", quantity=1)
    with count_queries() as one_row:
        await client.get(REQUESTS)
    for requester in ("manager", "manager2", "ops.employee"):
        await make_pending_request(db, requester, quantity=1)
    with count_queries() as four_rows:
        assert len((await client.get(REQUESTS)).json()["items"]) == 4
    assert len(one_row) == len(four_rows) > 0


async def test_recommendation_contents(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db)
    body = (await (await login("employee")).get(f"{REQUESTS}/{request_id}")).json()

    assert body["status"] == "pending_approval"
    rec = body["recommendation"]
    assert rec["supplier"] == "SwiftServe IT"
    assert rec["alternative_supplier"] == "TechNova Distributors"
    assert rec["total_paise"] == 20 * 59_800 * 100
    # ValueKart is cheaper but needs 21 days, so it never enters the ranking.
    assert "ValueKart Wholesale" not in [score["supplier"] for score in rec["scores"]]
    assert ["High-value" in risk for risk in rec["risks"]] == [True]


async def test_over_budget_is_a_warning_during_analysis(login: Login, db: AsyncSession) -> None:
    request_id = await make_pending_request(db, requester="ops.employee")
    body = (await (await login("ops.manager")).get(f"{REQUESTS}/{request_id}")).json()
    assert any("Over budget" in risk for risk in body["recommendation"]["risks"])


@pytest.mark.parametrize(
    ("quantity", "max_price", "days", "message"),
    [
        (1, 1000_00, None, "No approved supplier"),
        (1, None, 1, "No approved supplier"),
        (500, None, None, "above the ₹50,00,000 limit"),
    ],
)
async def test_analysis_fails_with_a_clear_reason(
    db: AsyncSession, quantity: int, max_price: int | None, days: int | None, message: str
) -> None:
    request = await create_request(db, await get_user(db, "employee"), "x")
    set_details(request, Category.LAPTOP, quantity, max_price, days)
    with pytest.raises(AnalysisFailed, match=message):
        await analyse_request(db, request)


async def test_unsuitable_suppliers_are_ignored(db: AsyncSession) -> None:
    suppliers = {s.name: s for s in await db.scalars(select(Supplier))}
    suppliers["SwiftServe IT"].is_active = False
    suppliers["TechNova Distributors"].rating = 2
    request = await create_request(db, await get_user(db, "employee"), "x")
    set_details(request)
    names = {s.offer.supplier_name for s in (await analyse_request(db, request)).ranked}
    assert names == {"BharatByte Supplies", "ValueKart Wholesale"}


async def test_failed_request_shows_its_reason(login: Login, db: AsyncSession) -> None:
    request = await create_request(db, await get_user(db, "employee"), "x")
    await fail_request(db, request.id, "No supplier found.")
    body = (await (await login("employee")).get(f"{REQUESTS}/{request.id}")).json()
    assert (body["status"], body["failure_reason"]) == ("failed", "No supplier found.")


async def test_model_refuses_to_skip_approval(db: AsyncSession) -> None:
    request = await create_request(db, await get_user(db, "employee"), "x")
    with pytest.raises(InvalidTransition):
        request.status = RequestStatus.APPROVED
    with pytest.raises(InvalidTransition):
        PurchaseRequest(status=RequestStatus.APPROVED)


@contextmanager
def count_queries() -> Iterator[list[str]]:
    statements: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_: object) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
