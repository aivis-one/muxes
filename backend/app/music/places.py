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

WHAT IS LEFT goes from the storage twice: right after the answer that left it, by
``app``, and every minute by ``worker`` (``app/worker/tidy.py``), which also clears the
rows out of term of the parties nobody comes to.

EVERY function that writes a track is given ``Held``, the party under its lock.
``take`` needs the person's lock too, taken before the party's: the room is of all
their parties. A leftover is written by whoever deletes the file, with no lock:
its file is nobody's, and to delete it twice is no harm.

THE STARTER SET (``app/starter``). A track of it is a row as any other and takes a
place, but its file is the set's, one for all: it is not of anybody's room, and a row
of it that goes leaves no leftover (``forget``, the one place where a row becomes a
file to delete).
"""

import logging
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import ColumnElement, delete, func, insert, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.state import Stores
from app.core.storage import StorageError
from app.music.about import About, by_name
from app.music.models import Leftover, Track
from app.parties.locks import Held
from app.parties.models import Party
from app.queue import store as queue

logger = logging.getLogger(__name__)

File = tuple[uuid.UUID, uuid.UUID]
"""A file of the storage: the party and the track."""

SET = uuid.UUID("f3b1c0de-5e7a-4c11-9a5d-0d15c0ba11ad")
"""What the files of the starter set have in place of a party."""

TRACKS_MOST = 200
FILE_LARGEST = 50 * 2**20
ROOM = 10 * 2**30

START = timedelta(minutes=2)
BODY = timedelta(minutes=30)
WRITE = timedelta(minutes=4)
HOLD = timedelta(minutes=35)


class Refusal(StrEnum):
    """Why a file gets no place."""

    EMPTY = "empty"
    TOO_BIG = "too_big"
    TWICE = "twice"
    TOO_MANY = "too_many"
    NO_ROOM = "no_room"


@dataclass(frozen=True)
class Place:
    """A row that awaits its file, as the upload needs it."""

    party_id: uuid.UUID
    track_id: uuid.UUID
    sha256: str
    size: int
    title: str
    artist: str


def file_of(track: Track) -> File:
    """Where the file of the track is."""
    if track.starter_id is not None:
        return SET, track.starter_id
    return track.party_id, track.id


def _counts(now: datetime | ColumnElement[datetime]) -> ColumnElement[bool]:
    return or_(Track.until.is_(None), Track.until > now)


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
    return int(found or 0)


async def forget(held: Held, *which: ColumnElement[bool]) -> list[File]:
    """Remove the rows of the party that are ``which``; the files there may be of
    them, each a leftover now, but for those of the starter set, which are not the
    party's. Those that were measured leave the queue first."""
    mine = (Track.party_id == held.party.id, *which)
    measured = select(Track.id).where(*mine, Track.verdict.is_not(None))
    if tracks := list(await held.session.scalars(measured)):
        await queue.leave(held, tracks)
    found = select(
        Track.id, Track.party_id, func.coalesce(Track.until, held.now)
    ).where(*mine, Track.claimed, Track.starter_id.is_(None))
    columns = ["track_id", "party_id", "not_before"]
    kept = await held.session.scalars(
        insert(Leftover).from_select(columns, found).returning(Leftover.track_id)
    )
    left = [(held.party.id, track_id) for track_id in kept]
    await held.session.execute(
        delete(Track).where(*mine).execution_options(synchronize_session=False)
    )
    return left


async def take(held: Held, *, name: str, size: int, sha256: str) -> Place | Refusal:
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
    await forget(held, same)
    count = await session.scalar(select(func.count()).select_from(Track).where(mine))
    if (count or 0) >= TRACKS_MOST:
        return Refusal.TOO_MANY
    if await used(session, party.owner_id) + size > ROOM:
        return Refusal.NO_ROOM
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
    return _place(track)


def _place(track: Track) -> Place:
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
    return _place(track)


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


async def sweep(stores: Stores, files: Collection[File]) -> bool:
    """Delete ``files``, then what says they are left. The first failure stops it:
    the rest stays written down, and the answer is ``False``."""
    gone = []
    try:
        for party_id, track_id in files:
            await stores.storage.delete(party_id, track_id)
            gone.append((party_id, track_id))
    except StorageError:
        logger.exception(
            "%s files are left in the storage",
            len(files) - len(gone),
            extra={"event": "music.left"},
        )
    try:
        async with stores.sessions.begin() as session:
            await strike(session, gone)
    except (SQLAlchemyError, OSError):
        logger.exception("deleted files are still written down")
        return False
    return len(gone) == len(files)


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
