# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/errors.py
"""Errors of the API: one form for every refusal and failure.

FORM. Every error body is ``{"error": {"class": <class>, "message": <text>}}``
-- the form of comms' sign-in module, so a client of both reads one shape. A
program reads ``class``; ``message`` is for a person and is never parsed. When
what a person entered cannot be taken, and then alone, there is one more key,
``"fields": {<field>: <word>}``: every field at fault and what is wrong with it,
never its value. A request that is not of the API's form is the fault of the page,
not of the person, and has no ``fields``.

CLASSES are a closed list (``ErrorClass``), each with its HTTP status; a new
class is a change of this file and of its tests.

WHERE AN ERROR COMES FROM, and the handler for each:

- ``AppError`` raised by the code: its class, its message; a 429 carries
  ``Retry-After`` when the error knows when to come back;
- a request that does not match the API (FastAPI's validation): ``invalid``,
  with the places of the fields at fault -- never their values;
- Starlette's own ``HTTPException`` (an unknown path, a method the route
  does not take, ...): the class of its status, a fixed phrase, its headers
  (``Allow`` of a 405);
- any other exception: ``internal`` with a fixed phrase -- the text of the
  exception never reaches the client. ``Unhandled`` answers it and writes its one
  ``request.failed`` line: inside every other middleware, for Starlette's own 500
  goes out past them all, without CORS, and the page could not read it.
"""

import logging
from collections.abc import Mapping
from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from primer_report import FAILED_EVENT

logger = logging.getLogger(__name__)


class ErrorClass(StrEnum):
    """The closed list of error classes, as the client reads them."""

    BAD_REQUEST = "bad_request"
    INVALID = "invalid"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    CONFLICT = "conflict"
    TOO_MANY_REQUESTS = "too_many_requests"
    UNAVAILABLE = "unavailable"
    INTERNAL = "internal"


STATUS: dict[ErrorClass, int] = {
    ErrorClass.BAD_REQUEST: 400,
    ErrorClass.INVALID: 422,
    ErrorClass.UNAUTHORIZED: 401,
    ErrorClass.FORBIDDEN: 403,
    ErrorClass.NOT_FOUND: 404,
    ErrorClass.METHOD_NOT_ALLOWED: 405,
    ErrorClass.CONFLICT: 409,
    ErrorClass.TOO_MANY_REQUESTS: 429,
    ErrorClass.UNAVAILABLE: 503,
    ErrorClass.INTERNAL: 500,
}

PHRASE: dict[ErrorClass, str] = {
    ErrorClass.BAD_REQUEST: "Bad request",
    ErrorClass.INVALID: "The request does not match the API",
    ErrorClass.UNAUTHORIZED: "Authentication required",
    ErrorClass.FORBIDDEN: "Action not allowed",
    ErrorClass.NOT_FOUND: "Not found",
    ErrorClass.METHOD_NOT_ALLOWED: "Method not allowed",
    ErrorClass.CONFLICT: "Conflict with the current state",
    ErrorClass.TOO_MANY_REQUESTS: "Too many requests",
    ErrorClass.UNAVAILABLE: "Temporarily unavailable",
    ErrorClass.INTERNAL: "Internal server error",
}
"""The fixed phrase of each class, for errors that carry no message of ours."""

_BY_STATUS = {status: error_class for error_class, status in STATUS.items()}


class AppError(Exception):
    """An error of the application's code, answered in the one form.

    ``retry_after_s`` -- seconds until the client may come back (a 429);
    sent as ``Retry-After``.
    """

    def __init__(
        self,
        error_class: ErrorClass,
        message: str,
        *,
        retry_after_s: int | None = None,
        fields: Mapping[str, str] | None = None,
    ) -> None:
        if not message:
            raise ValueError("an AppError says what went wrong: message is empty")
        if retry_after_s is not None and retry_after_s < 1:
            raise ValueError(f"retry_after_s {retry_after_s} is not a whole second")
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.retry_after_s = retry_after_s
        self.fields = fields

    @property
    def status_code(self) -> int:
        return STATUS[self.error_class]


def invalid_fields(fields: Mapping[str, str]) -> AppError:
    """What a person entered cannot be taken, field by field."""
    if not fields:
        raise ValueError("no field is at fault")
    message = f"These fields cannot be taken: {', '.join(sorted(fields))}"
    return AppError(ErrorClass.INVALID, message, fields=fields)


def error_response(
    error_class: ErrorClass,
    message: str,
    headers: Mapping[str, str] | None = None,
    fields: Mapping[str, str] | None = None,
) -> JSONResponse:
    """The response of one error, in the one form."""
    error: dict[str, object] = {"class": error_class.value, "message": message}
    if fields is not None:
        error["fields"] = dict(fields)
    return JSONResponse(
        status_code=STATUS[error_class],
        content={"error": error},
        headers=headers,
    )


def class_of_status(status: int) -> ErrorClass:
    """The class of an HTTP status no code of ours chose: its own, else by range."""
    known = _BY_STATUS.get(status)
    if known is not None:
        return known
    return ErrorClass.INTERNAL if status >= 500 else ErrorClass.BAD_REQUEST


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # registered for AppError only
        raise exc
    headers = None
    if exc.retry_after_s is not None:
        headers = {"Retry-After": str(exc.retry_after_s)}
    return error_response(exc.error_class, exc.message, headers, exc.fields)


async def _invalid(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # registered for it only
        raise exc
    places = sorted(
        {
            ".".join(str(part) for part in error.get("loc", ()))
            for error in exc.errors()
            if isinstance(error, dict)
        }
    )
    message = PHRASE[ErrorClass.INVALID]
    if places:
        message = f"{message}: {', '.join(places)}"
    return error_response(ErrorClass.INVALID, message)


async def _http(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # registered for it only
        raise exc
    error_class = class_of_status(exc.status_code)
    response = error_response(error_class, PHRASE[error_class], exc.headers)
    response.status_code = exc.status_code
    return response


class Unhandled:
    """The answer to an exception no handler took (module docstring). Once an
    answer has begun, the exception goes on: there is nothing left to say."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        begun: list[bool] = []

        async def sending(message: Message) -> None:
            begun.append(True)
            await send(message)

        try:
            await self._app(scope, receive, sending)
        except Exception:
            if begun or scope["type"] != "http":
                raise
            logger.exception(
                "%s %s failed",
                scope["method"],
                scope["path"],
                extra={"event": FAILED_EVENT},
            )
            answer = error_response(ErrorClass.INTERNAL, PHRASE[ErrorClass.INTERNAL])
            await answer(scope, receive, send)


def install_error_handlers(app: FastAPI) -> None:
    """Answer every error of ``app`` in the one form (module docstring)."""
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _invalid)
    app.add_exception_handler(StarletteHTTPException, _http)
    app.add_middleware(Unhandled)
