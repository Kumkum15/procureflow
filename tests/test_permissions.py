import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import Role
from tests.conftest import Login, get_user

BUDGETS = "/api/v1/budgets"


@pytest.mark.parametrize(
    ("user", "status"), [("employee", 403), ("manager", 200), ("finance", 200), ("admin", 200)]
)
async def test_budget_access_by_role(login: Login, user: str, status: int) -> None:
    client = await login(user)
    assert (await client.get(BUDGETS)).status_code == status


async def test_budgets_need_login(client: AsyncClient) -> None:
    assert (await client.get(BUDGETS)).status_code == 401


async def test_manager_sees_only_own_department(login: Login) -> None:
    body = (await (await login("ops.manager")).get(BUDGETS)).json()
    assert [budget["department"] for budget in body["items"]] == ["Operations"]
    assert body["total"] == 1


async def test_role_change_applies_to_existing_session(login: Login, db: AsyncSession) -> None:
    client = await login("manager")
    (await get_user(db, "manager")).role = Role.EMPLOYEE
    await db.commit()
    assert (await client.get(BUDGETS)).status_code == 403


async def test_budgets_are_paginated(login: Login) -> None:
    client = await login("finance")
    body = (await client.get(BUDGETS, params={"limit": 2, "offset": 2})).json()
    assert (len(body["items"]), body["total"]) == (1, 3)


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
async def test_page_limits_are_validated(login: Login, params: dict[str, int]) -> None:
    client = await login("finance")
    assert (await client.get(BUDGETS, params=params)).status_code == 422
