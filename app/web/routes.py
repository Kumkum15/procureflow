"""HTML pages. They use the same services and permission checks as the JSON API."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import RedirectResponse

from app.api.audit_logs import Admin
from app.api.budgets import BudgetViewer
from app.api.invoices import Finance, InvoiceViewer
from app.api.requests import Approver, Requester
from app.dependencies import CurrentUser, Db, PageParams, PathId, Redis
from app.domain.enums import Role
from app.errors import PermissionDenied
from app.models import PurchaseRequest, User
from app.queue import enqueue_advance
from app.rate_limit import limit_login
from app.schemas.audit import AuditLogOut
from app.schemas.auth import LoginInput
from app.schemas.budget import BudgetOut
from app.schemas.common import Page
from app.schemas.invoice import InvoiceForm, InvoiceOut
from app.schemas.purchase import (
    AnswerInput,
    DecisionInput,
    PurchaseOrderOut,
    RequestDetail,
    RequestInput,
    RequestSummary,
)
from app.services import approvals, audit, budgets, invoices, progress, purchase_orders, requests
from app.services.auth import authenticate
from app.services.suppliers import list_suppliers
from app.session import end_session, start_session
from app.web.templating import is_htmx, redirect, render, templates

MAX_SUPPLIER_CHOICES = 100


def require_htmx(request: Request) -> None:
    # Browsers do not let another site add this header, so it cannot log a victim in.
    if not is_htmx(request):
        raise PermissionDenied("Please use the login form.")


router = APIRouter(include_in_schema=False)


@router.get("/login")
async def login_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "login.html")


@router.post("/login", dependencies=[Depends(require_htmx)])
async def login(
    request: Request, credentials: Annotated[LoginInput, Form()], db: Db, redis: Redis
) -> Response:
    await limit_login(redis, request, credentials.email)
    user = await authenticate(db, credentials.email, credentials.password)
    response = redirect("/requests")
    start_session(response, user)
    return response


@router.post("/logout")
async def logout(_: CurrentUser) -> Response:
    response = redirect("/login")
    end_session(response)
    return response


@router.get("/")
async def home() -> Response:
    return RedirectResponse("/requests", 303)


@router.get("/requests")
async def request_list(request: Request, user: CurrentUser, db: Db, page: PageParams) -> Response:
    rows, total = await requests.list_requests(db, user, None, page.limit, page.offset)
    items = [RequestSummary.from_model(row) for row in rows]
    result = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    return render(request, "requests.html", user, page=result)


@router.post("/requests")
async def create_request(
    form: Annotated[RequestInput, Form()], user: Requester, db: Db, redis: Redis
) -> Response:
    created = await requests.create_request(db, user, form.text)
    await enqueue_advance(redis, created.id)
    return redirect(f"/requests/{created.id}")


@router.get("/requests/{request_id}")
async def request_page(request: Request, request_id: PathId, user: CurrentUser, db: Db) -> Response:
    row = await requests.get_request(db, user, request_id)
    # HTMX asks for only the changing part while the agent is working.
    template = "_request_panel.html" if is_htmx(request) else "request.html"
    return _render_request(request, template, user, row)


@router.post("/requests/{request_id}/answer")
async def answer(
    request: Request,
    request_id: PathId,
    form: Annotated[AnswerInput, Form()],
    user: Requester,
    db: Db,
    redis: Redis,
) -> Response:
    await progress.submit_answer(db, user, request_id, form.answer)
    await enqueue_advance(redis, request_id)
    row = await requests.get_request(db, user, request_id)
    return _render_request(request, "_request_panel.html", user, row)


@router.post("/requests/{request_id}/decision")
async def decide(
    request: Request,
    request_id: PathId,
    form: Annotated[DecisionInput, Form()],
    user: Approver,
    db: Db,
    redis: Redis,
) -> Response:
    await approvals.decide(db, user, request_id, form.decision, form.comment)
    await enqueue_advance(redis, request_id)
    row = await requests.get_request(db, user, request_id)
    return _render_request(request, "_request_panel.html", user, row)


@router.get("/purchase-orders")
async def order_list(request: Request, user: CurrentUser, db: Db, page: PageParams) -> Response:
    rows, total = await purchase_orders.list_purchase_orders(db, user, page.limit, page.offset)
    items = [PurchaseOrderOut.from_model(row) for row in rows]
    result = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    return render(request, "purchase_orders.html", user, page=result)


@router.get("/purchase-orders/{order_id}")
async def order_page(
    request: Request, order_id: PathId, user: CurrentUser, db: Db, page: PageParams
) -> Response:
    order = await purchase_orders.get_purchase_order(db, user, order_id)
    context = {"order": PurchaseOrderOut.from_model(order)}
    if user.role in {Role.FINANCE, Role.ADMIN}:
        rows, total = await invoices.list_invoices(db, page.limit, page.offset, order_id)
        items = [InvoiceOut.from_model(row) for row in rows]
        context["page"] = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    if user.role == Role.FINANCE:
        context["suppliers"], _ = await list_suppliers(db, MAX_SUPPLIER_CHOICES, 0)
    return render(request, "purchase_order.html", user, **context)


@router.post("/purchase-orders/{order_id}/invoices")
async def enter_invoice(
    order_id: PathId, form: Annotated[InvoiceForm, Form()], user: Finance, db: Db
) -> Response:
    invoice = await invoices.enter_invoice(db, user, form.for_order(order_id))
    return redirect(f"/invoices/{invoice.id}")


@router.get("/invoices")
async def invoice_list(request: Request, user: InvoiceViewer, db: Db, page: PageParams) -> Response:
    rows, total = await invoices.list_invoices(db, page.limit, page.offset)
    items = [InvoiceOut.from_model(row) for row in rows]
    result = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    return render(request, "invoices.html", user, page=result)


@router.get("/invoices/{invoice_id}")
async def invoice_page(
    request: Request, invoice_id: PathId, user: InvoiceViewer, db: Db
) -> Response:
    invoice = InvoiceOut.from_model(await invoices.get_invoice(db, invoice_id))
    return render(request, "invoice.html", user, invoice=invoice)


@router.get("/budgets")
async def budget_list(request: Request, user: BudgetViewer, db: Db, page: PageParams) -> Response:
    rows, total = await budgets.list_budgets(db, user, page.limit, page.offset)
    items = [BudgetOut.from_model(row) for row in rows]
    result = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    return render(request, "budgets.html", user, page=result)


@router.get("/audit-logs")
async def audit_page(request: Request, user: Admin, db: Db, page: PageParams) -> Response:
    rows, total = await audit.list_logs(db, page.limit, page.offset)
    items = [AuditLogOut.from_model(row) for row in rows]
    result = Page(items=items, total=total, limit=page.limit, offset=page.offset)
    return render(request, "audit_logs.html", user, page=result)


def _render_request(request: Request, template: str, user: User, row: PurchaseRequest) -> Response:
    return render(
        request,
        template,
        user,
        item=RequestDetail.from_model(row),
        is_requester=row.requester_id == user.id,
        # Only decides what to show. The service checks permission again on submit.
        can_decide=user.role == Role.MANAGER and row.requester_id != user.id,
    )
