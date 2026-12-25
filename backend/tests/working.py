"""The worker of the tests: its stores on the database and the storage of the test,
parties and tracks put there by hand, and what became of them."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from app.core.database import make_engine, make_sessions
from app.core.storage import Storage
from app.worker.__main__ import Own
from tests.conftest import execute, query_scalar, settings_for
from tests.s3_double import Double

PERSON = (
    "INSERT INTO users (id, telegram_id, bot_access) VALUES "
    "('11111111-1111-4111-8111-111111111111', 7, true) ON CONFLICT DO NOTHING"
)
PARTY = (
    "INSERT INTO parties (id, owner_id, name, zone, starts_at, ends_at, attempt) "
    "VALUES ('{0}', '11111111-1111-4111-8111-111111111111', 'x', 'UTC', "
    "now() + interval '{1}', now() + interval '{2}', '{0}')"
)
TRACK = (
    "INSERT INTO tracks (id, party_id, sha256, size, title, artist, until, claimed) "
    "VALUES ('{0}', '{1}', encode(sha256('{0}'::bytea), 'hex'), 1, 't', '', {2}, true)"
)


def party(database: str, starts: str = "1 hour", ends: str = "3 hours") -> str:
    """A party that begins and ends so far from now; its number."""
    number = str(uuid4())
    execute(database, PERSON, PARTY.format(number, starts, ends))
    return number


def track(
    database: str,
    s3: Double | None,
    party: str,
    body: bytes | None = None,
    until: str = "NULL",
) -> str:
    """A track with ``body`` in the storage; none -- the storage has no file."""
    number = str(uuid4())
    execute(database, TRACK.format(number, party, until))
    if s3 is not None and body is not None:
        s3.there[f"/music/{party}/{number}"] = body
    return number


def of(database: str, track: str, what: str = "verdict") -> object:
    return query_scalar(
        database,
        f"SELECT {what} FROM tracks WHERE id = '{track}'",  # noqa: S608
    )


@asynccontextmanager
async def stores(database: str, storage: str | None) -> AsyncIterator[Own]:
    settings = settings_for(database, "redis://127.0.0.1:1/15", storage=storage)
    engine = make_engine(database)
    own = Own(sessions=make_sessions(engine), storage=Storage(settings))
    try:
        async with own.storage.opened():
            yield own
    finally:
        await engine.dispose()


def by_worker[T](
    database: str, storage: str | None, act: Callable[[Own], Awaitable[T]]
) -> T:
    async def run() -> T:
        async with stores(database, storage) as own:
            return await act(own)

    return asyncio.run(run())
