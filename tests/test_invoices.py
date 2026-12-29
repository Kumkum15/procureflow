import asyncio

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.domain.enums import Decision, MismatchType
from app.domain.invoice_matching import Billing, find_mismatches, normalise_invoice_number
from app.domain.money import parse_rupees
from app.models import AuditLog, Invoice, PurchaseOrder, Supplier
from app.services.approvals import decide
from tests.conftest import Login, get_user
from tests.helpers import make_pending_request, wait_for_blocked_queries

INVOICES = "/api/v1/invoices"
UNIT = 59_800 * 100
ORDER = Billing(1, "Right Co", 20, 1000, 20_000)


async def make_order(db: AsyncSession, quantity: int = 2) -> PurchaseOrder:
    request_id = await make_pending_request(db, quantity=quantity)
    await decide(db, await get_user(db, "manager"), request_id, Decision.APPROVED, "ok")
    query = select(PurchaseOrder).where(PurchaseOrder.request_id == request_id)
    return (await db.scalars(query)).one()


def invoice_for(order: PurchaseOrder, **changes: object) -> dict[str, object]:
    return {
        "purchase_order_id": order.id,
        "supplier_id": order.supplier_id,
        "invoice_number": "INV-1",
        "quantity": order.quantity,
        "unit_price_paise": order.unit_price_paise,
        "total_paise": order.total_paise,
    } | changes


def mismatch_types(response: Response) -> list[str]:
    assert response.status_code == 201, response.text
    return [item["type"] for item in response.json()["mismatches"]]


@pytest.mark.parametrize(
    ("invoice", "expected"),
    [
        (ORDER, []),
        (Billing(2, "Wrong Co", 20, 1000, 20_000), [("supplier", "Right Co", "Wrong Co")]),
        (Billing(1, "Right Co", 21, 1000, 20_000), [("quantity", "20", "21")]),
        (Billing(1, "Right Co", 20, 1001, 20_000), [("unit_price", "₹10", "₹10.01")]),
        (Billing(1, "Right Co", 20, 1000, 20_001), [("total", "₹200", "₹200.01")]),
    ],
)
def test_each_difference_is_found(invoice: Billing, expected: list[tuple[str, ...]]) -> None:
    found = find_mismatches(ORDER, invoice, "INV-1", is_duplicate=False)
    assert [(m.type, m.expected, m.actual) for m in found] == expected


def test_all_differences_are_reported_together() -> None:
    wrong = Billing(2, "Wrong Co", 1, 1, 1)
    found = find_mismatches(ORDER, wrong, "INV-1", is_duplicate=True)
    assert [m.type for m in found] == list(MismatchType)


def test_invoice_numbers_are_compared_without_case_or_spacing() -> None:
    assert normalise_invoice_number("  inv   001 ") == "INV 001"


@pytest.mark.parametrize(
    ("text", "paise"), [("59800", 59_800_00), (" ₹59,800.5 ", 59_800_50), ("0.29", 29)]
)
def test_rupee_text_is_exact(text: str, paise: int) -> None:
    assert parse_rupees(text) == paise


@pytest.mark.parametrize("text", ["", "abc", "-5", "1.234", "1e5", "99999999999"])
def test_bad_rupee_text_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="enter an amount"):
        parse_rupees(text)


async def test_matching_invoice_is_saved_and_audited(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    finance = await login("finance")
    response = await finance.post(INVOICES, json=invoice_for(order, invoice_number=" inv-1 "))

    assert mismatch_types(response) == []
    body = response.json()
    assert (body["status"], body["invoice_number"]) == ("matched", "INV-1")
    assert (await finance.get(f"{INVOICES}/{body['id']}")).json() == body
    assert (await finance.get(INVOICES)).json()["items"] == [body]
    log = (await db.scalars(select(AuditLog).where(AuditLog.action == "invoice_entered"))).one()
    assert (log.entity_id, log.details["mismatches"]) == (body["id"], [])


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"quantity": 3}, ["quantity"]),
        ({"unit_price_paise": UNIT + 1}, ["unit_price"]),
        ({"total_paise": 2 * UNIT - 1}, ["total"]),
        ({"quantity": 3, "total_paise": 3 * UNIT}, ["quantity", "total"]),
    ],
)
async def test_mismatches_are_saved(
    login: Login, db: AsyncSession, changes: dict[str, int], expected: list[str]
) -> None:
    order = await make_order(db)
    response = await (await login("finance")).post(INVOICES, json=invoice_for(order, **changes))
    assert mismatch_types(response) == expected
    assert response.json()["status"] == "mismatched"


async def test_wrong_supplier_is_flagged(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    other = await db.scalar(select(Supplier.id).where(Supplier.id != order.supplier_id).limit(1))
    body = invoice_for(order, supplier_id=other)
    assert mismatch_types(await (await login("finance")).post(INVOICES, json=body)) == ["supplier"]


async def test_duplicate_number_is_flagged_every_time(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    finance = await login("finance")
    first = await finance.post(INVOICES, json=invoice_for(order))
    for number in ("INV-1", "inv-1"):
        again = await finance.post(INVOICES, json=invoice_for(order, invoice_number=number))
        assert mismatch_types(again) == ["duplicate_number"]
        assert again.json()["duplicate_of_id"] == first.json()["id"]


async def test_same_number_from_another_supplier_is_not_a_duplicate(
    login: Login, db: AsyncSession
) -> None:
    order = await make_order(db)
    finance = await login("finance")
    await finance.post(INVOICES, json=invoice_for(order))
    other = await db.scalar(select(Supplier.id).where(Supplier.id != order.supplier_id).limit(1))
    second = await finance.post(INVOICES, json=invoice_for(order, supplier_id=other))
    assert "duplicate_number" not in mismatch_types(second)


async def test_simultaneous_copies_give_one_original(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    clients = [await login("finance"), await login("finance")]
    async with SessionLocal() as blocker:
        await blocker.execute(select(Supplier).with_for_update(key_share=True))
        entries = [
            asyncio.create_task(client.post(INVOICES, json=invoice_for(order)))
            for client in clients
        ]
        await wait_for_blocked_queries(2)
        await blocker.rollback()
    results = [mismatch_types(response) for response in await asyncio.gather(*entries)]
    assert sorted(results) == [[], ["duplicate_number"]]


async def test_database_refuses_two_originals(db: AsyncSession) -> None:
    order = await make_order(db)
    user = await get_user(db, "finance")
    for _ in range(2):
        db.add(Invoice(**invoice_for(order), status="matched", entered_by_id=user.id))
    with pytest.raises(IntegrityError, match="uq_invoices_original_number"):
        await db.commit()


@pytest.mark.parametrize(
    ("user", "enter", "read"),
    [("employee", 403, 403), ("manager", 403, 403), ("finance", 201, 200), ("admin", 403, 200)],
)
async def test_invoice_permissions(
    login: Login, db: AsyncSession, user: str, enter: int, read: int
) -> None:
    order = await make_order(db)
    client = await login(user)
    assert (await client.post(INVOICES, json=invoice_for(order))).status_code == enter
    assert (await client.get(INVOICES)).status_code == read


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"purchase_order_id": 999}, 404),
        ({"supplier_id": 999}, 404),
        ({"quantity": 0}, 422),
        ({"unit_price_paise": 1.5}, 422),
        ({"invoice_number": "  "}, 422),
        ({"status": "matched"}, 422),
    ],
)
async def test_bad_invoices_are_rejected(
    login: Login, db: AsyncSession, changes: dict[str, object], status: int
) -> None:
    order = await make_order(db)
    response = await (await login("finance")).post(INVOICES, json=invoice_for(order, **changes))
    assert response.status_code == status
    assert await db.scalar(select(func.count()).select_from(Invoice)) == 0


@pytest.mark.parametrize(
    ("user", "status"), [("employee", 403), ("manager", 403), ("finance", 403), ("admin", 200)]
)
async def test_only_admin_reads_the_audit_log(login: Login, user: str, status: int) -> None:
    assert (await (await login(user)).get("/api/v1/audit-logs")).status_code == status


async def test_audit_log_tells_the_whole_story(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    await (await login("finance")).post(INVOICES, json=invoice_for(order))
    logs = (await (await login("admin")).get("/api/v1/audit-logs")).json()["items"]
    story = [(log["action"], log["actor"]) for log in reversed(logs)]
    assert [entry for entry in story if not entry[0].startswith("login")] == [
        ("request_created", "employee@procureflow.example"),
        ("recommendation_created", None),
        ("request_approved", "manager@procureflow.example"),
        ("purchase_order_created", "manager@procureflow.example"),
        ("invoice_entered", "finance@procureflow.example"),
    ]


async def test_invoice_list_requires_login(client: AsyncClient) -> None:
    assert (await client.get(INVOICES)).status_code == 401
