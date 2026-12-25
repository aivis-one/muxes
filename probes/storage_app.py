"""The product's application with routes over its storage, for the probe.

``uvicorn --factory probes.storage_app:create`` inside the runtime image, this
directory mounted beside it: the product has no route that gives a link to a track
yet, and the storage must be used by the served application, whose log the probe
reads.
"""

import io
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI
from starlette.types import ASGIApp

from app.core.errors import AppError, ErrorClass
from app.core.state import Core, get_core
from app.core.storage import StorageError
from app.main import create_app
from primer_report import RequestIdMiddleware
from probes.track import content

PATH = "/probe/{party}/{track}"
TheCore = Annotated[Core, Depends(get_core)]


def create() -> ASGIApp:
    served = create_app()
    if not isinstance(served, RequestIdMiddleware):
        raise TypeError("create_app gave no app inside the request-id middleware")
    app = served.app
    if not isinstance(app, FastAPI):
        raise TypeError("create_app gave no FastAPI app")

    @app.put(PATH)
    async def put(core: TheCore, party: UUID, track: UUID, size: int) -> None:
        file = io.BytesIO(content(track, size))
        await core.storage.put(party, track, file, "audio/mpeg")

    @app.get(PATH)
    async def exists(core: TheCore, party: UUID, track: UUID) -> bool:
        try:
            return await core.storage.exists(party, track)
        except StorageError as error:
            raise AppError(ErrorClass.UNAVAILABLE, type(error).__name__) from None

    @app.delete(PATH)
    async def delete(core: TheCore, party: UUID, track: UUID) -> None:
        await core.storage.delete(party, track)

    @app.post(PATH)
    async def link(core: TheCore, party: UUID, track: UUID, seconds: int) -> str:
        return await core.storage.link(party, track, seconds)

    return served
