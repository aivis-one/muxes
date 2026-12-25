"""The starter set in a party: how much of it a party may take, and the taking.

It is one transaction under the lock of the party and a share of the set's
(``app/parties/locks.py``): of two tabs the second finds everything taken, and a party
has the set of before or the new one, never a half of each. The tracks are good at
once, for the set was measured before it was there: they do not pass ``jobs.settle``,
and enter the queue of the party here, in the same transaction."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.music.measure import Verdict
from app.music.models import StarterFile, Track
from app.music.places import TRACKS_MOST, File, count, forget
from app.parties.locks import Held, share_set
from app.parties.models import Party
from app.queue import store as queue


@dataclass(frozen=True)
class Given:
    added: int
    lacked: int
    """So many found no place."""
    left: list[File]
    """The files there may be of the uploads that gave way."""


async def more(session: AsyncSession, party: Party) -> int | None:
    """How many tracks of the set the party has not; ``None`` -- there is no set."""
    has = exists().where(
        Track.party_id == party.id,
        Track.sha256 == StarterFile.sha256,
        Track.until.is_(None),
    )
    found = await session.execute(
        select(func.count(), func.count().filter(~has))
        .select_from(StarterFile)
        .where(StarterFile.place.is_not(None))
    )
    whole, lacks = found.one()
    return int(lacks) if whole else None


async def give(held: Held) -> Given:
    """Every track of the set the party has not, in the order of the set, as many as
    there are places. A file that is there already, whoever brought it, is not put
    twice; one that is still on its way gives way, as to an upload of the same."""
    session, party = held.session, held.party
    await share_set(session)
    left = await forget(held, Track.until <= held.now)
    rows = await session.execute(
        select(Track.sha256, Track.until).where(Track.party_id == party.id)
    )
    mine = {sha256: until is None for sha256, until in rows}
    files = await session.scalars(
        select(StarterFile)
        .where(StarterFile.place.is_not(None))
        .order_by(StarterFile.place)
    )
    free, taken, lacked = TRACKS_MOST - await count(session, party.id), [], 0
    for file in files:
        if mine.get(file.sha256):
            continue
        awaited = file.sha256 in mine  # its place goes over
        if not awaited and free <= 0:
            lacked += 1
            continue
        free -= 0 if awaited else 1
        taken.append(file)
    left += await forget(
        held,
        Track.until.is_not(None),
        Track.sha256.in_([file.sha256 for file in taken]),
    )
    tracks = [
        Track(
            id=uuid4(),
            party_id=party.id,
            starter_id=file.id,
            sha256=file.sha256,
            size=file.size,
            title=file.title,
            artist=file.artist,
            claimed=True,
            verdict=Verdict.OK,
            seconds=file.seconds,
            loudness=file.loudness,
            sound_from=file.sound_from,
            sound_to=file.sound_to,
            # The list goes by it, and these came in the order of the set.
            created_at=held.now + timedelta(microseconds=at),
        )
        for at, file in enumerate(taken)
    ]
    session.add_all(tracks)
    await queue.enter(held, [track.id for track in tracks])
    return Given(added=len(taken), lacked=lacked, left=left)
