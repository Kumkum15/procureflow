from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AuditLog
from app.security import create_access_token
from tests.conftest import PASSWORD, Login, email, get_user

LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


async def test_login_sets_protected_cookie_and_returns_user(client: AsyncClient) -> None:
    response = await client.post(LOGIN, json={"email": email("employee"), "password": PASSWORD})

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "employee"
    assert "password" not in response.text
    session_cookie = next(
        c for c in response.headers.get_list("set-cookie") if c.startswith("access_token=")
    )
    assert "HttpOnly" in session_cookie
    assert "SameSite=lax" in session_cookie
    assert (await client.get(ME)).json()["email"] == email("employee")


async def test_login_email_is_case_insensitive(client: AsyncClient) -> None:
    body = {"email": f" {email('employee').upper()} ", "password": PASSWORD}
    assert (await client.post(LOGIN, json=body)).status_code == 200


async def test_wrong_password_and_unknown_email_look_the_same(client: AsyncClient) -> None:
    wrong = await client.post(LOGIN, json={"email": email("employee"), "password": "nope"})
    unknown = await client.post(LOGIN, json={"email": email("nobody"), "password": PASSWORD})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


async def test_unexpected_login_fields_are_rejected(client: AsyncClient) -> None:
    body = {"email": email("employee"), "password": PASSWORD, "role": "admin"}
    assert (await client.post(LOGIN, json=body)).status_code == 422


async def test_deactivated_user_loses_access_immediately(login: Login, db: AsyncSession) -> None:
    employee = await login("employee")
    (await get_user(db, "employee")).is_active = False
    await db.commit()

    assert (await employee.get(ME)).status_code == 401
    retry = await employee.post(LOGIN, json={"email": email("employee"), "password": PASSWORD})
    assert retry.status_code == 401


async def test_requests_without_a_token_are_rejected(client: AsyncClient) -> None:
    assert (await client.get(ME)).status_code == 401


async def test_expired_token_is_rejected(client: AsyncClient, db: AsyncSession) -> None:
    user = await get_user(db, "admin")
    token, _ = create_access_token(user.id, now=datetime.now(UTC) - timedelta(hours=2))
    client.cookies.set("access_token", token)
    assert (await client.get(ME)).status_code == 401


@pytest.mark.parametrize("algorithm", ["HS256", "none"])
async def test_forged_token_is_rejected(
    client: AsyncClient, db: AsyncSession, algorithm: str
) -> None:
    user = await get_user(db, "admin")
    claims = {
        "sub": str(user.id),
        "csrf": "x",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    key = "attacker-key-that-is-32-bytes-long!!" if algorithm == "HS256" else ""
    client.cookies.set("access_token", jwt.encode(claims, key, algorithm=algorithm))
    assert (await client.get(ME)).status_code == 401


@pytest.mark.parametrize("csrf_header", [None, "wrong-token"])
async def test_state_change_needs_the_csrf_token(login: Login, csrf_header: str | None) -> None:
    employee = await login("employee")
    del employee.headers["X-CSRF-Token"]
    if csrf_header:
        employee.headers["X-CSRF-Token"] = csrf_header

    response = await employee.post(LOGOUT)

    assert response.status_code == 403
    assert (await employee.get(ME)).status_code == 200


async def test_csrf_token_of_another_user_is_rejected(login: Login) -> None:
    employee, manager = await login("employee"), await login("manager")
    employee.headers["X-CSRF-Token"] = manager.headers["X-CSRF-Token"]
    assert (await employee.post(LOGOUT)).status_code == 403


async def test_logout_clears_the_session(login: Login) -> None:
    employee = await login("employee")
    assert (await employee.post(LOGOUT)).status_code == 204
    assert (await employee.get(ME)).status_code == 401


async def test_logins_are_audited(client: AsyncClient, db: AsyncSession) -> None:
    user = await get_user(db, "employee")
    await client.post(LOGIN, json={"email": email("employee"), "password": PASSWORD})
    await client.post(LOGIN, json={"email": email("employee"), "password": "nope"})
    await client.post(LOGIN, json={"email": email("nobody"), "password": "nope"})

    logs = (await db.scalars(select(AuditLog).order_by(AuditLog.id))).all()
    assert [(log.action, log.actor_id) for log in logs] == [
        ("login_succeeded", user.id),
        ("login_failed", user.id),
        ("login_failed", None),
    ]


async def test_token_lifetime_is_short() -> None:
    assert get_settings().access_token_minutes <= 60


async def test_null_character_in_email_is_rejected(client: AsyncClient) -> None:
    body = {"email": "a\x00b@example.com", "password": PASSWORD}
    assert (await client.post(LOGIN, json=body)).status_code == 422
