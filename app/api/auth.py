from fastapi import APIRouter, Request, Response, status

from app.dependencies import CurrentUser, Db, Redis
from app.models import User
from app.rate_limit import limit_login
from app.schemas.auth import LoginInput, LoginOut, UserOut
from app.services.auth import authenticate
from app.session import end_session, start_session

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(
    credentials: LoginInput, request: Request, response: Response, db: Db, redis: Redis
) -> LoginOut:
    await limit_login(redis, request, credentials.email)
    user = await authenticate(db, credentials.email, credentials.password)
    csrf_token = start_session(response, user)
    return LoginOut(user=UserOut.model_validate(user), csrf_token=csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, _: CurrentUser) -> None:
    end_session(response)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
