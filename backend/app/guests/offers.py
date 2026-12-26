"""An offer, from the word of the host to a track of the party.

    waiting -> asking -> copying -> landed -> taken
                  ^________|__________|          any of the three -> failed

- ``take`` -- the host says yes. Whatever can be refused is refused here: from now on
  the offer holds a place of the party and ``places.RESERVED`` of the host's room;
- ``asking`` -- ``worker`` asks comms for the file, by a link to put it by. It is put
  under a name of its own, ``Offer.file_id``, not under that of the track: comms may put
  the same file once more, as long as the link is good, and the type it gives it is what
  the guest's telephone says. A row of ``leftovers`` names that file before the link is
  made, and it is deleted when the link is dead, whatever became of the offer;
- ``copying`` -- the end comes by the feed (``landed``). One that does not come is asked
  for;
- ``landed`` -- ``worker`` reads the file, judges it by the rules of an upload
  (``app/music/upload.py``) and writes it itself, as a track of the party with the type
  it is of. From there it is a track as any other: measured, and put in the queue.

THE LINK is good for ``LINK``, for the request may wait in the queue of comms. It is a
secret, and is kept nowhere: when the answer to a request is lost, the same key is asked
with another link, and comms says that it has it. After a refusal that may pass there is
another key and another link, ``COPIES_MOST`` in all.

Each step is found with no lock, done under the lock of the party and written only if
the offer is still where it was found; between them, while comms or the storage answers,
nothing is held. ``again_at`` keeps a step from being done twice at once. ``worker``
that dies leaves it to be done again.
"""

import asyncio
import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from tempfile import TemporaryFile
from typing import BinaryIO

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.state import Stores
from app.core.storage import PIECE, StorageError, TrackMissingError
from app.guests.comms import Copy, Inbound, InboundError
from app.guests.models import UNDER_WAY, Offer, Status
from app.music import places
from app.music.about import About
from app.music.models import Leftover, Track
from app.music.places import Place
from app.music.upload import NoMusicError, judged
from app.parties.locks import Held, hold_party, hold_person
from app.parties.models import Party
from app.parties.term import GUESTS_KEPT, guests_are_over

logger = logging.getLogger(__name__)

LINK = timedelta(hours=1)
"""How long comms may put the file; agreed with comms."""
AFTER_LINK = timedelta(minutes=5)
"""A file that was on its way as the link died is there by then."""
SILENCE = timedelta(minutes=10)
"""So long nothing is heard of a copy, and it is asked for."""
LEASE = timedelta(minutes=10)
"""Longer than a step may take: a file read, judged and written."""
FILE_S = 300
REST = timedelta(minutes=1)
COPIES_MOST = 3

PASSING = frozenset({"storage_refused", "unavailable"})
"""Failures of a copy that another may not have."""


class Refusal(StrEnum):
    """Why the host's yes comes to nothing; the offer stays as it is."""

    OVER = "over"
    TWICE = "twice"
    TOO_MANY = "too_many"
    NO_ROOM = "no_room"
    NO_DISK = "no_disk"


class Why(StrEnum):
    """Why an offer failed, besides comms' own words."""

    TWICE = "twice"
    CLOSED = "closed"


# -- the word of the host --------------------------------------------------------------


async def _of(held: Held, offer_id: uuid.UUID) -> Offer | None:
    found = await held.session.scalar(
        select(Offer).where(Offer.id == offer_id, Offer.party_id == held.party.id)
    )
    return found


def _ask(held: Held, offer: Offer) -> None:
    """Another request to comms: a key and a name for the file nobody has used."""
    offer.copies += 1
    offer.file_id = uuid.uuid4()
    offer.copy_key = f"{offer.id}:{offer.file_id}"
    offer.status, offer.why, offer.again_at = Status.ASKING, None, None
    held.session.add(
        Leftover(
            track_id=offer.file_id,
            party_id=offer.party_id,
            not_before=held.now + LINK + AFTER_LINK,
        )
    )


async def take(
    held: Held, offer_id: uuid.UUID, *, disk_is_low: bool
) -> Offer | Refusal | None:
    """The host takes the offer; ``held`` -- after the lock of the person. Once more is
    the same: one that is under way, or is a track already, is given as it is. One that
    failed is tried anew. ``None`` -- the party has no such offer."""
    offer = await _of(held, offer_id)
    if offer is None:
        return None
    if offer.status not in (Status.WAITING, Status.FAILED):
        return offer
    session, party = held.session, held.party
    if party.ends_at <= held.now:
        return Refusal.OVER
    if offer.status == Status.FAILED and await already(held, offer.file_unique):
        return Refusal.TWICE  # it was sent again
    if disk_is_low:
        return Refusal.NO_DISK
    if await places.count(session, party.id) >= places.TRACKS_MOST:
        return Refusal.TOO_MANY
    if await places.used(session, party.owner_id) + places.RESERVED > places.ROOM:
        return Refusal.NO_ROOM
    offer.copies = 0
    _ask(held, offer)
    return offer


async def already(held: Held, file_unique: str) -> bool:
    """Is that file offered to the party, or a track of it by an offer."""
    query = select(Offer.id).where(
        Offer.party_id == held.party.id,
        Offer.file_unique == file_unique,
        Offer.status != Status.FAILED,
    )
    return await held.session.scalar(query) is not None


async def drop(held: Held, *which: ColumnElement[bool]) -> None:
    """The offers of the party go; the files there may be of them are named already."""
    await held.session.execute(
        delete(Offer)
        .where(Offer.party_id == held.party.id, *which)
        .execution_options(synchronize_session=False)
    )


# -- the way of the file ---------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """An offer that is to go on, as it was found."""

    party_id: uuid.UUID
    owner_id: uuid.UUID
    offer_id: uuid.UUID
    status: Status
    file: str
    file_id: uuid.UUID
    copy_key: str
    title: str
    artist: str


def _step(offer: Offer, owner_id: uuid.UUID) -> Step:
    if offer.file_id is None or offer.copy_key is None:
        raise ValueError("an offer under way has the name of its file")
    return Step(
        party_id=offer.party_id,
        owner_id=owner_id,
        offer_id=offer.id,
        status=Status(offer.status),
        file=offer.file,
        file_id=offer.file_id,
        copy_key=offer.copy_key,
        title=offer.title,
        artist=offer.artist,
    )


async def _next(stores: Stores) -> Step | None:
    """The next offer to go on, for this process alone until its lease is out."""
    async with stores.sessions() as session:
        found = (
            await session.execute(
                select(Offer.party_id, Offer.id)
                .where(
                    Offer.status.in_(UNDER_WAY),
                    or_(Offer.again_at.is_(None), Offer.again_at <= func.now()),
                )
                .order_by(Offer.again_at.asc().nulls_first(), Offer.created_at)
                .limit(1)
            )
        ).first()
    if found is None:
        return None
    async with stores.sessions.begin() as session:
        held = await hold_party(session, found[0], owner_id=None)
        offer = None if held is None else await _of(held, found[1])
        if held is None or offer is None or offer.status not in UNDER_WAY:
            return None
        if offer.again_at is not None and offer.again_at > held.now:
            return None
        offer.again_at = held.now + LEASE
        return _step(offer, held.party.owner_id)


async def _same(held: Held, step: Step) -> Offer | None:
    """The offer, if it is where the step found it."""
    offer = await _of(held, step.offer_id)
    if offer is None or offer.copy_key != step.copy_key:
        return None
    return offer if offer.status == step.status else None


async def _rest(stores: Stores, step: Step, until: timedelta) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, step.party_id, owner_id=None)
        offer = None if held is None else await _same(held, step)
        if held is not None and offer is not None:
            offer.again_at = held.now + until


def _fail(offer: Offer, why: str) -> None:
    offer.status, offer.why, offer.again_at = Status.FAILED, why, None
    logger.info(
        "a track of a guest did not come: %s",
        why,
        extra={"event": "guests.failed", "ctx": {"offer": str(offer.id), "why": why}},
    )


def ended(held: Held, offer: Offer, copy: Copy) -> None:
    """comms says how the copy ended."""
    if copy.outcome == "stored":
        offer.status, offer.again_at = Status.LANDED, None
    elif copy.failure in PASSING and offer.copies < COPIES_MOST:
        _ask(held, offer)
    else:
        _fail(offer, copy.failure or "unavailable")


async def _hear(stores: Stores, step: Step, copy: Copy) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, step.party_id, owner_id=None)
        offer = None if held is None else await _same(held, step)
        if held is not None and offer is not None:
            ended(held, offer, copy)


async def by_key(session: AsyncSession, key: str, copy: Copy) -> None:
    """The same, by the feed. A key that is of no offer, or of one that has gone on, is
    passed by."""
    party_id = await session.scalar(select(Offer.party_id).where(Offer.copy_key == key))
    if party_id is None:
        return
    held = await hold_party(session, party_id, owner_id=None)
    if held is None:
        return
    offer = await session.scalar(
        select(Offer).where(
            Offer.copy_key == key,
            Offer.party_id == party_id,
            Offer.status.in_((Status.ASKING, Status.COPYING)),
        )
    )
    if offer is not None:
        ended(held, offer, copy)


async def _asking(stores: Stores, comms: Inbound, step: Step) -> None:
    seconds = int(LINK.total_seconds())
    link = await stores.storage.link_to_put(step.party_id, step.file_id, seconds)
    try:
        await comms.copy(step.file, link, step.copy_key)
    except InboundError as error:
        if error.said != "not_found":
            raise
        await _hear(stores, step, Copy("failed", "gone"))
        return
    async with stores.sessions.begin() as session:
        held = await hold_party(session, step.party_id, owner_id=None)
        # The end of the copy may have been heard already.
        offer = None if held is None else await _same(held, step)
        if held is not None and offer is not None:
            offer.status, offer.again_at = Status.COPYING, held.now + SILENCE


async def _copying(stores: Stores, comms: Inbound, step: Step) -> None:
    try:
        copy = await comms.state(step.copy_key)
    except InboundError as error:
        if error.said != "not_found":
            raise
        copy = Copy("failed", "unavailable")  # comms never had it, or forgot it
    if copy.outcome == "pending":
        await _rest(stores, step, SILENCE)
    else:
        await _hear(stores, step, copy)


# -- the file is here ------------------------------------------------------------------


def _looked_at(file: BinaryIO, step: Step) -> tuple[str, int, str, About]:
    """The digest of the file, its size, its type, and what is known of the music."""
    file.seek(0)
    digest = hashlib.sha256()
    while piece := file.read(PIECE):
        digest.update(piece)
    return digest.hexdigest(), file.tell(), *judged(file, step.title, step.artist)


async def _placed(stores: Stores, step: Step, sha256: str, size: int) -> Place | None:
    """A row for the track, its file on the way. No room is asked for: the offer holds
    it. ``None`` -- the offer has gone meanwhile, or has failed."""
    async with stores.sessions.begin() as session:
        await hold_person(session, step.owner_id)
        held = await hold_party(session, step.party_id, owner_id=None)
        offer = None if held is None else await _same(held, step)
        if held is None or offer is None:
            return None
        if guests_are_over(held.party, held.now):
            _fail(offer, Why.CLOSED)
            return None
        if await places.has(held, sha256):
            _fail(offer, Why.TWICE)
            return None
        # One of the same file that is still awaited gives way, as to an upload; and so
        # does the one this very step left when it was cut off.
        await places.forget(held, Track.sha256 == sha256)
        track = Track(
            id=uuid.uuid4(),
            party_id=step.party_id,
            sha256=sha256,
            size=size,
            title=step.title,
            artist=step.artist,
            until=held.now + places.HOLD,
            claimed=True,
        )
        session.add(track)
        return places.place_of(track)


async def _finished(stores: Stores, step: Step, place: Place, known: About) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, step.party_id, owner_id=None)
        offer = None if held is None else await _same(held, step)
        if held is None or offer is None:
            return  # the row of the track, if it is there, runs out by itself
        if await places.finish(held, place.track_id, known) is None:
            offer.again_at = None  # the host's own upload of the same took its place
            return
        offer.status, offer.again_at = Status.TAKEN, None
        offer.track_id = place.track_id


async def _landed(stores: Stores, step: Step) -> None:
    with TemporaryFile() as file:
        try:
            await stores.storage.get(step.party_id, step.file_id, file)
        except TrackMissingError:
            await _hear(stores, step, Copy("failed", "unavailable"))
            return
        try:
            sha256, size, kind, known = await asyncio.to_thread(_looked_at, file, step)
        except NoMusicError as error:
            await _hear(stores, step, Copy("failed", error.why.value))
            return
        place = await _placed(stores, step, sha256, size)
        if place is None:
            return
        await stores.storage.put(place.party_id, place.track_id, file, kind)
    await _finished(stores, step, place, known)


async def go_on(stores: Stores, comms: Inbound) -> bool:
    """One step of one offer. ``False`` -- there was none to take. What fails for the
    moment lets that offer rest, and does not stop the others."""
    step = await _next(stores)
    if step is None:
        return False
    try:
        match step.status:
            case Status.ASKING:
                await _asking(stores, comms, step)
            case Status.COPYING:
                await _copying(stores, comms, step)
            case _:
                async with asyncio.timeout(FILE_S):
                    await _landed(stores, step)
    except (InboundError, StorageError, OSError):
        logger.warning(
            "a track of a guest waits",
            exc_info=True,
            extra={"event": "guests.waits", "ctx": {"offer": str(step.offer_id)}},
        )
        await _rest(stores, step, REST)
    return True


async def tidy(stores: Stores) -> None:
    """The offers of the parties so long over that their guests are not kept."""
    query = (
        select(Offer.party_id)
        .join(Party, Party.id == Offer.party_id)
        .where(Party.ends_at <= func.now() - GUESTS_KEPT)
        .distinct()
    )
    async with stores.sessions() as session:
        found = list(await session.scalars(query))
    for party_id in found:
        async with stores.sessions.begin() as session:
            held = await hold_party(session, party_id, owner_id=None)
            if held is not None and guests_are_over(held.party, held.now):
                await drop(held)
