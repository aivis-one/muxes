# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/sessions.py (the token)
"""Sessions: a token in the browser's cookie, its hash in the database.

THE TERM is thirty days from the sign-in and is not made longer: the database
judges it, by its own clock, and the cookie goes with it.

THE WRITERS of a session: a sign-in puts it in and takes away what of the same
person is out of term, in the transaction that wrote the person and so under
the lock of their row; a sign-out takes one row by its hash and locks nothing
else. The order is one, ``users`` and then ``sessions``: no deadlock to build.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User, UserSession

COOKIE = "__Host-muxes_session"
TERM = timedelta(days=30)


@dataclass(frozen=True)
class Person:
    """Whoever holds a session that is good now."""

    id: uuid.UUID
    first_name: str | None


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def open_session(session: AsyncSession, user_id: uuid.UUID) -> str:
    """A new session of the person; its token. The row of the person is locked
    by the caller's transaction."""
    token = secrets.token_urlsafe(32)
    await session.execute(
        delete(UserSession).where(
            UserSession.user_id == user_id, UserSession.expires_at <= func.now()
        )
    )
    await session.execute(
        insert(UserSession).values(
            token_hash=_hash(token), user_id=user_id, expires_at=func.now() + TERM
        )
    )
    return token


async def person_of(session: AsyncSession, token: str) -> Person | None:
    """The person of a session; ``None`` -- none, closed or out of term."""
    row = (
        await session.execute(
            select(User.id, User.first_name)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == _hash(token),
                UserSession.expires_at > func.now(),
            )
        )
    ).one_or_none()
    return None if row is None else Person(id=row.id, first_name=row.first_name)


async def close_session(session: AsyncSession, token: str) -> None:
    """Close one session; one that is not there is closed already."""
    await session.execute(
        delete(UserSession).where(UserSession.token_hash == _hash(token))
    )
