"""The process beside ``worker``: ``python -m app.grid``, an image of its own with the
model in it.

It measures the beat grids and puts exact files in the place of others (``work.py``). It
has the database and the storage and nothing else, and one loop, which works on one
track: the sound is decoded in the cage of ``ffmpeg``, and the model runs in a process
of its own (``child.py``).

WHERE IT CANNOT MEASURE -- the model is not there or is another, it does not work, or
``ffmpeg`` cannot be shut in -- it measures nothing, says why in the log and, by the
database, in ``/health`` of ``app``, and stays up: every track plays without it."""

import asyncio
import contextlib
import json
import logging
import logging.config
import signal
from collections.abc import Awaitable, Callable
from pathlib import Path

from sqlalchemy import update

from app.config import Common
from app.core.database import make_engine, make_sessions, read_revision, script_head
from app.core.state import Stores
from app.core.storage import Storage
from app.grid.beats import NoModelError
from app.grid.listen import try_out
from app.grid.model import MODEL, MODEL_SHA256, check
from app.grid.work import BOUND_S, measuring
from app.music.measure import NoCageError, check_cage
from app.music.models import GridWords
from app.worker.__main__ import LOGGING, Own, hide
from app.worker.pulse import Loop, Pulse
from app.worker.work import turn

logger = logging.getLogger("app.grid")

TRY_OUT_S = 120.0
WORDS = "No tempo of the music is measured, and every track plays with the plain fade: "


async def why_not(model: Path, sha256: str) -> str | None:
    """Why nothing can be measured here."""
    try:
        await asyncio.to_thread(check, model, sha256)
        await try_out(model, TRY_OUT_S)
        await check_cage()
    except (NoModelError, NoCageError) as error:
        logger.exception(
            "no grid is measured: %s",
            error,
            extra={"event": "grid.off", "ctx": {"why": str(error)}},
        )
        return str(error)
    return None


async def say(stores: Stores, why: str | None) -> None:
    lines = [] if why is None else [WORDS + why]
    async with stores.sessions.begin() as session:
        await session.execute(update(GridWords).values(said=lines))


async def _nothing() -> float:
    return 60.0


async def run(settings: Common, model: Path, sha256: str) -> None:
    """Until SIGTERM."""
    engine = make_engine(settings.database_url.get_secret_value())
    storage = Storage(settings)
    own = Own(sessions=make_sessions(engine), storage=storage)
    over = asyncio.Event()
    running = asyncio.get_running_loop()
    for each in (signal.SIGTERM, signal.SIGINT):
        running.add_signal_handler(each, over.set)
    loop = Loop("grid", max(BOUND_S, TRY_OUT_S))
    pulse = Pulse([loop])
    try:
        head = script_head()
        if (revision := await read_revision(engine)) != head:
            raise RuntimeError(f"the schema is {revision}, this code is of {head}")
        pulse.start()
        why = await why_not(model, sha256)
        await say(own, why)
        act: Callable[[], Awaitable[float]] = _nothing
        if why is None:
            act = measuring(own, model)
        async with storage.opened():
            work = asyncio.create_task(turn(loop, act))
            stop = asyncio.create_task(over.wait())
            logger.info("started", extra={"event": "grid.started"})
            await asyncio.wait([stop, work], return_when=asyncio.FIRST_COMPLETED)
            stop.cancel()
            work.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await work  # it ends by itself only with an error nobody expected
        pulse.stop()
        logger.info("stopped", extra={"event": "grid.stopped"})
    finally:
        await engine.dispose()


def main(model: Path = MODEL, sha256: str = MODEL_SHA256) -> int:
    hide()  # before anything of a person's file is near
    logging.config.dictConfig(json.loads(LOGGING.read_text(encoding="utf-8")))
    try:
        asyncio.run(run(Common(), model, sha256))
    except Exception:
        logger.exception("grid ends", extra={"event": "grid.failed"})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
