from fastapi import APIRouter, Response, status

from app.dependencies import CurrentUser, Db
from app.models import User
from app.schemas.auth import LoginInput, LoginOut, UserOut
from app.services.auth import authenticate
from app.session import end_session, start_session

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(credentials: LoginInput, response: Response, db: Db) -> LoginOut:
    user = await authenticate(db, credentials.email, credentials.password)
    csrf_token = start_session(response, user)
    return LoginOut(user=UserOut.model_validate(user), csrf_token=csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, _: CurrentUser) -> None:
    end_session(response)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
