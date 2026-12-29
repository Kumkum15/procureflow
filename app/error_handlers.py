"""Turn exceptions into JSON for the API, or into a readable message for web pages."""

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.state_machine import InvalidTransition
from app.errors import AppError, Conflict, TooManyRequests
from app.web.errors import error_page, is_web_page


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(InvalidTransition, _invalid_transition)
    app.add_exception_handler(RequestValidationError, _invalid_input)


async def _app_error(request: Request, error: AppError) -> Response:
    response = _describe(request, error)
    if isinstance(error, TooManyRequests):
        response.headers["Retry-After"] = str(error.retry_after_seconds)
    return response


def _describe(request: Request, error: AppError) -> Response:
    if is_web_page(request):
        return error_page(request, error.status_code, error.message)
    return JSONResponse(
        status_code=error.status_code,
        content={"error": {"code": error.code, "message": error.message}},
    )


async def _invalid_transition(request: Request, error: InvalidTransition) -> Response:
    return await _app_error(request, Conflict(error.message))


async def _invalid_input(request: Request, error: RequestValidationError) -> Response:
    if not is_web_page(request):
        return await request_validation_exception_handler(request, error)
    problems = [
        f"{str(item['loc'][-1]).replace('_', ' ').capitalize()}: "
        f"{item['msg'].removeprefix('Value error, ')}."
        for item in error.errors()
    ]
    return error_page(request, 422, " ".join(problems))
