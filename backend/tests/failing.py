# From inzoddwetrust/primer-panel@a8e18fe: backend/tests/failing.py (inner_app)
"""The product's factory with one route that fails, for the server's tests.

``uvicorn --factory tests.failing:create_failing_app`` serves the product as
``app.main:create_app`` builds it, plus ``FAILING_PATH``, which raises: the
product itself has no route that fails, and the failure of a request is what
its ``500`` and its log line are tested on. ``create_refusing_app`` adds the
routes of ``REFUSED``: statements the database refuses, each with ``MAIL``.
"""

from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp

from app.core.database import get_db_session
from app.main import create_app
from primer_report import RequestIdMiddleware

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
