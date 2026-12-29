from fastapi import Response

from app.config import get_settings
from app.models import User
from app.security import create_access_token

ACCESS_COOKIE = "access_token"
CSRF_COOKIE = "csrf_token"


def start_session(response: Response, user: User) -> str:
    """Set the login cookies and return the CSRF token."""
    token, csrf_token = create_access_token(user.id)
    _set_cookie(response, ACCESS_COOKIE, token, http_only=True)
    # Readable by the page, which must send it back in a header.
    _set_cookie(response, CSRF_COOKIE, csrf_token, http_only=False)
    return csrf_token


def end_session(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE)
    response.delete_cookie(CSRF_COOKIE)


def _set_cookie(response: Response, name: str, value: str, *, http_only: bool) -> None:
    settings = get_settings()
    response.set_cookie(
        name,
        value,
        max_age=settings.access_token_minutes * 60,
        httponly=http_only,
        secure=settings.cookie_secure,
        samesite="lax",
    )
