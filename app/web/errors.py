from fastapi import Request, Response
from fastapi.responses import RedirectResponse

from app.web.templating import is_htmx, redirect, templates

API_PREFIX = "/api/"


def is_web_page(request: Request) -> bool:
    return not request.url.path.startswith(API_PREFIX)


def error_page(request: Request, status_code: int, message: str) -> Response:
    if status_code == 401 and request.url.path != "/login":
        return redirect("/login") if is_htmx(request) else RedirectResponse("/login", 303)
    context = {"message": message}
    if is_htmx(request):
        # Show the message at the top and leave the rest of the page as it is.
        headers = {"HX-Retarget": "#flash", "HX-Reswap": "innerHTML"}
        return templates.TemplateResponse(
            request, "_flash.html", context, status_code=status_code, headers=headers
        )
    return templates.TemplateResponse(request, "error.html", context, status_code=status_code)
