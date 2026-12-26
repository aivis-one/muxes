# From inzoddwetrust/primer-panel@a8e18fe: backend/app/main.py (the assembly)
"""The ASGI application: ``uvicorn --factory app.main:create_app``.

The factory builds the application's state -- settings, the database engine
and its sessions, the Redis client, the storage, comms (``app.core.state.Core``) --
puts it on the app, and returns the app inside the request-id middleware of
``primer_report`` (``PrimerReport.install``), not the ``FastAPI`` object.
The lifespan opens the clients of the storage and of comms and closes them at the
end, as it disposes of the engine and closes Redis. Neither is a check of
``/ready``: without the storage only what needs a track fails, without comms only
a new sign-in. It also ends the streams of the screens when the process is told to
stop, or uvicorn would wait for them (``app/screens/stream.py``).
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import ASGIApp

from app.access.comms import Comms
from app.access.login import router as login_router
from app.access.router import router as access_router
from app.config import Settings
from app.core import disk
from app.core.database import (
    at_head,
    make_engine,
    make_sessions,
    read_revision,
    script_head,
)
from app.core.errors import install_error_handlers
from app.core.origin import install_origin
from app.core.redis import REDIS, make_redis, ping
from app.core.state import Core, install
from app.core.storage import Storage
from app.editions import EDITIONS
from app.guests.router import router as guests_router
from app.mc import lines
from app.music.arriving import Arriving
from app.music.models import GridWords, Starter
from app.music.router import router as music_router
from app.parties.router import router as parties_router
from app.remote.midnight import router as midnight_router
from app.remote.rehearsal import Rehearsals
from app.remote.router import router as remote_router
from app.screens.crowd import Crowd
from app.screens.router import router as screens_router
from app.screens.stream import ended_by_sigterm
from primer_report import Limits, PrimerReport, Seams
from primer_report.health import WARNINGS_MOST

SERVICE = "muxes"

# The largest request body the backend accepts, reported in /health.limits
# for the machine to compare with routes.api.max_body of primer.yaml. The path of
# the uploads has a limit of its own there; the machine compares the route's alone.
MAX_UPLOAD_MB = 1

# What /health waits for the words of the two processes beside, of its two seconds.
SAID_S = 0.5

logger = logging.getLogger(__name__)


class Measured:
    """The revision of the database, for the check ``db``, and with it what ``worker``
    says of the starter set and ``grid`` of itself, and what became of the answers of
    the model: ``warnings`` and ``details`` are built from memory, after the checks. A
    failure to read the second is no failure of the database: the words stay as they
    were."""

    def __init__(self, core: Core) -> None:
        self._core = core
        self._said: list[str] = []
        self.lines: dict[str, int] = {}

    async def revision(self) -> str:
        found = await read_revision(self._core.engine)
        try:
            async with asyncio.timeout(SAID_S), self._core.sessions() as session:
                grid = await session.scalar(select(GridWords.said)) or []
                self._said = [
                    *grid,
                    *(await session.scalar(select(Starter.said)) or []),
                ]
                self.lines = await lines.outcomes(session)
        except (SQLAlchemyError, OSError, TimeoutError):
            logger.exception("what is said by the processes beside is not read")
        return found

    def said(self) -> list[str]:
        """The disk first. One line too many, and none is shown at all."""
        return [*disk.said(), *self._said][:WARNINGS_MOST]


def create_app(settings: Settings | None = None) -> ASGIApp:
    """Build the app; the settings default to the environment."""
    settings = settings or Settings()
    engine = make_engine(settings.database_url.get_secret_value())
    redis = make_redis(settings.redis_url.get_secret_value())
    storage = Storage(settings)
    comms = Comms(settings)
    core = Core(
        settings=settings,
        engine=engine,
        sessions=make_sessions(engine),
        redis=redis,
        storage=storage,
        comms=comms,
        rehearsals=Rehearsals(),
        crowd=Crowd(),
        arriving=Arriving(),
    )
    head = script_head()
    measured = Measured(core)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "edition %s, migrations head %s",
            settings.edition,
            head,
            extra={
                "event": "app.started",
                "ctx": {"edition": settings.edition, "script_head": head},
            },
        )
        try:
            async with storage.opened(), comms.opened():
                with ended_by_sigterm(core.crowd):
                    yield
        finally:
            await engine.dispose()
            await redis.aclose()

    # No /docs, /redoc or /openapi.json: the API's own description is not
    # served on the API's public domain.
    app = FastAPI(
        title=SERVICE,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install(app, core)
    install_error_handlers(app)
    install_origin(app, settings.frontend_origin)
    app.include_router(login_router)
    app.include_router(access_router)
    app.include_router(parties_router)
    app.include_router(music_router)
    app.include_router(guests_router)
    app.include_router(remote_router)
    app.include_router(midnight_router)
    app.include_router(screens_router)
    report = PrimerReport(
        service=SERVICE,
        release=settings.release,
        commit=settings.commit,
        edition=settings.edition,
        modules=list(EDITIONS[settings.edition]),
        limits=Limits(max_upload_mb=MAX_UPLOAD_MB),
        # comms puts the tracks of guests into the storage. The product does not start
        # without what it takes of comms.
        seams=Seams(
            provides=["INBOUND_STORAGE_ADDRESS", "PRODUCT_STORAGE_ADDRESS"],
            requires_satisfied=True,
        ),
        db=measured.revision,
        head_checks={"schema": at_head(head)},
        checks={REDIS: partial(ping, redis)},
        details=lambda: {"script_head": head, "lines": dict(measured.lines)},
        warnings=measured.said,
    )
    return report.install(app)
