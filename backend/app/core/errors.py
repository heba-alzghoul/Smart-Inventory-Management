from typing import Any

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException


def error_response(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
        }
    }
    if details is not None:
        payload["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=payload, headers=headers)


def api_exception(
    status_code: int,
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        detail["details"] = details
    return HTTPException(status_code=status_code, detail=detail, headers=headers)


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    del request
    errors = [
        {
            key: value
            for key, value in item.items()
            if key not in {"input", "ctx", "url"}
        }
        for item in exc.errors()
    ]
    return error_response(
        code="VALIDATION_ERROR",
        message="The request contains invalid values.",
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        details={"errors": errors},
    )


async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    del request
    fallback = {
        status.HTTP_400_BAD_REQUEST: ("BAD_REQUEST", "The request could not be processed."),
        status.HTTP_401_UNAUTHORIZED: (
            "UNAUTHORIZED",
            "Authentication is required or the token is invalid.",
        ),
        status.HTTP_403_FORBIDDEN: (
            "FORBIDDEN",
            "You do not have permission to perform this operation.",
        ),
        status.HTTP_404_NOT_FOUND: (
            "NOT_FOUND",
            "The requested resource was not found.",
        ),
        status.HTTP_409_CONFLICT: ("CONFLICT", "The request conflicts with current state."),
    }
    default_code, default_message = fallback.get(
        exc.status_code,
        ("HTTP_ERROR", "The request could not be completed."),
    )
    detail = exc.detail
    if isinstance(detail, dict):
        code = detail.get("code", default_code)
        message = detail.get("message", default_message)
        details = detail.get("details")
    else:
        code = default_code
        message = default_message
        details = None

    return error_response(
        code=code,
        message=message,
        status_code=exc.status_code,
        details=details,
        headers=exc.headers,
    )
