"""The tracks whose grid is still to be measured. As in ``app/music/jobs.py`` there is
no table of jobs: a good track with no grid of ``VERSION`` waits, and so does one not
known to be exact or not (``Gridded``). Another ``VERSION``, and all of them wait
again. The files of the starter set wait beside the tracks, each once for all its
parties.

``grid`` takes a file under the lock it is changed under -- of its party, or of the set
-- and lets the lock go for as long as it works: ``grid_again_at`` keeps the others off
for ``LEASE``, and ``grid_tries`` is the mark of whoever took it.

THE ORDER. What nobody tried goes first, and what rests has its turn after. Then the
parties that go on now, the set, those to come, the nearest first, and those that are
over; in a party by its queue: what sounds next is mixed next.

WHAT THE SCREEN IS SHOWN CHANGES AT ONCE. A grid, the file, whether it is exact and the
ends of its sound are written by one transaction, and the ``version`` of the party with
them (``_change``): no reader finds a new file beside an old grid. A track that waits
again for its file has its grid meanwhile. The queue of the party is arranged by the
new tempo there too (``tuned`` of ``app/queue/store.py``). A file of the set is of no
party: it moves no version and no queue.

A FILE IN THE PLACE OF ANOTHER is the one change here by which a host could lose music
(``app/grid/work.py`` says what is asked of it first). ``promise`` writes its name down
as a leftover, so whoever dies half-way leaves nothing unknown; ``replace`` makes it the
track's, and the one before a leftover for ``LINK``: a screen may hold a link to it. A
track that went meanwhile finds neither."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.state import Stores
from app.grid.judge import VERSION, Fields, is_mixed, unsure
from app.music.measure import Sound, Verdict
from app.music.models import Gridded, Leftover, StarterFile, Track
from app.music.places import HOLD, SET
from app.parties.locks import Held, hold_party, hold_set
from app.parties.models import Party
from app.parties.term import MUSIC_KEPT, is_closed
from app.queue import store as queue
from app.queue.models import TurnRow

type Row = Track | StarterFile

LEASE = timedelta(minutes=25)
REST = timedelta(minutes=1)
NO_ROOM = timedelta(hours=1)
"""How long a file rests that found no room on the disk for another in its place."""
LINK = timedelta(minutes=65)
"""Longer than a link of a screen is good for (``LINK_S`` of ``screens/stream.py``)."""
TRIES_MOST = 3


@dataclass(frozen=True)
class Job:
    party_id: uuid.UUID | None
    """``None`` -- a file of the starter set."""
    row_id: uuid.UUID
    file_id: uuid.UUID
    tries: int
    seconds: float
    grid: Fields | None
    """Measured already, by the way of now."""

    @property
    def directory(self) -> uuid.UUID:
        return self.party_id or SET


@dataclass(frozen=True)
class Locked:
    session: AsyncSession
    now: datetime
    held: Held | None
    """``None`` -- it is the starter set that is held."""


@asynccontextmanager
async def _locked(
    stores: Stores, party_id: uuid.UUID | None
) -> AsyncIterator[Locked | None]:
    """A transaction under the lock the row is changed under; ``None`` -- the party is
    no more."""
    async with stores.sessions.begin() as session:
        if party_id is None:
            yield Locked(session, await hold_set(session), None)
            return
        held = await hold_party(session, party_id, owner_id=None)
        yield None if held is None else Locked(session, held.now, held)


def _waits(row: type[Gridded]) -> tuple[object, ...]:
    again = row.grid_again_at
    return (
        or_(row.grid_version.is_distinct_from(VERSION), row.exact.is_(None)),
        or_(again.is_(None), again <= func.now()),
    )


async def find(session: AsyncSession) -> tuple[uuid.UUID | None, uuid.UUID] | None:
    """The party, or none for the set, and the row to take next."""
    now = func.now()
    kind = case((Party.ends_at <= now, 3), (Party.starts_at <= now, 0), else_=2)
    tracks = await session.execute(
        select(Track.grid_again_at, kind, Track.party_id, Track.id)
        .join(Party, Party.id == Track.party_id)
        .outerjoin(TurnRow, TurnRow.track_id == Track.id)
        .where(
            Track.verdict == Verdict.OK,
            Track.starter_id.is_(None),
            Party.ends_at > now - MUSIC_KEPT,
            *_waits(Track),  # type: ignore[arg-type]
        )
        .order_by(
            Track.grid_again_at.asc().nulls_first(),
            kind,
            Party.starts_at,
            Track.party_id,
            TurnRow.place.asc().nulls_last(),
            Track.id,
        )
        .limit(1)
    )
    files = await session.execute(
        select(StarterFile.grid_again_at, StarterFile.id)
        .where(*_waits(StarterFile))  # type: ignore[arg-type]
        .order_by(
            StarterFile.grid_again_at.asc().nulls_first(),
            StarterFile.place.asc().nulls_last(),
            StarterFile.id,
        )
        .limit(1)
    )
    track, file = tracks.first(), files.first()
    if file is None:
        return None if track is None else (track[2], track[3])
    if track is None:
        return None, file[1]
    rested, waited = track[0], file[0]
    if rested != waited:
        first = waited is None or (rested is not None and waited < rested)
    else:
        first = track[1] > 1
    return (None, file[1]) if first else (track[2], track[3])


async def _row(locked: Locked, row_id: uuid.UUID) -> Row | None:
    """The row, if there is still what to measure."""
    if locked.held is None:
        return await locked.session.get(StarterFile, row_id)
    if is_closed(locked.held.party, locked.now):
        return None
    track: Track | None = await locked.session.scalar(
        select(Track).where(
            Track.id == row_id,
            Track.party_id == locked.held.party.id,
            Track.verdict == Verdict.OK,
            Track.starter_id.is_(None),
        )
    )
    return track


def _shown(row: Row) -> tuple[object, ...]:
    """What of it a screen has: with no tempo it mixes by nothing here."""
    grid = row.grid if row.grid is not None and is_mixed(row.grid) else None
    exact = row.exact if grid is not None else None
    return row.file_id, grid, exact, row.sound_from, row.sound_to


@asynccontextmanager
async def _change(locked: Locked, row: Row) -> AsyncIterator[None]:
    """A change of the row; and of the version, and of the queue, when the screen is
    shown another."""
    before = _shown(row)
    yield
    if locked.held is not None and _shown(row) != before:
        locked.held.party.version += 1
        await queue.tuned(locked.held)


async def _settle(locked: Locked, row: Row, grid: Fields, exact: bool) -> None:
    async with _change(locked, row):
        row.grid, row.grid_version, row.exact = grid, VERSION, exact
    row.grid_again_at, row.grid_tries = None, 0


async def take(
    stores: Stores, party_id: uuid.UUID | None, row_id: uuid.UUID
) -> Job | None:
    """The file, for this try. ``None`` -- it is gone, taken, or given up."""
    async with _locked(stores, party_id) as locked:
        row = None if locked is None else await _row(locked, row_id)
        if locked is None or row is None or row.seconds is None:
            return None
        known = row.grid if row.grid_version == VERSION else None
        if known is not None and row.exact is not None:
            return None
        if row.grid_again_at is not None and row.grid_again_at > locked.now:
            return None
        if row.grid_tries >= TRIES_MOST:
            await _settle(
                locked,
                row,
                known or unsure(["not measured: no try of it ended"]),
                False,
            )
            return None
        row.grid_tries += 1
        row.grid_again_at = locked.now + LEASE
        return Job(
            party_id=party_id,
            row_id=row_id,
            file_id=row.file_id or row.id,
            tries=row.grid_tries,
            seconds=row.seconds,
            grid=known,
        )


async def _taken(locked: Locked | None, job: Job) -> Row | None:
    row = None if locked is None else await _row(locked, job.row_id)
    if row is None or row.grid_again_at is None or row.grid_tries != job.tries:
        return None
    return row if (row.file_id or row.id) == job.file_id else None


async def settle(stores: Stores, job: Job, grid: Fields, *, exact: bool) -> bool:
    """All is known of it. ``False`` -- the track is gone, or not ours."""
    async with _locked(stores, job.party_id) as locked:
        row = await _taken(locked, job)
        if row is None or locked is None:
            return False
        await _settle(locked, row, grid, exact)
        return True


async def give_back(
    stores: Stores,
    job: Job,
    *,
    counted: bool,
    rest: timedelta | None = None,
    grid: Fields | None = None,
) -> None:
    """Anybody may take it, at once or after ``rest``. ``grid`` -- it is known, and what
    is left to do is the file."""
    async with _locked(stores, job.party_id) as locked:
        row = await _taken(locked, job)
        if row is None or locked is None:
            return
        if grid is not None:
            async with _change(locked, row):
                row.grid, row.grid_version, row.exact = grid, VERSION, None
        row.grid_again_at = None if rest is None else locked.now + rest
        row.grid_tries -= 0 if counted else 1


async def promise(stores: Stores, job: Job) -> uuid.UUID | None:
    """A name for the file to be put in the place of the one there is."""
    async with _locked(stores, job.party_id) as locked:
        if locked is None or await _taken(locked, job) is None:
            return None
        name, until = uuid.uuid4(), locked.now + HOLD
        locked.session.add(
            Leftover(track_id=name, party_id=job.directory, not_before=until)
        )
        return name


async def replace(
    stores: Stores, job: Job, name: uuid.UUID, size: int, sound: Sound, grid: Fields
) -> bool:
    """The file ``name`` is the track's from now on, with its ``sound`` and ``grid``.
    ``False`` -- there is no track to have it, or it lay so long that it may be deleted:
    it stays a leftover."""
    async with _locked(stores, job.party_id) as locked:
        row = await _taken(locked, job)
        if row is None or locked is None:
            return False
        kept = await locked.session.scalar(
            delete(Leftover)
            .where(Leftover.track_id == name, Leftover.not_before > locked.now)
            .returning(Leftover.track_id)
        )
        if kept is None:
            return False
        locked.session.add(
            Leftover(
                track_id=job.file_id,
                party_id=job.directory,
                not_before=locked.now + LINK,
                was=row.id,
            )
        )
        async with _change(locked, row):
            row.file_id, row.size, row.seconds = name, size, sound.seconds
            row.sound_from, row.sound_to = sound.starts, sound.ends
            row.grid, row.grid_version, row.exact = grid, VERSION, True
        row.grid_again_at, row.grid_tries = None, 0
        return True


async def forsake(stores: Stores, name: uuid.UUID) -> None:
    """The file ``name`` is nobody's, and nothing writes it any more."""
    async with stores.sessions.begin() as session:
        await session.execute(
            update(Leftover)
            .where(Leftover.track_id == name)
            .values(not_before=func.now())
        )
