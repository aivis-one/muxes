"""One file on its way: from the request to the storage.

The body is written, as it comes, to a file with no name in the temporary
directory: the process stops, and it is gone. Only then is it judged, and a file
that is refused never comes to the storage. What the page said of it is not
believed: the bytes are counted and hashed here, and no header is asked.

Between ``claim`` and ``finish`` (``app/music/places.py``) neither a lock nor a
connection to the database is held: a file takes minutes to come.
"""

import asyncio
import hashlib
import logging
import uuid
from collections.abc import AsyncIterable
from enum import Enum
from tempfile import TemporaryFile
from typing import BinaryIO

from app.core.state import Core
from app.core.storage import StorageError
from app.music import places
from app.music.about import About, about
from app.music.kinds import NoMusic, kind_of
from app.music.models import Track
from app.music.places import Place
from app.parties.locks import hold_party

logger = logging.getLogger(__name__)

# How much is gathered before it goes to the disk, off the loop.
_PIECE = 2**20


class BrokenError(Exception):
    """What came is not what was announced, or it came too long."""


class NoMusicError(Exception):
    """The file is not taken for what it is."""

    def __init__(self, why: NoMusic) -> None:
        super().__init__()
        self.why = why


class Written(Enum):
    """Is there a file in the storage."""

    NO = "no"
    PERHAPS = "perhaps"
    YES = "yes"


async def _receive(body: AsyncIterable[bytes], place: Place, file: BinaryIO) -> None:
    digest, size, piece = hashlib.sha256(), 0, bytearray()

    def write(data: bytes) -> None:
        digest.update(data)
        file.write(data)

    async for chunk in body:
        size += len(chunk)
        if size > place.size:
            raise BrokenError
        piece += chunk
        if len(piece) >= _PIECE:
            await asyncio.to_thread(write, bytes(piece))
            piece.clear()
    await asyncio.to_thread(write, bytes(piece))
    if size != place.size or digest.hexdigest() != place.sha256:
        raise BrokenError


def judged(file: BinaryIO, title: str, artist: str) -> tuple[str, About]:
    """The type of the music in the file, and what is known of it: by its tags, and
    with nothing in them ``title`` and ``artist``."""
    kind = kind_of(file)
    if isinstance(kind, NoMusic):
        raise NoMusicError(kind)
    found = about(file, kind, "")
    artist = found.artist or ("" if found.title else artist)
    title = found.title or title
    file.seek(0)
    return kind, About(title=title, artist=artist, seconds=found.seconds)


async def upload(
    core: Core, owner_id: uuid.UUID, place: Place, body: AsyncIterable[bytes]
) -> Track | None:
    """The track, its file in the storage; ``None`` -- the row was removed
    meanwhile, and the file with it. Whatever fails leaves the place free and the
    storage empty, or the file written down."""
    written = Written.NO
    try:
        with TemporaryFile() as file:
            try:
                async with asyncio.timeout(places.BODY.total_seconds()):
                    await _receive(body, place, file)
            except TimeoutError:
                raise BrokenError from None
            kind, known = await asyncio.to_thread(
                judged, file, place.title, place.artist
            )
            written = Written.PERHAPS
            try:
                async with asyncio.timeout(places.WRITE.total_seconds()):
                    await core.storage.put(place.party_id, place.track_id, file, kind)
            except TimeoutError:
                raise StorageError("music: too long to write") from None
            written = Written.YES
        async with core.sessions.begin() as session:
            held = await hold_party(session, place.party_id, owner_id=owner_id)
            track = None
            if held is not None:
                track = await places.finish(held, place.track_id, known)
    except Exception:
        await _give_back(core, place, written)
        raise
    if track is None:
        await places.sweep(core, [(place.party_id, place.track_id)])
    return track


async def _give_back(core: Core, place: Place, written: Written) -> None:
    """The upload is over with nothing. A failure here hides none that led to it:
    the row stays to its term."""
    try:
        async with core.sessions.begin() as session:
            held = await hold_party(session, place.party_id, owner_id=None)
            if held is not None:
                # A commit whose answer was lost: the track is there.
                mine = (Track.id == place.track_id, Track.until.is_not(None))
                await places.forget(held, *mine)
            if written is Written.NO:
                await places.strike(session, [(place.party_id, place.track_id)])
    except Exception:
        logger.exception("the place of an upload is not given back")
