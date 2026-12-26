"""The process beside ``app``: ``python -m app.worker``.

It measures the tracks, removes what is out of its term (``work.py``), keeps the starter
set (``app/starter/keep.py``) and speaks with the guests through comms (``app/guests``):
it reads what they sent the bot, answers, asks the hosts, and brings the tracks they
took. With the option ``llm`` it has lines for the fly written by a model
(``app/mc/host.py``). It has the database, the storage, and comms with its Redis; while
comms is down the rest is
done. It does not start on a schema that is not of this code: ``restart`` tries again,
and the machine migrates first.

Where ``ffmpeg`` cannot be shut in (``app/music/cage.py``) nothing is measured, and the
log says so at every start, and which layer of the cage is not there; the rest is done.

SIGTERM: the loops are cancelled, ``ffmpeg`` killed, the tracks given back."""

import asyncio
import contextlib
import json
import logging
import logging.config
import signal
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import WorkerSettings
from app.core.database import make_engine, make_sessions, read_revision, script_head
from app.core.redis import make_redis
from app.core.storage import Storage
from app.guests.comms import Inbound
from app.guests.feed import Reader
from app.mc import book
from app.music import cage
from app.music.measure import NoCageError, check_cage
from app.starter.keep import DIRECTORY, Keeper
from app.worker.pulse import Loop, Pulse
from app.worker.work import (
    GUESTS_BOUND_S,
    GUESTS_PAUSE_S,
    MEASURE_AT_ONCE,
    MEASURE_BOUND_S,
    PAUSE_MOST_S,
    STARTER_BOUND_S,
    TIDY_BOUND_S,
    asking,
    bringing,
    hosting,
    measuring,
    posting,
    reading,
    tidying,
    turn,
)

LOGGING = Path(__file__).resolve().parent.parent.parent / "logging.json"

logger = logging.getLogger("app.worker")


@dataclass(frozen=True)
class Own:
    """The ``Stores`` of the worker."""

    sessions: async_sessionmaker[AsyncSession]
    storage: Storage


async def _can_measure() -> bool:
    try:
        if not cage.is_hidden():
            raise NoCageError("dumpable: the memory of the worker is not hidden")
        await check_cage()
    except NoCageError as error:
        logger.exception(
            "nothing is measured, ffmpeg cannot be shut in: %s",
            error,
            extra={"event": "worker.no_cage", "ctx": {"why": str(error)}},
        )
        return False
    return True


async def run(settings: WorkerSettings) -> None:
    """Until SIGTERM."""
    engine = make_engine(settings.database_url.get_secret_value())
    storage = Storage(settings)
    own = Own(sessions=make_sessions(engine), storage=storage)
    comms = Inbound(
        settings.comms_api_url, settings.comms_service_token.get_secret_value()
    )
    events = make_redis(settings.comms_events_url.get_secret_value())
    over = asyncio.Event()
    running = asyncio.get_running_loop()
    for each in (signal.SIGTERM, signal.SIGINT):
        running.add_signal_handler(each, over.set)
    try:
        head = script_head()
        if (revision := await read_revision(engine)) != head:
            raise RuntimeError(f"the schema is {revision}, this code is of {head}")
        starter = Loop("starter", STARTER_BOUND_S)
        of_guests = [
            (Loop("feed", GUESTS_BOUND_S), reading(Reader(own, comms))),
            (Loop("post", GUESTS_BOUND_S), posting(own, events)),
            (Loop("offers", GUESTS_BOUND_S), bringing(own, comms)),
            (Loop("asks", GUESTS_BOUND_S), asking(own, comms)),
        ]
        if settings.llm_enabled and (role := book.read()) is not None:
            of_guests.append((Loop("lines", GUESTS_BOUND_S), hosting(own, comms, role)))
        guests = {loop for loop, _ in of_guests}
        work = [
            (Loop("tidy", TIDY_BOUND_S), tidying(own)),
            (starter, Keeper(own, starter, DIRECTORY).act),
            *of_guests,
        ]
        if await _can_measure():
            work += [
                (Loop(f"measure-{number}", MEASURE_BOUND_S), measuring(own))
                for number in range(MEASURE_AT_ONCE)
            ]
        pulse = Pulse([loop for loop, _ in work])
        pulse.start()
        async with storage.opened(), comms.opened():
            tasks = [
                asyncio.create_task(
                    turn(loop, act, GUESTS_PAUSE_S if loop in guests else PAUSE_MOST_S)
                )
                for loop, act in work
            ]
            logger.info("started", extra={"event": "worker.started"})
            stop = asyncio.create_task(over.wait())
            # A loop ends by itself only with an error nobody expected.
            await asyncio.wait([stop, *tasks], return_when=asyncio.FIRST_COMPLETED)
            for task in (stop, *tasks):
                task.cancel()
            ended = await asyncio.gather(*tasks, return_exceptions=True)
        pulse.stop()
        for each_end in ended:
            if isinstance(each_end, Exception):
                raise each_end
        logger.info("stopped", extra={"event": "worker.stopped"})
    finally:
        await engine.dispose()
        await events.aclose()


def hide() -> None:
    """Out of sight of whatever runs beside. If it cannot be, nothing is measured
    (``_can_measure``), and the rest of the work is done."""
    with contextlib.suppress(cage.NotShutError):
        cage.hide()


def main() -> int:
    hide()  # before anything of a person's file is near
    logging.config.dictConfig(json.loads(LOGGING.read_text(encoding="utf-8")))
    try:
        asyncio.run(run(WorkerSettings()))
    except Exception:
        logger.exception("the worker ends", extra={"event": "worker.failed"})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
