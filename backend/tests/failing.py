# From inzoddwetrust/primer-panel@a8e18fe: backend/tests/failing.py (inner_app)
"""The product's factory with one route that fails, for the server's tests.

``uvicorn --factory tests.failing:create_failing_app`` serves the product as
``app.main:create_app`` builds it, plus ``FAILING_PATH``, which raises: the
product itself has no route that fails, and the failure of a request is what
its ``500`` and its log line are tested on. ``create_refusing_app`` adds the
routes of ``REFUSED``: statements the database refuses, each with ``MAIL``.
``create_leaking_app`` adds those of ``LEAKS``: errors whose own text has a value.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp

from app.core.database import get_db_session
from app.main import create_app
from primer_report import RequestIdMiddleware
from tests.disks import roomy

FAILING_FACTORY = "tests.failing:create_failing_app"
FAILING_PATH = "/probe/failing"
FAILING_MESSAGE = "a request the application fails"

REFUSING_FACTORY = "tests.failing:create_refusing_app"
MAIL = "olga@invented.test"
"""The person's data of the tests: it must be in no answer and no log line."""

PEOPLE = (
    "CREATE TABLE people (id integer, email text NOT NULL, name text, code uuid, "
    "CONSTRAINT people_email_once UNIQUE (email), "
    "CONSTRAINT people_name_known CHECK (name <> 'nobody'))",
    "INSERT INTO people (id, email) VALUES (1, 'olga@invented.test')",
)
REFUSED = {
    "/probe/unique": "INSERT INTO people (id, email) VALUES (2, :value)",
    "/probe/not-null": "INSERT INTO people (id, name) VALUES (3, :value)",
}


NAME = "Invented-Olga"
NUMBER = 7000000123
"""A person's name and Telegram number, in no line of the log either."""


class _Form(BaseModel):
    number: int


async def _off_its_form() -> object:
    return {"number": NAME, NAME: NUMBER}


async def _validation() -> object:
    return _Form.model_validate({"number": NAME})


async def _lookup() -> object:
    return {NUMBER: 1}[int(f"{NUMBER}0")]


async def _under_another() -> object:
    try:
        return int(NAME)
    except ValueError as error:
        raise RuntimeError(f"of {NAME}") from error


async def _group() -> object:
    raise ExceptionGroup(NAME, [ValueError(NAME), KeyError(NUMBER)])


LEAKS: dict[str, tuple[Callable[[], Awaitable[object]], str]] = {
    "/probe/off-its-form": (
        _off_its_form,
        "fastapi.exceptions.ResponseValidationError: response.number int_parsing",
    ),
    "/probe/validation": (
        _validation,
        "pydantic_core._pydantic_core.ValidationError: number int_parsing",
    ),
    "/probe/lookup": (_lookup, "KeyError"),
    "/probe/under-another": (
        _under_another,
        "ValueError\nThe direct cause of:\nTraceback",
    ),
    "/probe/group": (_group, "ExceptionGroup\n| ValueError\n| KeyError"),
}
"""A route, and what of its error the log says."""


def inner_app(served: ASGIApp) -> FastAPI:
    """The FastAPI app ``create_app`` wrapped in the request-id middleware."""
    inner = served.app if isinstance(served, RequestIdMiddleware) else served
    if not isinstance(inner, FastAPI):
        raise TypeError(f"create_app gave {type(served).__name__}, no FastAPI app")
    return inner


def create_failing_app() -> ASGIApp:
    """``create_app()`` with ``FAILING_PATH`` added to its FastAPI app."""
    served = create_app()

    @inner_app(served).get(FAILING_PATH)
    async def failing() -> None:
        raise RuntimeError(FAILING_MESSAGE)

    return served


def create_refusing_app() -> ASGIApp:
    """``create_app()`` with a route for every statement of ``REFUSED``."""
    served = create_app()
    app = inner_app(served)

    def add(path: str, statement: str) -> None:
        @app.get(path)
        async def refused(
            session: Annotated[AsyncSession, Depends(get_db_session)],
        ) -> None:
            await session.execute(text(statement), {"value": MAIL})

    for path, statement in REFUSED.items():
        add(path, statement)
    return served


def create_leaking_app() -> ASGIApp:
    """``create_app()`` with a route for every error of ``LEAKS``: the server of the
    tests, on a disk that is not the machine's."""
    roomy()
    served = create_app()
    for path, (route, _) in LEAKS.items():
        form = _Form if route is _off_its_form else None
        inner_app(served).get(path, response_model=form)(route)
    return served
