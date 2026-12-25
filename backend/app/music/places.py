"""The places of a party's tracks: who takes one, who gives it back, and how nothing
is left in the storage that the database does not know.

A FILE NEEDS A ROW FIRST. The database and the storage have no transaction in
common, so the row is there before the file and goes after it is known to be
nobody's:

1. ``take`` -- a row that awaits its file; it holds one of the ``TRACKS_MOST``
   places and its size of the person's ``ROOM``;
2. ``claim`` -- the upload has begun. One row, one upload, one file: another upload
   of the same row is refused, and the page takes a place anew;
3. the body, the judging and the writing to the storage, with no lock and no
   connection held (``app/music/upload.py``);
4. ``finish`` -- the file is there.

A row removed after its upload began becomes a ``Leftover`` in the same transaction:
there is a file, or there may be. Whoever stops after any step leaves a row that
names it.

THE TERMS. A place not used in ``START`` is free again. An upload has ``BODY`` to
come and ``WRITE`` to be written, and its row waits ``HOLD``, which is longer than
both: a row out of term has no upload alive, and a file cancelled half-way is
written or not by then -- the storage may finish one a second after its client
has gone (seen). Rows out of term count for nothing; the next ``take`` in the party
clears them.

ANOTHER FILE IN ITS PLACE (``app/grid``). A file the screen cannot seek in gives way
to one it can: that one has a name of its own (``Track.file_id``), which is a leftover
before it is written and the track's after it was read back and found the same. The
first is a leftover then, for as long as a screen may hold its link.

WHAT IS LEFT is asked to go from the storage twice: right after the answer that left
it, by ``app``, and every minute by ``worker`` (``app/worker/tidy.py``), which also
clears the rows out of term of the parties nobody comes to. A file that does not go
rests for ``REST`` and holds up none of the others.

EVERY function that writes a track is given ``Held``, the party under its lock.
``take`` needs the person's lock too, taken before the party's: the room and the files
on their way are of all their parties. A leftover is written by whoever deletes the
file, with no lock of a party: its file is nobody's, and to delete it twice is no
harm. Several of them are taken in the order of their numbers (``_deleted``), so that
two sweeps of the same files do not stop each other for ever.

ON THEIR WAY AT ONCE a person has ``AWAITED_MOST`` files: here their rows are counted,
and ``app/music/arriving.py`` counts the bodies, which may outlive their rows.

A FILE OF A GUEST (``app/guests/offers.py``) the host took has no row here until it has
come and is judged. Till then its offer holds a place and ``RESERVED`` of the room, as a
row would (``_offered``).

THE STARTER SET (``app/starter``). A track of it is a row as any other and takes a
place, but its file is the set's, one for all: it is not of anybody's room, and a row
of it that goes leaves no leftover (``forget``, the one place where a row becomes a
file to delete).
"""

import logging
import time
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import ColumnElement, delete, func, insert, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.refusals import Refusals
from app.core.state import Stores
from app.core.storage import StorageError
from app.guests.models import UNDER_WAY, Offer
from app.music.about import About, by_name
from app.music.models import Leftover, StarterFile, Track
from app.parties.locks import Held, hold_leftovers
from app.parties.models import Party
from app.queue import store as queue

logger = logging.getLogger(__name__)

_left = Refusals(logger, "music.left", "a file is left in the storage")

File = tuple[uuid.UUID, uuid.UUID]
"""A file of the storage: the party and the track."""

SET = uuid.UUID("f3b1c0de-5e7a-4c11-9a5d-0d15c0ba11ad")
"""What the files of the starter set have in place of a party."""

TRACKS_MOST = 200
FILE_LARGEST = 50 * 2**20
AWAITED_MOST = 8
"""So many files of a person are on their way at once, over all their parties."""
ROOM = 10 * 2**30
RESERVED = 20 * 2**20
"""The largest file a guest may send: the most Telegram gives a bot."""

START = timedelta(minutes=2)
BODY = timedelta(minutes=30)
WRITE = timedelta(minutes=4)
HOLD = timedelta(minutes=35)

REST = timedelta(minutes=1)
"""How long a file the storage did not delete is let be."""
FAILURES_S = 60.0
"""So long, in all, a sweep waits for deletions that fail."""


class Refusal(StrEnum):
    """Why a file gets no place."""

    EMPTY = "empty"
    TOO_BIG = "too_big"
    TWICE = "twice"
    TOO_MANY = "too_many"
    NO_ROOM = "no_room"
    AT_ONCE = "at_once"
    NO_DISK = "no_disk"


@dataclass(frozen=True)
class Place:
    """A row that awaits its file, as the upload needs it."""

    party_id: uuid.UUID
    track_id: uuid.UUID
    sha256: str
    size: int
    title: str
    artist: str


def file_of(track: Track, starter_file: uuid.UUID | None = None) -> File:
    """Where the file of the track is; ``starter_file`` -- ``StarterFile.file_id`` of a
    track of the set, if there is one."""
    if track.starter_id is not None:
        return SET, starter_file or track.starter_id
    return track.party_id, track.file_id or track.id


async def files_of(
    session: AsyncSession, party_id: uuid.UUID, tracks: Collection[uuid.UUID]
) -> dict[uuid.UUID, File]:
    """Where the files of these tracks of the party are, of those there are."""
    found = await session.execute(
        select(Track, StarterFile.file_id)
        .outerjoin(StarterFile, StarterFile.id == Track.starter_id)
        .where(Track.party_id == party_id, Track.id.in_(tracks))
    )
    return {track.id: file_of(track, other) for track, other in found}


def _counts(now: datetime | ColumnElement[datetime]) -> ColumnElement[bool]:
    return or_(Track.until.is_(None), Track.until > now)


async def _offered(session: AsyncSession, *of: ColumnElement[bool]) -> int:
    """So many files of guests are on their way to the parties that are ``of``."""
    found = await session.scalar(
        select(func.count())
        .select_from(Offer)
        .join(Party, Party.id == Offer.party_id)
        .where(Offer.status.in_(UNDER_WAY), *of)
    )
    return int(found or 0)


async def count(session: AsyncSession, party_id: uuid.UUID) -> int:
    """The places of the party that are not free."""
    rows = await session.scalar(
        select(func.count()).select_from(Track).where(Track.party_id == party_id)
    )
    return int(rows or 0) + await _offered(session, Party.id == party_id)


async def used(session: AsyncSession, owner_id: uuid.UUID) -> int:
    """The bytes the person's own music takes, that of every party of theirs."""
    found = await session.scalar(
        select(func.coalesce(func.sum(Track.size), 0))
        .join(Party, Party.id == Track.party_id)
        .where(
            Party.owner_id == owner_id,
            _counts(func.now()),
            Track.starter_id.is_(None),
        )
    )
    coming = await _offered(session, Party.owner_id == owner_id)
    return int(found or 0) + coming * RESERVED


async def _awaited(session: AsyncSession, owner_id: uuid.UUID) -> int:
    """The files of the person on their way, by the rows that wait for them."""
    found = await session.scalar(
        select(func.count())
        .select_from(Track)
        .join(Party, Party.id == Track.party_id)
        .where(Party.owner_id == owner_id, Track.until > func.now())
    )
    return int(found or 0)


async def hurry(
    session: AsyncSession, gone: Collection[uuid.UUID], now: datetime
) -> None:
    """The files that were those of ``gone`` before others took their place lie there no
    longer."""
    if not gone:
        return
    query = select(Leftover.track_id).where(Leftover.was.in_(gone))
    numbers = list(await session.scalars(query))
    await hold_leftovers(session, numbers)
    await session.execute(
        update(Leftover)
        .where(Leftover.track_id.in_(numbers))
        .values(not_before=func.least(Leftover.not_before, now))
        .execution_options(synchronize_session=False)
    )


async def forget(held: Held, *which: ColumnElement[bool]) -> list[File]:
    """Remove the rows of the party that are ``which``; the files there may be of
    them, each a leftover now, but for those of the starter set, which are not the
    party's. Those that were measured leave the queue first. A file another was put in
    the place of goes with its track, however long it was to lie."""
    mine = (Track.party_id == held.party.id, *which)
    measured = select(Track.id).where(*mine, Track.verdict.is_not(None))
    if tracks := list(await held.session.scalars(measured)):
        await queue.leave(held, tracks)
    replaced = select(Track.id).where(*mine, Track.file_id.is_not(None))
    await hurry(held.session, list(await held.session.scalars(replaced)), held.now)
    file = func.coalesce(Track.file_id, Track.id)
    found = select(file, Track.party_id, func.coalesce(Track.until, held.now)).where(
        *mine, Track.claimed, Track.starter_id.is_(None)
    )
    columns = ["track_id", "party_id", "not_before"]
    kept = await held.session.scalars(
        insert(Leftover).from_select(columns, found).returning(Leftover.track_id)
    )
    left = [(held.party.id, track_id) for track_id in kept]
    await held.session.execute(
        delete(Track).where(*mine).execution_options(synchronize_session=False)
    )
    return left


async def take(
    held: Held, *, name: str, size: int, sha256: str, disk_is_low: bool
) -> Place | Refusal:
    """A place for a file. The same file again: one that is there is refused, one
    that is still awaited gives way -- its answer was lost, or it is of another
    tab, which will find its row gone."""
    if size == 0:
        return Refusal.EMPTY
    if size > FILE_LARGEST:
        return Refusal.TOO_BIG
    session, party = held.session, held.party
    await forget(held, Track.until <= held.now)
    same = Track.sha256 == sha256
    mine = Track.party_id == party.id
    if await session.scalar(select(Track.id).where(mine, same, Track.until.is_(None))):
        return Refusal.TWICE
    if disk_is_low:
        return Refusal.NO_DISK
    await forget(held, same)
    if await count(session, party.id) >= TRACKS_MOST:
        return Refusal.TOO_MANY
    if await used(session, party.owner_id) + size > ROOM:
        return Refusal.NO_ROOM
    if await _awaited(session, party.owner_id) >= AWAITED_MOST:
        return Refusal.AT_ONCE
    title, artist = by_name(name)
    track = Track(
        id=uuid.uuid4(),
        party_id=party.id,
        sha256=sha256,
        size=size,
        title=title,
        artist=artist,
        until=held.now + START,
        claimed=False,
    )
    session.add(track)
    return place_of(track)


def place_of(track: Track) -> Place:
    return Place(
        party_id=track.party_id,
        track_id=track.id,
        sha256=track.sha256,
        size=track.size,
        title=track.title,
        artist=track.artist,
    )


async def _of(held: Held, track_id: uuid.UUID) -> Track | None:
    found = await held.session.scalar(
        select(Track).where(Track.id == track_id, Track.party_id == held.party.id)
    )
    return found


async def claim(held: Held, track_id: uuid.UUID) -> Place | bool | None:
    """The place, for the one upload it takes. ``False`` -- another has begun or is
    done, or the term is out; ``None`` -- the party has no such track."""
    track = await _of(held, track_id)
    if track is None:
        return None
    if track.claimed or track.until is None or track.until <= held.now:
        return False
    track.claimed, track.until = True, held.now + HOLD
    return place_of(track)


async def finish(held: Held, track_id: uuid.UUID, about: About) -> Track | None:
    """The file is there. ``None`` -- the row went meanwhile."""
    track = await _of(held, track_id)
    if track is None:
        return None
    track.until = None
    track.title, track.artist = about.title, about.artist
    track.seconds = about.seconds
    return track


async def has(held: Held, sha256: str) -> bool:
    """Is that file a track of the party, there already."""
    query = select(Track.id).where(
        Track.party_id == held.party.id, Track.sha256 == sha256, Track.until.is_(None)
    )
    return await held.session.scalar(query) is not None


async def strike(session: AsyncSession, files: Collection[File]) -> None:
    """These files are not in the storage, and will not be."""
    numbers = [track_id for _, track_id in files]
    await session.execute(delete(Leftover).where(Leftover.track_id.in_(numbers)))


async def _deleted(
    session: AsyncSession, gone: Collection[File], stay: Collection[File]
) -> None:
    """``gone`` are struck out; ``stay`` rest, and no term is made shorter by it."""
    await hold_leftovers(session, [track_id for _, track_id in (*gone, *stay)])
    await strike(session, gone)
    await session.execute(
        update(Leftover)
        .where(Leftover.track_id.in_([track_id for _, track_id in stay]))
        .values(
            not_before=func.greatest(Leftover.not_before, func.clock_timestamp() + REST)
        )
        .execution_options(synchronize_session=False)
    )


async def sweep(stores: Stores, files: Collection[File]) -> bool:
    """Delete ``files``, then what says they are left. One that does not go is left to
    rest, and the next is tried. ``False`` -- not all of them were tried, or it is not
    written down: failures took ``FAILURES_S`` in all, so the storage is silent and not
    one file is bad. A storage that says no at once is asked for each."""
    gone: list[File] = []
    stay: list[File] = []
    spent = 0.0
    for party_id, track_id in files:
        if spent >= FAILURES_S:
            break
        began = time.monotonic()
        try:
            await stores.storage.delete(party_id, track_id)
        except StorageError:
            spent += time.monotonic() - began
            stay.append((party_id, track_id))
            _left.failed(track_id)
        else:
            gone.append((party_id, track_id))
            _left.went_well(track_id)
    _left.tell()
    try:
        async with stores.sessions.begin() as session:
            await _deleted(session, gone, stay)
    except (SQLAlchemyError, OSError):
        logger.exception("what became of the files left is not written down")
        return False
    return spent < FAILURES_S


async def due(
    session: AsyncSession, most: int, files: Collection[File] | None = None
) -> list[File]:
    """What is left and no upload is on its way to: of ``files``, or of all."""
    query = select(Leftover.party_id, Leftover.track_id).where(
        Leftover.not_before <= func.now()
    )
    if files is not None:
        query = query.where(Leftover.track_id.in_([track_id for _, track_id in files]))
    found = await session.execute(query.order_by(Leftover.not_before).limit(most))
    return [(party_id, track_id) for party_id, track_id in found]


async def sweep_due(stores: Stores, files: Collection[File]) -> None:
    """``sweep`` after an answer: of what no upload is on its way to."""
    if not files:
        return
    try:
        async with stores.sessions() as session:
            ready = await due(session, len(files), files)
    except (SQLAlchemyError, OSError):
        logger.exception("the files left are not looked at")
        return
    await sweep(stores, ready)
