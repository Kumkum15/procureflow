from fastapi import Request
from fastapi.responses import JSONResponse

from app.domain.state_machine import InvalidTransition


class AppError(Exception):
    """An expected failure that is safe to show to the user."""

    status_code = 400
    code = "bad_request"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotAuthenticated(AppError):
    status_code = 401
    code = "not_authenticated"


class PermissionDenied(AppError):
    status_code = 403
    code = "permission_denied"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


async def invalid_transition_handler(request: Request, error: InvalidTransition) -> JSONResponse:
    return await app_error_handler(request, Conflict(error.message))


async def app_error_handler(_: Request, error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"error": {"code": error.code, "message": error.message}},
    )
