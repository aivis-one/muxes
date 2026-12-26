"""The tracks that wait to be measured. There is no table of jobs: the job is the
track itself, one that is there and has no verdict.

A worker finds a track with no lock, takes it under the lock of its party, and lets
the lock go: ``again_at`` says that nobody else takes it before ``LEASE`` is out, and
``tries`` is one more. So whoever dies leaves the track to be taken again. A living
one is done sooner: ``DOWNLOAD`` and ``MEASURE`` together are shorter.

What came of it is written under the same lock, and only to a track that is still
there and still taken by the same try. A try that failed for no fault of the file is
given back uncounted. A file the storage does not give rests for ``REST`` (``rest``):
it is never called bad for it, and is in nobody's way meanwhile. A track that is good
enters the queue of its party with its verdict (``app/queue/store.py``).

THE ORDER: what was not tried yet goes first: parties that are not over, the first to
begin first; then those that are. After them what was tried and rested, whoever is free
the longest. So a file that is never given has its turn once a minute, and not before
the ones that nobody has looked at.

A file ``ffmpeg`` refuses is tried ``REFUSALS_MOST`` times. A file no try of which came
to any end -- the worker died with each -- is given up after ``TRIES_MOST``: a worker
is killed for other reasons too, and one file must not kill it for ever.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.music.measure import Sound, Verdict
from app.music.models import Track
from app.parties.locks import Held
from app.parties.models import Party
from app.parties.term import MUSIC_KEPT, is_closed
from app.queue import store as queue

DOWNLOAD = timedelta(minutes=2)
MEASURE = timedelta(minutes=3)
LEASE = timedelta(minutes=6)
REST = timedelta(minutes=1)
LATE = timedelta(hours=1)
"""A track that waits longer than this is late: the owner is told."""

REFUSALS_MOST = 2
TRIES_MOST = 5


@dataclass(frozen=True)
class Job:
    party_id: uuid.UUID
    track_id: uuid.UUID
    tries: int
    """Which try it is: the mark of whoever took it."""


async def find(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID] | None:
    """The party and the track to take next; nobody holds it for us yet."""
    now = func.now()
    found = await session.execute(
        select(Track.party_id, Track.id)
        .join(Party, Party.id == Track.party_id)
        .where(
            Track.verdict.is_(None),
            Track.until.is_(None),
            or_(Track.again_at.is_(None), Track.again_at <= now),
            Party.ends_at > now - MUSIC_KEPT,
        )
        .order_by(
            Track.again_at.asc().nulls_first(),
            Party.ends_at <= now,
            Party.starts_at,
            Track.created_at,
            Track.id,
        )
        .limit(1)
    )
    first = found.first()
    return None if first is None else (first[0], first[1])


async def _of(held: Held, track_id: uuid.UUID) -> Track | None:
    """The track, if it waits for a verdict."""
    found = await held.session.scalar(
        select(Track).where(
            Track.id == track_id,
            Track.party_id == held.party.id,
            Track.verdict.is_(None),
            Track.until.is_(None),
        )
    )
    return found


async def take(held: Held, track_id: uuid.UUID) -> Job | None:
    """The track, for this try. ``None`` -- it is gone, taken or given up."""
    track = await _of(held, track_id)
    if track is None or is_closed(held.party, held.now):
        return None
    if track.again_at is not None and track.again_at > held.now:
        return None
    if track.tries >= TRIES_MOST:
        track.verdict, track.again_at = Verdict.UNPLAYABLE, None
        return None
    track.tries += 1
    track.again_at = held.now + LEASE
    return Job(party_id=held.party.id, track_id=track.id, tries=track.tries)


async def _taken(held: Held, job: Job) -> Track | None:
    track = await _of(held, job.track_id)
    return track if track is not None and track.tries == job.tries else None


async def settle(held: Held, job: Job, result: Sound | Verdict) -> bool:
    """Write what came of it. ``False`` -- the track is gone, or not ours."""
    track = await _taken(held, job)
    if track is None:
        return False
    track.again_at = None
    if isinstance(result, Sound):
        track.verdict = Verdict.OK
        track.seconds, track.loudness = result.seconds, result.loudness
        track.sound_from, track.sound_to = result.starts, result.ends
        await queue.enter(held, [track.id])
    else:
        track.verdict = result
    return True


async def give_back(held: Held, job: Job, *, counted: bool) -> None:
    """Anybody may take it, at once."""
    track = await _taken(held, job)
    if track is not None:
        track.again_at = None
        track.tries -= 0 if counted else 1


async def rest(held: Held, job: Job) -> None:
    """The storage did not give the file, or there was nowhere to put it: nobody takes
    it for ``REST``, and the try is not counted."""
    track = await _taken(held, job)
    if track is not None:
        track.again_at = held.now + REST
        track.tries -= 1
