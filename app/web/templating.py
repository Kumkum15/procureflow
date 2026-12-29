from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request, Response
from fastapi.templating import Jinja2Templates

from app.domain.fiscal_year import IST
from app.domain.money import format_rupees
from app.models import User

FOLDER = Path(__file__).parent
# Jinja escapes every value in .html templates, so user and supplier text cannot add HTML.
templates = Jinja2Templates(directory=FOLDER / "templates")


def _label(value: str) -> str:
    return value.replace("_", " ").capitalize()


def _local_time(value: datetime) -> str:
    return value.astimezone(IST).strftime("%d %b %Y, %H:%M")


def _readable(details: dict[str, Any]) -> list[tuple[str, str]]:
    """Turn stored audit details into labels and values a person can read."""
    rows = []
    for name, value in details.items():
        if isinstance(value, dict):
            rows += [(f"{_label(name)}: {label}", text) for label, text in _readable(value)]
        elif isinstance(value, list):
            rows.append((_label(name), ", ".join(map(_label, value)) or "None"))
        elif name.endswith("_paise"):
            rows.append((_label(name.removesuffix("_paise")), format_rupees(value)))
        else:
            rows.append((_label(name), str(value)))
    return rows


templates.env.filters |= {
    "rupees": format_rupees,
    "label": _label,
    "local_time": _local_time,
    "readable": _readable,
}


def render(
    request: Request, name: str, user: User, status_code: int = 200, **context: Any
) -> Response:
    context |= {"user": user, "csrf_token": request.state.csrf_token}
    return templates.TemplateResponse(request, name, context)


def is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def redirect(path: str) -> Response:
    """Tell HTMX to open another page."""
    return Response(headers={"HX-Redirect": path})
