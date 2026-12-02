from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette import status


def error_response(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
        }
    }
    if details is not None:
        payload["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=payload)


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    del request
    return error_response(
        code="VALIDATION_ERROR",
        message="The request contains invalid values.",
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        details={"errors": exc.errors(include_url=False)},
    )


async def not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    del request, exc
    return error_response(
        code="NOT_FOUND",
        message="The requested resource was not found.",
        status_code=status.HTTP_404_NOT_FOUND,
    )
