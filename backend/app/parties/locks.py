"""The locks of rows: every one the product takes by hand is taken here.

THE LOCK OF A PARTY is the row of the party. Whoever changes the party or anything
of it -- its fields, its music, its queue, later its screen and guests -- takes it
first, by ``hold_party``, and holds it to the end of the transaction. There is no
second way to take it, and a test holds that (``tests/test_locks.py``): a route
comes through the rule ``PartyWrite``, which calls it; whoever is no route, by
``hold_party`` itself.

THE ORDER is one: the row of a person, then that of a party. Whoever holds a party
takes no person after it.

WHO WRITES A PARTY today: ``POST`` (under the lock of its owner, for there is no
row yet), ``PUT`` (under both: a party that was over counts again), ``DELETE`` (under
its own). WHO WRITES ITS MUSIC (``app/music/places.py``): a place for a file is
taken under both, for the room is of all the parties of a person; everything else --
the beginning and the end of an upload, a removal -- under the party's own. So does
the worker (``app/worker``), by itself: it takes a track to measure and writes what came
of it, removes the music of a party that is closed, clears uploads out of term.

WHO WRITES ITS QUEUE (``app/queue/store.py``), always under the party's own: the
commands of the screen and of the remote; the worker, when a track is found good;
whoever removes a track; ``PUT``, when a party that was over is held once more. The
version of the party and the number of its shuffles are written there too, and the
verdict of a track the screen could not play.

THE TIME of a change is asked after the lock is held, by a statement of its own.
``now()`` is the beginning of the transaction, and the clock of the locking
statement is read before the wait: either would let a party that ended meanwhile
be changed.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.parties.models import Party


@dataclass(frozen=True)
class Held:
    """A party that nobody else can change until the transaction of ``session``
    ends, and the time as it was when the lock was taken."""

    party: Party
    now: datetime
    session: AsyncSession


async def _now(session: AsyncSession) -> datetime:
    found = await session.scalar(select(func.clock_timestamp()))
    if not isinstance(found, datetime):
        raise TypeError("the database has no clock")
    return found


async def hold_party(
    session: AsyncSession, party_id: uuid.UUID, *, owner_id: uuid.UUID | None
) -> Held | None:
    """The party under its lock; ``None`` when there is none, or it is not of
    ``owner_id``. A request of a person names the person: the owner is in the very
    query that locks, so a stranger neither takes the lock nor waits for it.
    ``None`` for the owner is the product acting by itself."""
    query = select(Party).where(Party.id == party_id)
    if owner_id is not None:
        query = query.where(Party.owner_id == owner_id)
    # The row as it is now, not as the session may have read it before.
    query = query.with_for_update().execution_options(populate_existing=True)
    party = await session.scalar(query)
    if party is None:
        return None
    return Held(party=party, now=await _now(session), session=session)


async def hold_person(session: AsyncSession, user_id: uuid.UUID) -> datetime:
    """The lock of a person, for what is counted over all they have: two of their
    requests that add to it go one after the other. The time after it is taken."""
    query = select(User.id).where(User.id == user_id).with_for_update(key_share=True)
    await session.execute(query)
    return await _now(session)
