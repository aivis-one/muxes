# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/login.py (its routes)
"""The sign-in through Telegram, and the sign-out.

The first two are the browser's own steps, not calls of the page: whatever comes
of them, the person ends on the page.

1. ``GET /auth/telegram/start`` -- comms begins an attempt. Its ``state`` goes to
   the browser's cookie, a mark of it (the hash) to Redis, both for ten minutes;
   the browser goes to Telegram.
2. ``GET /auth/telegram/return`` -- Telegram sent the browser back. The ``state``
   of the address must be the cookie's: the attempt is this browser's. Another one is
   refused and touches nothing: it is of an older tab, or somebody's link, and the
   attempt of the cookie is still to come back. The mark is
   taken, by one command: of two returns at once one has it. Only then comms is
   asked who came, and the person and the session are written in one transaction.
   No transaction is open while comms answers.
3. ``POST /auth/logout`` -- the session of the cookie is closed; again is well.

A refusal leads to the page with its word (``End``) in the fragment of the
address, which reaches no server and no log.

A person who pressed "Cancel" at Telegram comes back with the ``state`` and no
code -- by the standard; nobody has seen the live Telegram do it.
"""

import hashlib
import hmac
import logging
import re
import uuid
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from redis.exceptions import RedisError
from sqlalchemy import and_, exists, func, literal, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.access.comms import CommsError, Telegram
from app.access.models import User
from app.access.rules import Public, SessionHolder
from app.access.sessions import COOKIE, TERM, close_session, open_session
from app.core.ratelimit import over_limit
from app.core.state import Core, get_core
from app.guests.models import Guest
from app.guests.say import introduce_host

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth")

ATTEMPT_COOKIE = "__Host-muxes_attempt"
ATTEMPT_S = 600  # as long as comms keeps an attempt
STATE = re.compile(r"[A-Za-z0-9_-]{43}")
CODE_LONGEST = 2048

LIMIT, WINDOW_S = 20, 60  # of one address, each of the two steps by itself

Anybody = Annotated[None, Depends(Public())]
TheCore = Annotated[Core, Depends(get_core)]


class End(StrEnum):
    """Why a sign-in ended with none; the page has a sentence for each."""

    AGAIN = "again"
    CANCELLED = "cancelled"
    LATER = "later"
    BROKEN = "broken"


ENDS = {
    "login_expired": End.AGAIN,
    "login_replayed": End.AGAIN,
    "login_unknown": End.AGAIN,
    "provider_refused": End.AGAIN,
    "provider_unavailable": End.LATER,
    "silent": End.LATER,
    "unavailable": End.LATER,
    "id_token_invalid": End.BROKEN,
    "not_found": End.BROKEN,
    "off_form": End.BROKEN,
    "unauthorized": End.BROKEN,
    "validation": End.BROKEN,
}
"""Every word of ``CommsError`` and what the person is told."""


def _to(url: str) -> RedirectResponse:
    return RedirectResponse(url, 302, headers={"Cache-Control": "no-store"})


def _put(response: Response, name: str, value: str, seconds: int) -> None:
    """A cookie of this host alone; ``seconds`` 0 takes it away."""
    response.set_cookie(
        name, value, max_age=seconds, secure=True, httponly=True, samesite="lax"
    )


def _ended(
    core: Core, end: End, why: str, *, attempt_stays: bool = False
) -> RedirectResponse:
    """The page with the word of the refusal; ``why`` is for the log, a word too."""
    level = logging.ERROR if end is End.BROKEN else logging.WARNING
    ctx = {"end": end.value, "why": why}
    logger.log(level, "no sign-in", extra={"event": "login.refused", "ctx": ctx})
    response = _to(f"{core.settings.frontend_origin}/#login={end.value}")
    if not attempt_stays:
        _put(response, ATTEMPT_COOKIE, "", 0)
    return response


def _mark(state: str) -> str:
    return f"login:{hashlib.sha256(state.encode()).hexdigest()}"


async def _signed_in(core: Core, came: Telegram) -> str:
    """The token of a new session of the person who came, who is written by one
    statement: two first sign-ins at once make one row, the second waits."""
    # Who wrote to the bot as a guest has a chat with it.
    wrote = exists().where(Guest.telegram_id == came.id)
    name = (came.first_name or "").replace("\0", "").strip()  # Postgres has no NUL
    new = insert(User).values(
        id=uuid.uuid4(),
        telegram_id=came.id,
        first_name=name or None,
        bot_access=came.bot_access_granted or wrote,
    )
    given = {
        "first_name": new.excluded.first_name,
        "bot_access": or_(User.bot_access, new.excluded.bot_access),
        "bot_lost": and_(User.bot_lost, literal(not came.bot_access_granted)),
    }
    statement = new.on_conflict_do_update(
        index_elements=[User.telegram_id], set_=given
    ).returning(User.id, User.bot_access, func.now())
    async with core.sessions.begin() as session:
        user_id, may_write, now = (await session.execute(statement)).one()
        if may_write:
            introduce_host(session, user_id, came.id, now)
        return await open_session(session, user_id)


@router.get("/telegram/start")
async def start(request: Request, _: Anybody, core: TheCore) -> Response:
    try:
        if await over_limit(request, core.redis, "login-start", LIMIT, WINDOW_S):
            return _ended(core, End.LATER, "limit")
        started = await core.comms.start(
            f"{core.settings.api_origin}/auth/telegram/return"
        )
        await core.redis.set(_mark(started.state), "1", ex=ATTEMPT_S)
    except CommsError as error:
        return _ended(core, ENDS[error.said], error.said)
    except RedisError:
        return _ended(core, End.LATER, "redis")
    response = _to(started.authorize_url)
    _put(response, ATTEMPT_COOKIE, started.state, ATTEMPT_S)
    return response


@router.get("/telegram/return")
async def finish(request: Request, _: Anybody, core: TheCore) -> Response:
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    kept = request.cookies.get(ATTEMPT_COOKIE, "")
    try:
        if await over_limit(request, core.redis, "login-return", LIMIT, WINDOW_S):
            return _ended(core, End.LATER, "limit")
        if not STATE.fullmatch(state) or not hmac.compare_digest(
            state.encode(), kept.encode()
        ):
            return _ended(core, End.AGAIN, "foreign_state", attempt_stays=True)
        if await core.redis.getdel(_mark(state)) is None:
            return _ended(core, End.AGAIN, "taken_or_expired")
        if not code:
            return _ended(core, End.CANCELLED, "no_code")
        if len(code) > CODE_LONGEST:
            return _ended(core, End.AGAIN, "long_code")
        token = await _signed_in(core, await core.comms.complete(state, code))
    except CommsError as error:
        return _ended(core, ENDS[error.said], error.said)
    except RedisError:
        return _ended(core, End.LATER, "redis")
    except (SQLAlchemyError, OSError):  # OSError: no connection, or none in time
        logger.exception("the person is not written", extra={"event": "login.failed"})
        return _ended(core, End.LATER, "database")
    response = _to(f"{core.settings.frontend_origin}/")
    _put(response, ATTEMPT_COOKIE, "", 0)
    _put(response, COOKIE, token, int(TERM.total_seconds()))
    return response


@router.post("/logout", status_code=204)
async def logout(
    token: Annotated[str | None, Depends(SessionHolder())], core: TheCore
) -> Response:
    if token is not None:
        async with core.sessions.begin() as session:
            await close_session(session, token)
    response = Response(status_code=204)
    _put(response, COOKIE, "", 0)
    return response
