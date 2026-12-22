"""One error shape for the whole API: {code, message, detail}. `detail` stays for old clients."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    413: "too_large",
    415: "unsupported_type",
    422: "invalid",
    429: "too_many_requests",
    503: "unavailable",
}


def _field(location: tuple[Any, ...]) -> str:
    return ".".join(str(part) for part in location if part != "body")


async def http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    code, message = CODES.get(exc.status_code, "error"), "Request failed"
    if isinstance(exc.detail, str):
        message = exc.detail
    elif isinstance(exc.detail, dict):  # a route that gives its own code and message
        code = str(exc.detail.get("code", code)).lower()
        message = str(exc.detail.get("message", message))
    body = {"code": code, "message": message, "detail": exc.detail}
    return JSONResponse(jsonable_encoder(body), exc.status_code, headers=exc.headers)


async def validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    message = "; ".join(
        f"{_field(error['loc'])}: {error['msg']}" if _field(error["loc"]) else error["msg"]
        for error in errors
    )
    body = {"code": "invalid", "message": message or "Invalid request", "detail": errors}
    return JSONResponse(jsonable_encoder(body), 422)


def install(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
