"""The music of a party: its list, its uploads, its removal.

A FILE TAKES TWO REQUESTS. The first, ``POST .../tracks``, asks for a place and is
small: whatever can be refused without the file is refused there, at once. The
second, ``PUT /api/v1/uploads/...``, is the file itself. A browser shows an answer
that came before the end of a body only when the whole body is sent (seen in
Chrome 159: 27 s for 50 MB at 2 MB/s), and on a slow line sends the body again.

The second has a path of its own: ``primer.yaml`` lets large bodies through by the
beginning of an address, and there only.

What is wrong with a file is ``fields: {"file": <word>}`` of ``invalid``; the words
are ``Refusal``, ``NoMusic`` and ``broken``. ``at_once`` and ``no_disk`` are said by
either request, and are of the moment: the same file may be taken later. ``conflict``
of the first is a party that is over; of the second -- the place has served, and the
page takes another."""

import errno
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import ClientDisconnect

from app.access.rules import PartyRead, PartyUpload, PartyWrite, Seen, id_of
from app.access.sessions import Person
from app.core.database import get_db_reader
from app.core.errors import PHRASE, AppError, ErrorClass, invalid_fields
from app.core.state import Core, get_core
from app.core.storage import StorageError
from app.music import places
from app.music.jobs import LATE
from app.music.models import StarterFile, Track
from app.music.places import ROOM, TRACKS_MOST, Place, Refusal
from app.music.upload import BrokenError, NoMusicError, upload
from app.parties.locks import Held, hold_party
from app.starter.give import give, more

logger = logging.getLogger(__name__)

BROKEN = "broken"

router = APIRouter(prefix="/api/v1", tags=["music"])


class File(BaseModel):
    """What the page says of a file before it sends it."""

    name: str
    size: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}\z")


class Taken(BaseModel):
    """The place given to a file."""

    id: uuid.UUID


class Origin(BaseModel):
    """Where a track of the starter set is from, and the license it is under."""

    source: str
    license: str
    license_url: str


class TrackView(BaseModel):
    """A track as the owner sees it. No title -- nothing said it; no length -- the
    file does not say. ``verdict`` -- what the measure found (``Verdict``); none -- it
    is still to come. ``late`` -- it waits for that longer than it should.
    ``origin`` -- of a track of the starter set."""

    id: uuid.UUID
    title: str
    artist: str
    seconds: float | None
    verdict: str | None
    late: bool = False
    origin: Origin | None = None


class Music(BaseModel):
    """The tracks of the party in the order they came, and what is left: of the
    places of the party, and of the bytes of its owner's room. ``starter`` -- how many
    tracks of the starter set the party has not; none -- there is no set."""

    tracks: list[TrackView]
    most: int
    used: int
    room: int
    starter: int | None


class Added(BaseModel):
    """What came of the button: so many tracks added, so many found no place."""

    added: int
    lacked: int


def _view(
    track: Track, file: StarterFile | None = None, *, late: bool = False
) -> TrackView:
    return TrackView(
        id=track.id,
        title=track.title,
        artist=track.artist,
        seconds=track.seconds,
        verdict=track.verdict,
        late=late,
        origin=None
        if file is None
        else Origin(
            source=file.source, license=file.license, license_url=file.license_url
        ),
    )


def _not_found() -> AppError:
    return AppError(ErrorClass.NOT_FOUND, PHRASE[ErrorClass.NOT_FOUND])


@router.get("/parties/{party_id}/tracks")
async def every(
    seen: Annotated[Seen, Depends(PartyRead())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
) -> Music:
    there = await session.execute(
        select(
            Track,
            StarterFile,
            and_(Track.verdict.is_(None), Track.created_at < func.now() - LATE),
        )
        .outerjoin(StarterFile, StarterFile.id == Track.starter_id)
        .where(Track.party_id == seen.party.id, Track.until.is_(None))
        .order_by(Track.created_at, Track.id)
    )
    return Music(
        tracks=[_view(track, file, late=late) for track, file, late in there],
        most=TRACKS_MOST,
        used=await places.used(session, seen.party.owner_id),
        room=ROOM,
        starter=await more(session, seen.party),
    )


@router.post("/parties/{party_id}/tracks", status_code=201)
async def take(
    file: File,
    held: Annotated[Held, Depends(PartyWrite(owner_first=True))],
    core: Annotated[Core, Depends(get_core)],
) -> Taken:
    """A place for one file."""
    if held.party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")
    place = await places.take(
        held,
        name=file.name,
        size=file.size,
        sha256=file.sha256,
        disk_is_low=core.arriving.disk_is_low(),
    )
    if isinstance(place, Refusal):
        raise invalid_fields({"file": place})
    return Taken(id=place.track_id)


@router.post("/parties/{party_id}/starter")
async def take_starter(
    held: Annotated[Held, Depends(PartyWrite())],
    core: Annotated[Core, Depends(get_core)],
    after: BackgroundTasks,
) -> Added:
    """The starter set, as much of it as the party has not and has places for. Once
    more, or with no set, it adds nothing."""
    if held.party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")
    given = await give(held)
    after.add_task(places.sweep_due, core, given.left)
    return Added(added=given.added, lacked=given.lacked)


@router.put("/uploads/{party_id}/{track_id}")
async def receive(
    request: Request,
    track_id: str,
    mine: Annotated[tuple[Person, uuid.UUID], Depends(PartyUpload())],
    core: Annotated[Core, Depends(get_core)],
) -> TrackView:
    """The file of a place, as it is: the body is nothing else."""
    person, party_id = mine
    # Before the place is claimed: refused, it is still good.
    with core.arriving.one(person.id) as coming:
        if isinstance(coming, Refusal):
            raise invalid_fields({"file": coming})
        async with core.sessions.begin() as session:
            held = await hold_party(session, party_id, owner_id=person.id)
            place = await places.claim(held, id_of(track_id)) if held else None
        if place is None:
            raise _not_found()
        if isinstance(place, bool):
            raise AppError(ErrorClass.CONFLICT, "The place has served")
        coming.size = place.size
        track = await _stored(core, person, place, request)
    if track is not None:
        return _view(track)
    async with core.sessions.begin() as session:
        held = await hold_party(session, party_id, owner_id=person.id)
        there = held is not None and await places.has(held, place.sha256)
    raise invalid_fields({"file": Refusal.TWICE}) if there else _not_found()


async def _stored(
    core: Core, person: Person, place: Place, request: Request
) -> Track | None:
    """``upload``, and what is wrong with the file in the words of the API."""
    try:
        return await upload(core, person.id, place, request.stream())
    except NoMusicError as refused:
        raise invalid_fields({"file": refused.why}) from None
    except (BrokenError, ClientDisconnect):  # nobody reads the answer to the second
        raise invalid_fields({"file": BROKEN}) from None
    except StorageError:
        logger.exception("a file is not stored", extra={"event": "music.not_stored"})
        raise AppError(ErrorClass.UNAVAILABLE, PHRASE[ErrorClass.UNAVAILABLE]) from None
    except OSError as error:
        if error.errno not in (errno.ENOSPC, errno.EDQUOT):
            raise
        logger.exception("the disk is full", extra={"event": "disk.full"})
        raise invalid_fields({"file": Refusal.NO_DISK}) from None


@router.delete("/parties/{party_id}/tracks/{track_id}", status_code=204)
async def remove(
    track_id: str,
    held: Annotated[Held, Depends(PartyWrite())],
    core: Annotated[Core, Depends(get_core)],
    after: BackgroundTasks,
) -> None:
    """For good; one that is still awaited too."""
    number = id_of(track_id)
    there = await held.session.scalar(
        select(Track.id).where(Track.id == number, Track.party_id == held.party.id)
    )
    if there is None:
        raise _not_found()
    left = await places.forget(held, Track.id == number)
    after.add_task(places.sweep_due, core, left)
