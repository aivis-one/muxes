"""The locks of rows: every one the product takes by hand is taken here.

THE LOCK OF A PARTY is the row of the party. Whoever changes the party or anything
of it -- its fields, its music, its queue, its screen, its guests -- takes it
first, by ``hold_party``, and holds it to the end of the transaction. There is no
second way to take it, and a test holds that (``tests/test_locks.py``): a route
comes through the rule ``PartyWrite``, which calls it; whoever is no route, by
``hold_party`` itself.

THE LOCK OF THE STARTER SET is a number of the database and no row. A party that takes
the set shares it, ``worker`` that changes the set has it alone. Rows would do but for
one thing: Postgres lets those who share a row in past the one who waits for it alone,
and while parties go on taking the set it would wait for ever (seen: 45 s under eight
of them, and ``lock_timeout`` did not end it). This lock has a queue.

THE LOCK OF FILES THAT ARE LEFT (``hold_leftovers``) is theirs alone: they are of no
party any more. ``worker`` and ``app`` may sweep the same ones at once, so they are
taken in the order of their numbers. Whoever sweeps holds nothing else; whoever removes
tracks holds their party, or the set, before; nobody takes anything after.

THE LOCK OF THE FEED (``hold_feed``) is one row: whoever acts on an event of comms has
it, so events are acted on one after another whoever reads them. THE LOCK OF A GUEST
(``hold_guest``) is the row of the guest. THE LOCK OF A MESSAGE to a host (``hold_ask``)
is its row.

THE ORDER is one: the feed, a person, a party, a guest, the starter set, the files that
are left; a message to a host is the last of all. Whoever holds a party takes no person
after it; whoever holds the set takes nothing, and neither does whoever holds a message
alone. Whoever has the feed takes the person of a host who pressed a button, for their
room, or who started the bot, and before any party.

WHO WRITES A PARTY today: ``POST`` (under the lock of its owner, for there is no
row yet), ``PUT`` (under both: a party that was over counts again), ``DELETE`` and the
switch of its midnight, ``app/remote/midnight.py`` (each under its own). WHO WRITES ITS
MUSIC (``app/music/places.py``): a place for a file is
taken under both, for the room and the files on their way are of all the parties of a
person; everything else --
the beginning and the end of an upload, a removal, the starter set taken (under the
set's too, shared) -- under the party's own. So does
the worker (``app/worker``), by itself: it takes a track to measure and writes what came
of it, removes the music of a party that is closed, clears uploads out of term.

So does ``grid`` (``app/grid/jobs.py``): it takes a good track, writes its grid and puts
another file in the place of its first; those of the starter set under the set's own.

WHO WRITES ITS QUEUE (``app/queue/store.py``), always under the party's own: the
commands of the screen and of the remote; the worker, when a track is found good;
``grid``, when the tempo of one is known; the starter set taken;
whoever removes a track; ``PUT``, when a party that was over is held once more. The
version of the party and the number of its shuffles are written there too, and the
verdict of a track the screen could not play.

WHO WRITES ITS GUESTS (``app/guests``): an event of comms -- under the feed's, the
party's and the guest's; the host's word on an offer, and the file that came by it --
under the person's and the party's, for the room is theirs; the owner, who changes the
code -- under the party's; ``worker``, when their term is over -- under the party's,
and when a guest has nothing left -- under the guest's.

WHO WRITES WHAT THE FLY SAYS (``app/mc``), under the party's own: ``worker``, which asks
a model for a line and writes its answer; the screen, which has shown it or will not;
the owner, who changes how she speaks.

WHO WRITES A MESSAGE to a host (``app/guests/asks.py``): whoever changes the offer,
under the party's; ``worker``, which sends it, under its own alone.

WHO WRITES ITS SCREEN (``app/screens``), always under the party's own: the owner, who
gives passes and takes them back; the screen, which takes the stage and tells how far
it is in a track; the remote, which gives it a look and a light (``wear`` of
``app/queue/store.py``). A stream of a screen writes nothing and takes no lock.

THE TIME of a change is asked after the lock is held, by a statement of its own.
``now()`` is the beginning of the transaction, and the clock of the locking
statement is read before the wait: either would let a party that ended meanwhile
be changed.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.guests.models import Ask, Feed, Guest
from app.music.models import Leftover
from app.parties.models import Party

SET_LOCK = 1808
"""The number of the lock of the starter set; the product has no other."""

SET_WAIT_S = 30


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


async def hold_feed(session: AsyncSession) -> Feed:
    """How far the feed is read, for the one who reads it."""
    query = select(Feed).with_for_update().execution_options(populate_existing=True)
    return (await session.scalars(query)).one()


async def hold_guest(session: AsyncSession, telegram_id: int) -> Guest | None:
    """The guest under their lock, if there is one."""
    query = select(Guest).where(Guest.telegram_id == telegram_id).with_for_update()
    query = query.execution_options(populate_existing=True)
    return (await session.scalars(query)).one_or_none()


async def hold_ask(session: AsyncSession, offer_id: uuid.UUID) -> Ask | None:
    """The message to the host about the offer, if there is one."""
    query = select(Ask).where(Ask.offer_id == offer_id).with_for_update()
    query = query.execution_options(populate_existing=True)
    return (await session.scalars(query)).one_or_none()


async def hold_leftovers(session: AsyncSession, numbers: Collection[uuid.UUID]) -> None:
    """The files left, each in its turn by its number, and those there are of them."""
    query = select(Leftover.track_id).where(Leftover.track_id.in_(numbers))
    await session.execute(query.order_by(Leftover.track_id).with_for_update())


async def share_set(session: AsyncSession) -> None:
    """The starter set stays as it is to the end of the transaction."""
    await session.execute(select(func.pg_advisory_xact_lock_shared(SET_LOCK)))


async def hold_set(session: AsyncSession) -> datetime:
    """The lock of the starter set, to change it; the time after it is taken. No longer
    than ``SET_WAIT_S`` is waited: then it is an error of the database."""
    await session.execute(text(f"SET LOCAL lock_timeout = '{SET_WAIT_S}s'"))
    await session.execute(select(func.pg_advisory_xact_lock(SET_LOCK)))
    return await _now(session)
