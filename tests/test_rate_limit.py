import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.main import app
from app.models import PurchaseRequest
from app.queue import create_queue
from tests.conftest import PASSWORD, Login, email

LOGIN = "/api/v1/auth/login"
REQUESTS = "/api/v1/requests"
HTMX = {"HX-Request": "true"}


def client_from(address: str) -> AsyncClient:
    transport = ASGITransport(app=app, client=(address, 1234))
    return AsyncClient(transport=transport, base_url="http://test")


async def test_one_address_cannot_keep_guessing(running_app: None) -> None:
    limit = get_settings().login_limit_per_minute
    async with client_from("10.0.0.1") as attacker, client_from("10.0.0.2") as other:
        for number in range(limit):
            body = {"email": f"user{number}@example.com", "password": "guess"}
            assert (await attacker.post(LOGIN, json=body)).status_code == 401
        good = {"email": email("employee"), "password": PASSWORD}
        blocked = await attacker.post(LOGIN, json=good)
        assert blocked.status_code == 429
        assert 1 <= int(blocked.headers["retry-after"]) <= 60
        assert "Too many attempts" in blocked.json()["error"]["message"]
        assert (await other.post(LOGIN, json=good)).status_code == 200


async def test_many_addresses_cannot_attack_one_account(running_app: None) -> None:
    limit = get_settings().login_limit_per_minute
    statuses = []
    for number in range(limit + 1):
        # Changing the letter case must not start a new counter.
        name = email("employee").upper() if number % 2 else email("employee")
        async with client_from(f"10.0.1.{number}") as client:
            response = await client.post(LOGIN, json={"email": name, "password": "guess"})
            statuses.append(response.status_code)
    assert statuses == [401] * limit + [429]


async def test_login_page_has_the_same_limit(running_app: None) -> None:
    form = {"email": email("employee"), "password": "guess"}
    async with client_from("10.0.2.1") as client:
        for _ in range(get_settings().login_limit_per_minute):
            await client.post(LOGIN, json=form)
        blocked = await client.post("/login", data=form, headers=HTMX)
    assert blocked.status_code == 429
    assert "Too many attempts" in blocked.text


async def test_ai_limit_is_per_user_and_covers_api_and_pages(
    login: Login, db: AsyncSession
) -> None:
    employee, manager = await login("employee"), await login("manager")
    limit = get_settings().ai_limit_per_minute
    for _ in range(limit):
        assert (await employee.post(REQUESTS, json={"text": "2 laptops"})).status_code == 202

    assert (await employee.post(REQUESTS, json={"text": "2 laptops"})).status_code == 429
    page = await employee.post("/requests", data={"text": "2 laptops"}, headers=HTMX)
    assert page.status_code == 429
    answer = await employee.post(f"{REQUESTS}/1/answer", json={"answer": "2"})
    assert answer.status_code == 429
    assert await db.scalar(select(func.count()).select_from(PurchaseRequest)) == limit
    assert (await manager.post(REQUESTS, json={"text": "2 laptops"})).status_code == 202
    assert (await employee.get(REQUESTS)).status_code == 200  # reading is not limited


async def test_counters_always_expire(login: Login) -> None:
    await login("employee")
    redis = create_queue()
    keys = await redis.keys("rate:*")
    assert len(keys) == 2
    assert not any(b"employee" in key for key in keys)
    assert all([0 < await redis.ttl(key) <= 60 for key in keys])
    await redis.aclose()


async def test_login_still_works_when_redis_is_down(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def redis_is_down(*_: object, **__: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr("arq.connections.ArqRedis.pipeline", redis_is_down)
    body = {"email": email("employee"), "password": PASSWORD}
    assert (await client.post(LOGIN, json=body)).status_code == 200
