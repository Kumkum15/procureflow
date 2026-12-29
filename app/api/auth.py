from fastapi import APIRouter, Response, status

from app.config import get_settings
from app.dependencies import ACCESS_COOKIE, CSRF_COOKIE, CurrentUser, Db
from app.models import User
from app.schemas.auth import LoginInput, LoginOut, UserOut
from app.security import create_access_token
from app.services.auth import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(credentials: LoginInput, response: Response, db: Db) -> LoginOut:
    user = await authenticate(db, credentials.email, credentials.password)
    token, csrf_token = create_access_token(user.id)
    _set_cookie(response, ACCESS_COOKIE, token, http_only=True)
    # Readable by the page, which must send it back in a header.
    _set_cookie(response, CSRF_COOKIE, csrf_token, http_only=False)
    return LoginOut(user=UserOut.model_validate(user), csrf_token=csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, _: CurrentUser) -> None:
    response.delete_cookie(ACCESS_COOKIE)
    response.delete_cookie(CSRF_COOKIE)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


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
