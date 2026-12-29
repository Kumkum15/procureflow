import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from tests.conftest import Login


async def test_supplier_list_and_quotes(login: Login) -> None:
    client = await login("employee")
    body = (await client.get("/api/v1/suppliers", params={"limit": 2})).json()
    assert body["total"] == 6
    assert [s["name"] for s in body["items"]] == ["BharatByte Supplies", "ComfortWorks Furniture"]

    quotes = (await client.get(f"/api/v1/suppliers/{body['items'][0]['id']}/quotes")).json()
    assert {q["product_name"] for q in quotes["items"]} == {"ByteBook Pro", "ByteView 24"}
    assert (await client.get("/api/v1/suppliers/999/quotes")).status_code == 404


async def test_suppliers_need_login(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/suppliers")).status_code == 401


async def test_admin_can_change_a_quote_and_it_is_audited(login: Login, db: AsyncSession) -> None:
    admin = await login("admin")
    response = await admin.patch("/api/v1/quotes/1", json={"unit_price_paise": 123})
    assert (response.status_code, response.json()["unit_price_paise"]) == (200, 123)
    log = (await db.scalars(select(AuditLog).where(AuditLog.action == "quote_updated"))).one()
    assert log.details["after"] == {"unit_price_paise": 123}
    assert (await admin.patch("/api/v1/quotes/999", json={"notes": ""})).status_code == 404


@pytest.mark.parametrize("user", ["employee", "manager", "finance"])
async def test_only_admin_can_change_quotes(login: Login, user: str) -> None:
    client = await login(user)
    response = await client.patch("/api/v1/quotes/1", json={"unit_price_paise": 1})
    assert response.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"unit_price_paise": 0},
        {"unit_price_paise": 99.5},
        {"unit_price_paise": "99"},
        {"unit_price_paise": None},
        {"delivery_days": -1},
        {"supplier_id": 2},
    ],
)
async def test_bad_quote_changes_are_rejected(login: Login, body: dict[str, object]) -> None:
    assert (await (await login("admin")).patch("/api/v1/quotes/1", json=body)).status_code == 422
