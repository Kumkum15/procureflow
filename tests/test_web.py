import re

import pytest
from fastapi.routing import APIRoute
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm.mock import MockLLM
from app.agent.runner import advance_request
from app.main import app, web
from app.models import Invoice, PurchaseOrder, PurchaseRequest
from tests.conftest import PASSWORD, Login, email
from tests.helpers import make_pending_request
from tests.test_agent import open_graph
from tests.test_invoices import make_order

HTMX = {"HX-Request": "true"}
PUBLIC = {("GET", "/api/v1/health"), ("POST", "/api/v1/auth/login"), ("GET", "/login"),
          ("POST", "/login"), ("GET", "/")}  # fmt: skip


def protected_routes(*methods: str) -> list[tuple[str, str]]:
    found = [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    ]
    # Web pages are left out of the API schema, so they come from their router.
    found += [
        (method, route.path)
        for route in web.router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    ]
    filled = {(method, re.sub(r"{\w+}", "1", path)) for method, path in found}
    return sorted(route for route in filled - PUBLIC if route[0] in methods)


def is_refused(response: Response) -> bool:
    return response.status_code == 401 or "/login" in (
        response.headers.get("location"),
        response.headers.get("hx-redirect"),
    )


async def advance(request_id: int) -> None:
    async with open_graph(MockLLM()) as graph:
        await advance_request(graph, request_id)


def test_route_scan_finds_the_app() -> None:
    routes = protected_routes("GET", "POST", "PATCH")
    assert len(routes) > 25
    assert ("POST", "/api/v1/requests/1/decision") in routes
    assert ("POST", "/requests/1/decision") in routes


@pytest.mark.parametrize("route", protected_routes("GET", "POST", "PATCH"), ids=" ".join)
async def test_every_endpoint_needs_login(client: AsyncClient, route: tuple[str, str]) -> None:
    method, path = route
    assert is_refused(await client.request(method, path))


@pytest.mark.parametrize("route", protected_routes("POST", "PATCH"), ids=" ".join)
async def test_every_change_needs_a_csrf_token(login: Login, route: tuple[str, str]) -> None:
    client = await login("manager")
    del client.headers["X-CSRF-Token"]
    response = await client.request(*route)
    assert response.status_code == 403
    assert "CSRF" in response.text


async def test_login_page_flow(client: AsyncClient) -> None:
    page = await client.get("/requests")
    assert (page.status_code, page.headers["location"]) == (303, "/login")
    form = {"email": email("employee"), "password": PASSWORD}
    assert (await client.post("/login", data=form)).status_code == 403  # another site's form

    wrong = await client.post("/login", data=form | {"password": "nope"}, headers=HTMX)
    assert wrong.status_code == 401
    assert "Incorrect email or password" in wrong.text

    done = await client.post("/login", data=form, headers=HTMX)
    assert done.headers["hx-redirect"] == "/requests"
    assert "Asha Employee" in (await client.get("/requests")).text


async def test_logout(login: Login) -> None:
    client = await login("employee")
    assert (await client.post("/logout", headers=HTMX)).headers["hx-redirect"] == "/login"
    assert (await client.get("/requests")).status_code == 303


async def test_whole_journey_through_the_pages(login: Login, db: AsyncSession) -> None:
    employee, manager = await login("employee"), await login("manager")
    finance = await login("finance")
    created = await employee.post("/requests", data={"text": "2 laptops"}, headers=HTMX)
    url = created.headers["hx-redirect"]
    working = await employee.get(url)
    assert 'hx-trigger="every 1s"' in working.text
    await advance(int(url.split("/")[-1]))

    ready = await employee.get(url, headers=HTMX)
    assert "<html" not in ready.text  # HTMX gets only the panel
    assert "Recommended: SwiftServe IT" in ready.text
    assert "Your decision" not in ready.text
    page = (await manager.get(url)).text
    assert "Your decision" in page
    assert "hx-trigger" not in page  # refreshing would wipe a half-typed comment

    decision = {"decision": "approved", "comment": "Go ahead"}
    approved = await manager.post(f"{url}/decision", data=decision, headers=HTMX)
    assert "Approved by Ravi Manager" in approved.text
    order = (await db.scalars(select(PurchaseOrder))).one()

    order_url = f"/purchase-orders/{order.id}"
    assert "Enter an invoice" in (await finance.get(order_url)).text
    assert "Enter an invoice" not in (await employee.get(order_url)).text
    form = {
        "supplier_id": order.supplier_id,
        "invoice_number": "A1",
        "quantity": 3,
        "unit_price": "59,800",
        "total": "₹1,79,400",
    }
    saved = await finance.post(f"{order_url}/invoices", data=form, headers=HTMX)
    invoice = (await finance.get(saved.headers["hx-redirect"])).text
    assert "Mismatched" in invoice
    assert "₹1,19,600" in invoice
    assert "₹1,79,400" in invoice
    assert "Quantity, Total" in (await finance.get("/invoices")).text
    audit_page = (await (await login("admin")).get("/audit-logs")).text
    assert "Invoice entered" in audit_page
    assert "Quantity, Total" in audit_page
    assert "₹1,19,600" in audit_page


async def test_question_can_be_answered_on_the_page(login: Login) -> None:
    employee = await login("employee")
    created = await employee.post("/requests", data={"text": "laptops"}, headers=HTMX)
    url = created.headers["hx-redirect"]
    await advance(int(url.split("/")[-1]))
    assert "How many do you need?" in (await employee.get(url)).text
    assert "Your answer" not in (await (await login("manager")).get(url)).text
    answered = await employee.post(f"{url}/answer", data={"answer": "4"}, headers=HTMX)
    assert "Processing" in answered.text


async def test_manager_sees_no_decision_form_for_own_request(
    login: Login, db: AsyncSession
) -> None:
    request_id = await make_pending_request(db, requester="manager")
    manager = await login("manager")
    assert "another manager must decide" in (await manager.get(f"/requests/{request_id}")).text
    form = {"decision": "approved", "comment": "me"}
    forced = await manager.post(f"/requests/{request_id}/decision", data=form, headers=HTMX)
    assert forced.status_code == 403
    assert forced.headers["hx-retarget"] == "#flash"


async def test_untrusted_text_is_escaped(login: Login) -> None:
    employee = await login("employee")
    attack = "<script>alert(1)</script>"
    created = await employee.post("/requests", data={"text": attack}, headers=HTMX)
    for path in ("/requests", created.headers["hx-redirect"]):
        text = (await employee.get(path)).text
        assert attack not in text
        assert "&lt;script&gt;" in text


@pytest.mark.parametrize(
    ("user", "path", "status"),
    [
        ("employee", "/invoices", 403),
        ("manager", "/invoices", 403),
        ("employee", "/budgets", 403),
        ("finance", "/audit-logs", 403),
        ("ops.manager", "/requests/1", 404),
        ("ops.manager", "/purchase-orders/1", 404),
        ("manager", "/requests/1", 200),
        ("manager", "/budgets", 200),
        ("admin", "/invoices", 200),
    ],
)
async def test_page_permissions(
    login: Login, db: AsyncSession, user: str, path: str, status: int
) -> None:
    await make_order(db)
    assert (await (await login(user)).get(path)).status_code == status


async def test_bad_form_input_gives_a_readable_message(login: Login, db: AsyncSession) -> None:
    order = await make_order(db)
    form = {
        "supplier_id": order.supplier_id,
        "invoice_number": "A1",
        "quantity": 2,
        "unit_price": "cheap",
        "total": "5",
    }
    finance = await login("finance")
    response = await finance.post(f"/purchase-orders/{order.id}/invoices", data=form, headers=HTMX)
    assert response.status_code == 422
    assert "Unit price: enter an amount in rupees" in response.text
    assert await db.scalar(select(func.count()).select_from(Invoice)) == 0


async def test_pages_have_security_headers(client: AsyncClient) -> None:
    page = await client.get("/login")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert (await client.get("/static/style.css")).status_code == 200
    assert (await client.get("/static/htmx-2.0.8.min.js")).status_code == 200


async def test_finance_cannot_create_requests(login: Login, db: AsyncSession) -> None:
    finance = await login("finance")
    response = await finance.post("/requests", data={"text": "2 laptops"}, headers=HTMX)
    assert response.status_code == 403
    assert await db.scalar(select(func.count()).select_from(PurchaseRequest)) == 0
    assert "What do you need?" not in (await finance.get("/requests")).text
