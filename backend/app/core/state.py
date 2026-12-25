# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/state.py
"""The state of one application, built by ``create_app``, read by requests.

Nothing of it lives at module level. The factory builds one ``Core`` and puts
it on ``app.state``; a dependency reads it back from the request, typed:
``app.state`` is untyped, so ``get_core`` checks what it finds and refuses
anything that is not a ``Core``.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from fastapi import FastAPI, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.access.comms import Comms
from app.config import Settings
from app.core.storage import Storage
from app.remote.rehearsal import Rehearsals
from app.screens.crowd import Crowd

if TYPE_CHECKING:  # it is of the music, and the music needs this module
    from app.music.arriving import Arriving


class Stores(Protocol):
    """Where the music is, both places of it: what of a ``Core`` a process with no
    requests has too (``app/worker``)."""

    @property
    def sessions(self) -> async_sessionmaker[AsyncSession]: ...

    @property
    def storage(self) -> Storage: ...


@dataclass(frozen=True)
class Core:
    """Everything an application holds for its requests."""

    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    storage: Storage
    comms: Comms
    rehearsals: Rehearsals
    crowd: Crowd
    arriving: "Arriving"


def install(app: FastAPI, core: Core) -> None:
    """Give ``app`` its state."""
    app.state.core = core


def get_core(request: Request) -> Core:
    """The state of the application serving ``request``."""
    core = getattr(request.app.state, "core", None)
    if not isinstance(core, Core):
        raise RuntimeError(
            "the application has no Core: it was not built by create_app"
        )
    return core
