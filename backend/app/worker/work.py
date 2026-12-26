"""The loops of the worker: two measure tracks, one tidies up, one keeps the starter set
(``app/starter/keep.py``), four are of the guests (``app/guests``): one reads what they
sent the bot, one posts the answers, one brings the tracks their host took, one keeps
the messages to the hosts true; and one has a language model write lines for the fly
(``app/mc/host.py``). The last five speak with comms: while it is down they wait, no
longer than ``GUESTS_PAUSE_S``, for a guest waits for an answer, and the others go on.

A failure that is no fault of a file stops nobody for good. A file the storage does
not give rests a minute, and the loop takes the next at once: one bad file, a hundred
of them or a storage that is down are the same to it, and nothing is lost by any. When
it is the database that is down there is nothing to take: the loop waits, each time
twice as long, and tries for ever; the track in hand is taken again when its lease
runs out."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from tempfile import TemporaryFile

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.refusals import EVERY_S, Refusals
from app.core.state import Stores
from app.core.storage import StorageError, TrackMissingError
from app.guests import asks, feed, offers, post
from app.guests.comms import Inbound, InboundError
from app.mc import host
from app.music import jobs
from app.music.jobs import Job
from app.music.measure import NoCageError, RefusedError, Sound, Verdict, measure
from app.parties.locks import hold_party
from app.starter.package import MEASURE_S, TRIES
from app.worker.pulse import Loop
from app.worker.tidy import tidy

logger = logging.getLogger(__name__)

_not_given = Refusals(logger, "music.not_given", "a file is not given by the storage")

# The storage does not give a file, or the disk does not take it: no fault of a file.
NOT_GIVEN = (StorageError, OSError)
# The loop waits, and does not end.
DOWN = (*NOT_GIVEN, SQLAlchemyError, InboundError, RedisError)

MEASURE_AT_ONCE = 2
IDLE_S = 2.0
TIDY_S = 60.0
PAUSE_LEAST_S = 5.0
PAUSE_MOST_S = 300.0
GUESTS_IDLE_S = 1.0
GUESTS_PAUSE_S = 15.0
# The database's part of a step, and that of a stop.
MARGIN_S = 60.0
GIVE_BACK_S = 5.0

MEASURE_BOUND_S = (jobs.DOWNLOAD + jobs.MEASURE).total_seconds() + MARGIN_S
# A pass of tidying steps at its ends alone: a storage that hangs takes half a minute
# to say no, and a minute of that ends the pass (``places.FAILURES_S``).
TIDY_BOUND_S = 15 * 60.0
# The longest step of the starter set is a track measured as often as it may be; to
# write a file, or to wait for the lock of the set, is less.
STARTER_BOUND_S = TRIES * MEASURE_S + MARGIN_S
# A track of a guest read and written; a page of events is much less.
GUESTS_BOUND_S = offers.FILE_S + 2 * MARGIN_S


async def _take(stores: Stores) -> Job | None:
    """The next track, or ``None``: there is none, or somebody was before us."""
    async with stores.sessions() as session:
        found = await jobs.find(session)
    if found is None:
        return None
    party_id, track_id = found
    async with stores.sessions.begin() as session:
        held = await hold_party(session, party_id, owner_id=None)
        return None if held is None else await jobs.take(held, track_id)


async def _settle(stores: Stores, job: Job, result: Sound | Verdict) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, job.party_id, owner_id=None)
        written = held is not None and await jobs.settle(held, job, result)
    verdict = Verdict.OK if isinstance(result, Sound) else result
    logger.info(
        "a track is measured: %s",
        verdict if written else "gone meanwhile",
        extra={
            "event": "music.measured",
            "ctx": {"track": str(job.track_id), "verdict": verdict, "kept": written},
        },
    )


async def _give_back(stores: Stores, job: Job, *, counted: bool) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, job.party_id, owner_id=None)
        if held is not None:
            await jobs.give_back(held, job, counted=counted)


async def _rest(stores: Stores, job: Job) -> None:
    async with stores.sessions.begin() as session:
        held = await hold_party(session, job.party_id, owner_id=None)
        if held is not None:
            await jobs.rest(held, job)


async def _judged(stores: Stores, job: Job) -> Sound | Verdict | None:
    """What the track is; ``None`` -- refused, and to be tried once more."""
    with TemporaryFile() as file:
        try:
            async with asyncio.timeout(jobs.DOWNLOAD.total_seconds()):
                await stores.storage.get(job.party_id, job.track_id, file)
        except TrackMissingError:
            return Verdict.LOST
        except TimeoutError:
            raise StorageError("music: too long to read") from None
        try:
            return await measure(file, jobs.MEASURE.total_seconds())
        except RefusedError:
            last = job.tries >= jobs.REFUSALS_MOST
            return Verdict.UNPLAYABLE if last else None


async def measure_next(stores: Stores) -> bool:
    """Take a track and measure it, or let it rest. ``False`` -- there was none to
    take."""
    _not_given.tell(EVERY_S)
    job = await _take(stores)
    if job is None:
        return False
    try:
        result = await _judged(stores, job)
    except NOT_GIVEN:
        _not_given.failed(job.track_id)
        await _rest(stores, job)
        return True
    except (Exception, asyncio.CancelledError) as error:
        # A stop too: the next worker takes it at once. No longer than GIVE_BACK_S,
        # for the machine waits; if not, the lease runs out by itself. What nobody
        # expected may be of the file, and is counted.
        counted = not isinstance(error, (NoCageError, asyncio.CancelledError))
        try:
            async with asyncio.timeout(GIVE_BACK_S):
                await _give_back(stores, job, counted=counted)
        except (SQLAlchemyError, OSError):
            logger.exception("a track is not given back")
        raise
    _not_given.went_well(job.track_id)
    if result is None:
        await _give_back(stores, job, counted=True)
    else:
        await _settle(stores, job, result)
    return True


async def turn(
    loop: Loop, act: Callable[[], Awaitable[float]], most: float = PAUSE_MOST_S
) -> None:
    """``act`` for ever; it says how long to rest after it. When something is down it
    waits no longer than ``most``."""
    pause = PAUSE_LEAST_S
    while True:
        loop.step()
        try:
            rest = await act()
            pause = PAUSE_LEAST_S
        except DOWN:
            logger.exception(
                "%s waits %s s",
                loop.name,
                min(pause, most),
                extra={"event": "worker.waits"},
            )
            rest, pause = min(pause, most), min(2 * pause, PAUSE_MOST_S)
        loop.rest(rest)
        await asyncio.sleep(rest)


def measuring(stores: Stores) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        return 0 if await measure_next(stores) else IDLE_S

    return act


def tidying(stores: Stores) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        await feed.tidy(stores)
        if not await tidy(stores):
            raise StorageError("music: the storage is silent, and files are left")
        return TIDY_S

    return act


def reading(reader: feed.Reader) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        return 0 if await reader.read() else GUESTS_IDLE_S

    return act


def posting(stores: Stores, events: Redis) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        return 0 if await post.post(stores, events) else GUESTS_IDLE_S

    return act


def hosting(
    stores: Stores, comms: Inbound, book: Mapping[str, str]
) -> Callable[[], Awaitable[float]]:
    breath = host.Breath()

    async def act() -> float:
        await host.step(stores, comms, book, breath)
        return GUESTS_IDLE_S

    return act


def bringing(stores: Stores, comms: Inbound) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        # What needs nobody goes first: it is done though comms is down.
        found = await offers.conclude(stores) or await offers.go_on(stores, comms)
        return 0 if found else GUESTS_IDLE_S

    return act


def asking(stores: Stores, comms: Inbound) -> Callable[[], Awaitable[float]]:
    async def act() -> float:
        return 0 if await asks.go_on(stores, comms) else GUESTS_IDLE_S

    return act
