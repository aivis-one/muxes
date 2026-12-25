# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/rules.py (the kinds)
"""The rule of access of a route: exactly one for each, of a closed set.

A rule is a dependency, and the only way a route learns who came. A test walks
every route of the application and holds that it has one, and that a route with a
party in its address has a rule of the party (``tests/test_rules.py``).

- ``Public`` -- anybody: the browser's way through the sign-in;
- ``SessionHolder`` -- whoever holds the cookie, good or not: to sign out;
- ``AnyPerson`` -- whoever is signed in; to anybody else ``unauthorized``;
- ``PartyRead``, ``PartyWrite`` -- the owner of the party in the address. To any
  other person there is no such party: ``not_found``, the same for one that is
  another's, one that never was and an address that names none. A write has the
  party under its lock (``app/parties/locks.py``), the first the request takes;
  with ``owner_first`` -- after the lock of the owner, for what is counted over all
  of their parties;
- ``PartyUpload`` -- the same owner, for a request that lasts minutes: nothing is
  held when the route begins, neither a lock nor a connection.

The session is read before the route and in a transaction of its own, closed at
once. A request that has passed goes to its end though the person signs out
meanwhile; the next one is refused.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.sessions import COOKIE, Person, person_of
from app.core.database import get_db_reader, get_db_session
from app.core.errors import PHRASE, AppError, ErrorClass
from app.core.state import Core, get_core
from app.parties.locks import Held, hold_party, hold_person
from app.parties.models import Party

_UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


async def _current_person(
    request: Request, core: Annotated[Core, Depends(get_core)]
) -> Person:
    """Who holds the session of the request. For the rules alone."""
    person = None
    if token := request.cookies.get(COOKIE):
        async with core.sessions() as session:
            person = await person_of(session, token)
    if person is None:
        raise AppError(ErrorClass.UNAUTHORIZED, PHRASE[ErrorClass.UNAUTHORIZED])
    return person


_Current = Annotated[Person, Depends(_current_person)]


def _no_party() -> AppError:
    return AppError(ErrorClass.NOT_FOUND, PHRASE[ErrorClass.NOT_FOUND])


def id_of(given: str) -> uuid.UUID:
    """The party, or anything of it, an address names: a UUID as the product
    writes it."""
    if not _UUID.fullmatch(given):
        raise _no_party()
    return uuid.UUID(given)


@dataclass(frozen=True)
class Seen:
    """A party to be read, and the time of the reading."""

    party: Party
    now: datetime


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
    async def __call__(self, person: _Current) -> Person:
        return person


class PartyRead(Rule):
    async def __call__(
        self,
        party_id: str,
        person: _Current,
        session: Annotated[AsyncSession, Depends(get_db_reader)],
    ) -> Seen:
        found = (
            await session.execute(
                select(Party, func.now()).where(
                    Party.id == id_of(party_id), Party.owner_id == person.id
                )
            )
        ).one_or_none()
        if found is None:
            raise _no_party()
        party, now = found
        return Seen(party=party, now=now)


class PartyWrite(Rule):
    def __init__(self, *, owner_first: bool = False) -> None:
        self._owner_first = owner_first

    async def __call__(
        self,
        party_id: str,
        person: _Current,
        session: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> Held:
        number = id_of(party_id)
        if self._owner_first:  # their own row: a stranger waits for nobody else
            await hold_person(session, person.id)
        held = await hold_party(session, number, owner_id=person.id)
        if held is None:
            raise _no_party()
        return held


class PartyUpload(Rule):
    """The person and the party, which is theirs."""

    async def __call__(
        self,
        party_id: str,
        person: _Current,
        core: Annotated[Core, Depends(get_core)],
    ) -> tuple[Person, uuid.UUID]:
        number = id_of(party_id)
        async with core.sessions() as session:
            mine = await session.scalar(
                select(Party.id).where(Party.id == number, Party.owner_id == person.id)
            )
        if mine is None:
            raise _no_party()
        return person, number
