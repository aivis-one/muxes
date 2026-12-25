"""One track at a time: its file, its grid, and an exact file where it needs one.

If there is a tempo to mix on and Chrome cannot seek in the file, another takes its
place (``exact.py``), and the grid is written with it, by one transaction. THE FIRST IS
LEFT ONLY AFTER the other has gone all its way: it was put into the storage, read back
from there, is byte for byte what was put, ``ffmpeg`` plays all of it, and it is as long
as the music was, to a tenth of a second. Whatever of it fails, the file there was
stays, and the track plays with the plain fade.

ROOM. The first file lies beside the other for an hour. So that the hour never takes the
ten gigabytes under which hosts are refused (``core/disk.py``), nothing is replaced with
less than ``SPARE`` more: the track waits an hour, with its grid.

What is no fault of a file -- the storage is silent, the disk is full, ``grid`` is
stopped -- is not counted against it. What a file does to the model or to ``ffmpeg`` is,
and after the third time it is left with no grid. Nothing here changes whether a track
plays."""

import asyncio
import hashlib
import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core import disk
from app.core.refusals import EVERY_S, Refusals
from app.core.state import Stores
from app.core.storage import StorageError, TrackMissingError
from app.grid import exact, jobs
from app.grid.beats import NoModelError
from app.grid.jobs import Job
from app.grid.judge import Fields, is_mixed, unsure
from app.grid.listen import NotMeasuredError, listen
from app.music.kinds import M4A, NoMusic, kind_of
from app.music.measure import NoCageError, RefusedError, Sound

logger = logging.getLogger(__name__)

_not_given = Refusals(logger, "grid.not_given", "a file is not given by the storage")
_not_measured = Refusals(logger, "grid.not_measured", "a grid is not measured")

NOT_GIVEN = (StorageError, OSError)

SPARE = 10 * 2**30
IDLE_S = 5.0
GIVE_BACK_S = 5.0

READ_S = 120.0
LISTEN_S = 400.0
REPACK_S = 60.0
WRITE_S = 240.0
PLAY_S = 180.0
MARGIN_S = 120.0
BOUND_S = READ_S + LISTEN_S + REPACK_S + WRITE_S + READ_S + PLAY_S + MARGIN_S


async def _within[T](seconds: float, act: Awaitable[T]) -> T:
    """The storage's part of the work; too long is a storage that is silent."""
    try:
        async with asyncio.timeout(seconds):
            return await act
    except TimeoutError:
        raise StorageError("music: too long") from None


def _digest(file: BinaryIO) -> bytes:
    file.seek(0)
    digest = hashlib.sha256()
    while piece := file.read(2**20):
        digest.update(piece)
    file.seek(0)
    return digest.digest()


async def _good(stores: Stores, job: Job, name: UUID, made: BinaryIO) -> Sound | None:
    """The sound of ``name`` of the storage, if it is what was made and plays as the
    first did."""
    with TemporaryFile() as back:
        await _within(READ_S, stores.storage.get(job.directory, name, back))
        same = await asyncio.to_thread(lambda: _digest(back) == _digest(made))
        return await exact.as_before(back, job.seconds, PLAY_S) if same else None


async def _exact(stores: Stores, job: Job, file: BinaryIO, grid: Fields) -> None:
    """Another file in the place of the one there is, or that one stays."""
    kind = await asyncio.to_thread(kind_of, file)
    if isinstance(kind, NoMusic):
        await jobs.settle(stores, job, grid, exact=False)
        return
    good = await asyncio.to_thread(exact.is_exact, file, kind)
    if good or not is_mixed(grid) or kind not in exact.REPACKED:
        await jobs.settle(stores, job, grid, exact=good)
        return
    if disk.is_low(SPARE + 3 * os.fstat(file.fileno()).st_size):
        logger.warning(
            "too little of the disk is free for an exact file",
            extra={"event": "grid.no_room", "ctx": {"track": str(job.row_id)}},
        )
        await jobs.give_back(stores, job, counted=False, rest=jobs.NO_ROOM, grid=grid)
        return
    with TemporaryFile() as made:
        try:
            await exact.repack(file, kind, made, REPACK_S)
        except RefusedError:
            await jobs.settle(stores, job, grid, exact=False)
            return
        name = await jobs.promise(stores, job)
        if name is None:
            return
        put = stores.storage.put(job.directory, name, made, M4A)
        await _within(WRITE_S, put)
        size = os.fstat(made.fileno()).st_size
        sound = await _good(stores, job, name, made)
        if sound is not None:
            if await jobs.replace(stores, job, name, size, sound, grid):
                logger.info(
                    "an exact file is in its place",
                    extra={"event": "grid.exact", "ctx": {"track": str(job.row_id)}},
                )
                return
        else:
            logger.error(
                "the new file is not as the first, which stays",
                extra={"event": "grid.not_same", "ctx": {"track": str(job.row_id)}},
            )
            await jobs.settle(stores, job, grid, exact=False)
        await jobs.forsake(stores, name)


async def _work(stores: Stores, job: Job, model: Path) -> None:
    with TemporaryFile() as file:
        try:
            got = stores.storage.get(job.directory, job.file_id, file)
            await _within(READ_S, got)
        except TrackMissingError:
            if job.party_id is None:  # ``worker`` lays it in again
                await jobs.give_back(stores, job, counted=False, rest=jobs.REST)
                return
            lost = job.grid or unsure(["not measured: the file is lost"])
            await jobs.settle(stores, job, lost, exact=False)
            return
        _not_given.went_well(job.row_id)
        grid = job.grid
        if grid is None:
            grid = await listen(file, model, LISTEN_S)
            logger.info(
                "a grid is measured",
                extra={
                    "event": "grid.measured",
                    "ctx": {
                        "track": str(job.row_id),
                        "sure": is_mixed(grid),
                        "reasons": grid.get("reasons"),
                    },
                },
            )
        try:
            await _exact(stores, job, file, grid)
        except NOT_GIVEN:
            # What was heard is not heard again: only the file is left to do.
            _not_given.failed(job.row_id)
            await jobs.give_back(stores, job, counted=False, rest=jobs.REST, grid=grid)


async def _back(stores: Stores, job: Job, *, counted: bool, rested: bool) -> None:
    try:
        async with asyncio.timeout(GIVE_BACK_S):
            rest = jobs.REST if rested else None
            await jobs.give_back(stores, job, counted=counted, rest=rest)
    except (SQLAlchemyError, OSError):
        logger.exception("a track is not given back")


async def measure_next(stores: Stores, model: Path) -> bool:
    """Take a track and do all of it. ``False`` -- there was none to take."""
    for each in (_not_given, _not_measured):
        each.tell(EVERY_S)
    async with stores.sessions() as session:
        found = await jobs.find(session)
    if found is None:
        return False
    job = await jobs.take(stores, *found)
    if job is None:
        return True
    try:
        await _work(stores, job, model)
    except NOT_GIVEN:
        _not_given.failed(job.row_id)
        await _back(stores, job, counted=False, rested=True)
    except NotMeasuredError:
        _not_measured.failed(job.row_id)
        await _back(stores, job, counted=True, rested=True)
    except (Exception, asyncio.CancelledError) as error:
        # A stop too: the next one takes it at once. What nobody expected may be of
        # the file, and is counted.
        ours = isinstance(error, (NoCageError, NoModelError, asyncio.CancelledError))
        await _back(stores, job, counted=not ours, rested=False)
        raise
    else:
        _not_measured.went_well(job.row_id)
    return True


def measuring(stores: Stores, model: Path) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        return 0 if await measure_next(stores, model) else IDLE_S

    return act
