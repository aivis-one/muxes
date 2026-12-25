"""The starter set of the server: ``worker`` takes it from the package the machine has
mounted and keeps it in the storage, one file for all the parties.

A PASS, at the start and every five minutes:

1. the package is read and measured, once in the life of the process, for it does not
   change under it; what was measured before is known by its fingerprint;
2. whatever is wrong with it -- the set there is stays, and the words go to the
   administrator (``Starter.said``, then ``/health`` of ``app``);
3. every file has a row, then lies in the storage: one that is not there is put. So the
   set comes back by itself after a reinstall, and after a worker killed half-way;
4. in one transaction the package becomes the set. No package -- there is no set;
5. a file of no set that no party has goes, through ``leftovers``.

The parties are not touched: a track taken stays though the set is another now.

KNOWN CEILING: a wiped storage does not get back the tracks of a set before.
1. Mechanism: a file is put from the package, and the package of now has not the files a
   newer set has dropped; the parties that took them keep rows with no file.
2. Status: acknowledged by design: the music is in no backup.
3. Card: none -- the owner's decision on the storage covers it.
4. Trigger: a server made anew while parties with an older set are still to come.
5. Fix: a set never drops a file, it marks one as not given any more.
6. Rejected: several versions of the package at once -- the machine mounts one.

THE LOCK of the set is held for 3, 4 and 5 alone, each a moment, never while a file is
measured or put. Nothing here may stop the measuring beside it: every wait has an end
shorter than the loop's word, and a failure nobody expected is a pause and a line for
the administrator, not the end of the process."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import disk
from app.core.state import Stores
from app.core.storage import StorageError
from app.music.measure import NoCageError, Sound
from app.music.models import Leftover, Starter, StarterFile, Track
from app.music.places import SET, WRITE, hurry
from app.parties.locks import hold_set
from app.starter.package import Entry, Problem, listen, read
from app.worker.pulse import Loop

logger = logging.getLogger(__name__)

DIRECTORY = Path("/srv/starter")
"""Where the machine mounts the package (primer.yaml ``packages.starter``)."""

REST_S = 300.0
# What /health takes: ten lines, two of them kept for the disk and for ``grid``, the
# first of ours and the last saying what they are.
SAID_MOST = 6
SAID_LONGEST = 250

NONE = (
    "There is no starter set on this server: the passport names no package `starter`. "
    "Everything else works."
)
REFUSED = (
    "The starter set is refused; parties have the one before it, if there was any:"
)
WAITS = "The starter set is not laid in the storage yet, and is tried again by itself: "
FAILED = "The starter set could not be looked at: the log of `worker` says why."
NO_CAGE = "ffmpeg cannot be shut in on this server, so nothing can be measured"


class DiskLowError(StorageError):
    """No new file is laid: the set there is stays, and the loop comes again."""


@dataclass(frozen=True)
class Good:
    """A track of a package that is taken."""

    entry: Entry
    sound: Sound


def _lines(problems: Sequence[Problem]) -> list[str]:
    said = [each.said[:SAID_LONGEST] for each in problems[:SAID_MOST]]
    more = len(problems) - len(said)
    return [REFUSED, *said, *([f"and {more} more"] if more else [])]


async def say(session: AsyncSession, lines: list[str]) -> None:
    await session.execute(update(Starter).values(said=lines))


async def _drop(session: AsyncSession, now: datetime) -> int:
    """The files of no set that no party has are left over. One may still be on its way
    from a worker that was cut off: they wait as long as a file is written."""
    unused = await session.execute(
        delete(StarterFile)
        .where(
            StarterFile.place.is_(None),
            ~exists().where(Track.starter_id == StarterFile.id),
        )
        .returning(StarterFile.id, StarterFile.file_id)
        .execution_options(synchronize_session=False)
    )
    rows, gone = [], []
    for number, other in unused:
        gone.append(number)
        file = other or number
        rows.append({"track_id": file, "party_id": SET, "not_before": now + WRITE})
    await hurry(session, gone, now)
    if rows:
        await session.execute(insert(Leftover), rows)
    return len(rows)


async def _drop_unused(stores: Stores) -> None:
    async with stores.sessions.begin() as session:
        await _drop(session, await hold_set(session))


async def _rows(stores: Stores, goods: Sequence[Good]) -> dict[str, UUID]:
    """The number of every file by its fingerprint, each with a row."""
    async with stores.sessions.begin() as session:
        await hold_set(session)
        found = await session.execute(
            select(StarterFile.sha256, StarterFile.id, StarterFile.file_id)
        )
        numbers = {sha256: other or number for sha256, number, other in found}
        for good in goods:
            entry, sound = good.entry, good.sound
            if entry.sha256 in numbers:
                continue
            numbers[entry.sha256] = uuid4()
            session.add(
                StarterFile(
                    id=numbers[entry.sha256],
                    sha256=entry.sha256,
                    size=entry.size,
                    title=entry.title,
                    artist=entry.artist,
                    source=entry.source,
                    license=entry.license,
                    license_url=entry.license_url,
                    seconds=sound.seconds,
                    loudness=sound.loudness,
                    sound_from=sound.starts,
                    sound_to=sound.ends,
                )
            )
    return numbers


async def _name(stores: Stores, number: UUID, entry: Entry) -> UUID | None:
    """What to put the package's own file as, when ``number`` is not in the storage. A
    file that was put in the place of another (``app/grid``) went: it takes a new name,
    for the first one may be still to be deleted, and is made exact once more. ``None``
    -- another took its place this very moment."""
    async with stores.sessions.begin() as session:
        now = await hold_set(session)
        row = await session.scalar(
            select(StarterFile).where(StarterFile.sha256 == entry.sha256)
        )
        if row is None or (row.file_id or row.id) != number:
            return None
        if row.file_id is not None:
            gone = Leftover(track_id=number, party_id=SET, not_before=now + WRITE)
            session.add(gone)
            row.file_id, row.exact, row.size = uuid4(), None, entry.size
            row.grid_again_at = None
        return row.file_id or row.id


async def _put(stores: Stores, number: UUID, entry: Entry) -> bool:
    """The file is in the storage; ``True`` -- it was not."""
    if await stores.storage.exists(SET, number):
        return False
    if disk.is_low():
        raise DiskLowError("music: too little of the disk is free")
    name = await _name(stores, number, entry)
    if name is None:
        return False
    try:
        async with asyncio.timeout(WRITE.total_seconds()):
            with entry.file.open("rb") as file:
                await stores.storage.put(SET, name, file, entry.kind)
    except TimeoutError:
        raise StorageError("music: too long to write") from None
    return True


async def _become(stores: Stores, goods: Sequence[Good], lines: list[str]) -> bool:
    """``goods`` are the set from now on; ``True`` -- it is another than it was."""
    async with stores.sessions.begin() as session:
        await hold_set(session)
        every = {row.sha256: row for row in await session.scalars(select(StarterFile))}
        places = {good.entry.sha256: at for at, good in enumerate(goods, 1)}
        if not places.keys() <= every.keys():
            raise StorageError("music: a file of the set went meanwhile")
        changed = any(row.place != places.get(row.sha256) for row in every.values())
        for sha256, row in every.items():
            row.place = places.get(sha256)
        for entry in (good.entry for good in goods):
            row = every[entry.sha256]
            row.title, row.artist = entry.title, entry.artist
            row.source, row.license = entry.source, entry.license
            row.license_url = entry.license_url
        await say(session, lines)
    return changed


class Keeper:
    """The passes of one process; ``loop`` is told of every step."""

    def __init__(self, stores: Stores, loop: Loop, directory: Path) -> None:
        self._stores = stores
        self._loop = loop
        self._directory = directory
        self._judged: list[Good] | list[Problem] | None = None

    async def _known(self) -> dict[str, Sound]:
        async with self._stores.sessions() as session:
            rows = list(await session.scalars(select(StarterFile)))
        return {
            row.sha256: Sound(row.seconds, row.loudness, row.sound_from, row.sound_to)
            for row in rows
        }

    async def _judge(self) -> list[Good] | list[Problem]:
        """Everything that is wrong with the package is found, not the first alone."""
        known = await self._known()
        entries, problems = await asyncio.to_thread(read, self._directory)
        goods = []
        for entry in entries:
            self._loop.step()
            try:
                heard = known.get(entry.sha256) or await listen(entry)
            except NoCageError:
                problems.append(Problem(NO_CAGE, NO_CAGE))
                break
            if isinstance(heard, Problem):
                problems.append(heard)
            else:
                goods.append(Good(entry, heard))
        return problems or goods

    async def _pass(self) -> None:
        if not self._directory.is_dir():
            await _become(self._stores, [], [NONE])
            await _drop_unused(self._stores)
            return
        if self._judged is None:
            self._judged = await self._judge()
            problems = [each for each in self._judged if isinstance(each, Problem)]
            for each in problems:
                logger.warning(
                    "the starter set is refused: %s",
                    each.said,
                    extra={"event": "starter.refused"},
                )
        problems = [each for each in self._judged if isinstance(each, Problem)]
        if problems:
            async with self._stores.sessions.begin() as session:
                await hold_set(session)
                await say(session, _lines(problems))
            await _drop_unused(self._stores)
            return
        goods = [each for each in self._judged if isinstance(each, Good)]
        numbers = await _rows(self._stores, goods)
        put = 0
        for good in goods:
            self._loop.step()
            put += await _put(self._stores, numbers[good.entry.sha256], good.entry)
        changed = await _become(self._stores, goods, [])
        await _drop_unused(self._stores)
        if put or changed:
            logger.info(
                "the starter set is there: %s tracks, %s files put",
                len(goods),
                put,
                extra={
                    "event": "starter.laid",
                    "ctx": {"tracks": len(goods), "put": put},
                },
            )

    async def _say(self, line: str) -> None:
        try:
            async with self._stores.sessions.begin() as session:
                await hold_set(session)
                await say(session, [line])
        except (SQLAlchemyError, OSError):
            logger.exception("nothing is said of the starter set")

    async def act(self) -> float:
        """One pass, and how long to rest after it. A storage or a database that is
        down is the loop's to wait for (``app/worker/work.py``)."""
        try:
            await self._pass()
        except (StorageError, SQLAlchemyError, OSError) as error:
            await self._say(WAITS + type(error).__name__)
            raise
        except Exception:
            logger.exception(
                "the starter set is not looked at", extra={"event": "starter.failed"}
            )
            await self._say(FAILED)
        return REST_S
