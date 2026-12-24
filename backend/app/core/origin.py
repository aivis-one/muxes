# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/origin.py
"""Requests of another site: refused when they change something, and unread.

The page and the API are two origins of one site: the session's cookie goes with
the page's requests, and with those of any page under the same bought domain.

- ``OriginGuard`` refuses every request that is no reading -- whatever its path --
  whose ``Origin`` is not exactly the page's, one with none included:
  ``forbidden``, before any route. A browser puts ``Origin`` into each such
  request, and no page can forge it. A caller that is no browser (none today) will
  come by a path the guard is told to pass, with a proof of its own.
- CORS lets the page, and no other origin, read the answers.
"""

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import PHRASE, ErrorClass, error_response

READING = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginGuard:
    """Refuse a request that may change something and is not the page's."""

    def __init__(self, app: ASGIApp, origin: str) -> None:
        self._app = app
        self._origin = origin.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in READING:
            given = [value for name, value in scope["headers"] if name == b"origin"]
            if given != [self._origin]:
                refusal = error_response(
                    ErrorClass.FORBIDDEN, PHRASE[ErrorClass.FORBIDDEN]
                )
                await refusal(scope, receive, send)
                return
        await self._app(scope, receive, send)


def install_origin(app: FastAPI, origin: str) -> None:
    """Both, outside every route."""
    app.add_middleware(OriginGuard, origin=origin)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
    )
