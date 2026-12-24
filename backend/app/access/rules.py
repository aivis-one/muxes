# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/rules.py (the kinds)
"""The rule of access of a route: exactly one for each, of a closed set.

A rule is a dependency, and the only way a route learns who came. A test walks
every route of the application and holds that it has one (``tests/test_rules.py``).

- ``Public`` -- anybody: the browser's way through the sign-in;
- ``SessionHolder`` -- whoever holds the cookie, good or not: to sign out;
- ``AnyPerson`` -- whoever is signed in; to anybody else ``unauthorized``.

The session is read before the route and in a transaction of its own, closed at
once. A request that has passed goes to its end though the person signs out
meanwhile; the next one is refused.
"""

from typing import Annotated

from fastapi import Depends, Request

from app.access.sessions import COOKIE, Person, person_of
from app.core.errors import PHRASE, AppError, ErrorClass
from app.core.state import Core, get_core


class Rule:
    """What every rule is, and what the test looks for."""


class Public(Rule):
    async def __call__(self) -> None:
        return None


class SessionHolder(Rule):
    """The token of the request's cookie, if any."""

    async def __call__(self, request: Request) -> str | None:
        return request.cookies.get(COOKIE) or None


class AnyPerson(Rule):
    async def __call__(
        self, request: Request, core: Annotated[Core, Depends(get_core)]
    ) -> Person:
        person = None
        if token := request.cookies.get(COOKIE):
            async with core.sessions() as session:
                person = await person_of(session, token)
        if person is None:
            raise AppError(ErrorClass.UNAUTHORIZED, PHRASE[ErrorClass.UNAUTHORIZED])
        return person
