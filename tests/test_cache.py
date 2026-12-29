import pytest
from pydantic import BaseModel
from redis.exceptions import ConnectionError as RedisConnectionError

from app.cache import cached_json, invalidate_suppliers
from app.config import get_settings
from app.queue import create_queue
from tests.conftest import Login
from tests.test_requests import count_queries

SUPPLIERS = "/api/v1/suppliers"
QUOTES = "/api/v1/suppliers/1/quotes"


def supplier_queries(statements: list[str]) -> int:
    return sum("FROM supplier" in statement for statement in statements)


@pytest.mark.parametrize("url", [SUPPLIERS, QUOTES])
async def test_second_read_comes_from_the_cache(login: Login, url: str) -> None:
    client = await login("employee")
    with count_queries() as first_queries:
        first = await client.get(url)
    with count_queries() as second_queries:
        second = await client.get(url)
    assert supplier_queries(first_queries) > 0
    assert supplier_queries(second_queries) == 0
    assert first.json() == second.json()
    assert second.headers["content-type"] == "application/json"


async def test_each_page_is_cached_separately(login: Login) -> None:
    client = await login("employee")
    pages = [(await client.get(SUPPLIERS, params={"limit": 1, "offset": n})).json() for n in (0, 1)]
    assert pages[0]["items"] != pages[1]["items"]


async def test_changing_a_quote_is_visible_at_once(login: Login) -> None:
    admin, employee = await login("admin"), await login("employee")
    quote = (await employee.get(QUOTES)).json()["items"][0]
    change = {"unit_price_paise": quote["unit_price_paise"] + 100}
    await admin.patch(f"/api/v1/quotes/{quote['id']}", json=change)
    assert (await employee.get(QUOTES)).json()["items"][0]["unit_price_paise"] == (
        change["unit_price_paise"]
    )


async def test_cached_data_still_needs_login(login: Login) -> None:
    client = await login("employee")
    await client.get(SUPPLIERS)
    client.cookies.clear()
    assert (await client.get(SUPPLIERS)).status_code == 401


async def test_missing_supplier_is_not_cached(login: Login) -> None:
    client = await login("employee")
    for _ in range(2):
        assert (await client.get("/api/v1/suppliers/999/quotes")).status_code == 404


class Price(BaseModel):
    value: int


async def test_slow_reader_cannot_bring_back_old_data() -> None:
    redis = create_queue()

    async def load_old_price_while_it_changes() -> Price:
        await invalidate_suppliers(redis)  # an admin commits a new price during this read
        return Price(value=1)

    async def load_new_price() -> Price:
        return Price(value=2)

    await cached_json(redis, "price", load_old_price_while_it_changes)
    assert await cached_json(redis, "price", load_new_price) == '{"value":2}'
    assert all([0 < await redis.ttl(key) <= 300 for key in await redis.keys("cache:suppliers:*:*")])
    await redis.aclose()


async def test_cache_can_be_switched_off(login: Login, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "cache_enabled", False)
    client = await login("employee")
    await client.get(SUPPLIERS)
    with count_queries() as queries:
        await client.get(SUPPLIERS)
    assert supplier_queries(queries) > 0


async def test_reads_work_when_redis_is_down(login: Login, monkeypatch: pytest.MonkeyPatch) -> None:
    client = await login("employee")

    async def redis_is_down(*_: object, **__: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr("arq.connections.ArqRedis.get", redis_is_down)
    assert (await client.get(SUPPLIERS)).json()["total"] == 6
