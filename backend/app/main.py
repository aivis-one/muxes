# From inzoddwetrust/primer-panel@a8e18fe: backend/app/main.py (the assembly)
"""The ASGI application: ``uvicorn --factory app.main:create_app``.

The factory builds the application's state -- settings, the database engine
and its sessions, the Redis client, the storage (``app.core.state.Core``) --
puts it on the app, and returns the app inside the request-id middleware of
``primer_report`` (``PrimerReport.install``), not the ``FastAPI`` object.
The lifespan opens the clients of the storage and closes them at the end, as it
disposes of the engine and closes Redis. The storage is no check of ``/ready``:
without it the application answers, and only what needs a track fails.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from starlette.types import ASGIApp

from app.config import Settings
from app.core.database import (
    at_head,
    make_engine,
    make_sessions,
    read_revision,
    script_head,
)
from app.core.errors import install_error_handlers
from app.core.redis import REDIS, make_redis, ping
from app.core.state import Core, install
from app.core.storage import Storage
from app.editions import EDITIONS
from primer_report import Limits, PrimerReport, Seams

SERVICE = "muxes"

# The largest request body the backend accepts, reported in /health.limits
# for the machine to compare with routes.api.max_body of primer.yaml.
MAX_UPLOAD_MB = 1

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> ASGIApp:
    """Build the app; the settings default to the environment."""
    settings = settings or Settings()
    engine = make_engine(settings.database_url.get_secret_value())
    redis = make_redis(settings.redis_url.get_secret_value())
    storage = Storage(settings)
    core = Core(
        settings=settings,
        engine=engine,
        sessions=make_sessions(engine),
        redis=redis,
        storage=storage,
    )
    head = script_head()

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
            async with storage.opened():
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
    report = PrimerReport(
        service=SERVICE,
        release=settings.release,
        commit=settings.commit,
        edition=settings.edition,
        modules=list(EDITIONS[settings.edition]),
        limits=Limits(max_upload_mb=MAX_UPLOAD_MB),
        # The product takes no service and gives none anything.
        seams=Seams(provides=[], requires_satisfied=True),
        db=partial(read_revision, engine),
        head_checks={"schema": at_head(head)},
        checks={REDIS: partial(ping, redis)},
        details=lambda: {"script_head": head},
    )
    return report.install(app)
