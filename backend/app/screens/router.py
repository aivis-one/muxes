"""The screen of a party: the owner's two buttons, and what the screen itself asks.

THE STAGE. Many pages may show the screen of a party, one plays: the one that has the
stage. The stage has a number, which grows with each who takes it. A page takes it
naming the number it saw, by an ``attempt`` of its own: the same attempt again is the
same stage, its answer lost; a number that is not the last is refused -- somebody was
quicker, and a request that was long on its way takes the stage from nobody.

A WORD of the screen names the stage of its page: of a page that has lost it
``conflict``, and nothing is changed -- whatever the page has played since, alone and
without a network. A word said again, or late, changes nothing by itself: it names a
playing (``app/queue/order.py``). The page says the next one after the answer to the
last, so they come in order. Two words are of no playing but of a line a model has
written: that the screen has shown it, or will not (``app/mc/lines.py``).

``not_found`` is all that is told of a pass that opens nothing: a wrong one, one taken
back, one of a party that is another, deleted or closed. An open stream says which
(``app/screens/stream.py``).
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.access.rules import (
    PartyWrite,
    Public,
    ScreenHeld,
    ScreenLook,
    ScreenSeen,
    ScreenWrite,
)
from app.core.errors import PHRASE, AppError, ErrorClass
from app.core.state import Core, get_core
from app.mc import lines
from app.parties.locks import Held
from app.parties.models import Party
from app.parties.term import is_closed
from app.queue import store
from app.queue.order import Command, Failed, Finished, Started, Why
from app.screens import passes
from app.screens.stream import Stream

router = APIRouter(prefix="/api/v1", tags=["screens"])

Came = Annotated[ScreenHeld, Depends(ScreenWrite())]
TheCore = Annotated[Core, Depends(get_core)]
BUSY_S = 30


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewPass(BaseModel):
    """The one time a pass is shown."""

    token: str


@router.post("/parties/{party_id}/screens", status_code=201)
async def issue(
    held: Annotated[Held, Depends(PartyWrite())], response: Response
) -> NewPass:
    if is_closed(held.party, held.now):
        raise AppError(ErrorClass.CONFLICT, "The music of the party is gone")
    response.headers["Cache-Control"] = "no-store"
    return NewPass(token=await passes.issue(held))


@router.delete("/parties/{party_id}/screens", status_code=204)
async def revoke(held: Annotated[Held, Depends(PartyWrite())]) -> None:
    await passes.revoke(held)


class Given(Form):
    token: str = Field(max_length=100)


class Opened(BaseModel):
    party: uuid.UUID


@router.post("/screens/enter")
async def enter(
    given: Given,
    _: Annotated[None, Depends(Public())],
    core: TheCore,
    response: Response,
) -> Opened:
    """A pass for the cookie of its party's screen. The address goes on after
    ``screens/``: the machine's nginx redirects one that is the path of ``primer.yaml``
    without its last sign, and a browser follows no redirect of a preflight."""
    async with core.sessions() as session:
        party_id = await passes.party_of(session, given.token)
        row = (
            await session.execute(select(Party, func.now()).where(Party.id == party_id))
        ).one_or_none()
    if row is None or is_closed(*row):
        raise AppError(ErrorClass.NOT_FOUND, PHRASE[ErrorClass.NOT_FOUND])
    party, _now = row
    response.set_cookie(
        passes.COOKIE,
        given.token,
        max_age=passes.KEPT_S,
        path=f"/api/v1/screens/{party.id}",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return Opened(party=party.id)


@router.get("/screens/{party_id}/stream")
async def stream(
    seen: Annotated[ScreenSeen, Depends(ScreenLook())],
    core: TheCore,
    page: uuid.UUID,
    stage: int | None = None,
) -> Stream:
    """``page`` -- a name the page gives itself; its new stream ends its old one."""
    listener = core.crowd.come(seen.party_id, page, stage)
    if listener is None:
        raise AppError(
            ErrorClass.TOO_MANY_REQUESTS,
            "Too many screens of the party",
            retry_after_s=BUSY_S,
        )
    return Stream(core, listener, seen.token_hash, stage)


class Take(Form):
    seen: int
    attempt: uuid.UUID


class Stage(BaseModel):
    stage: int


def _elsewhere() -> AppError:
    return AppError(ErrorClass.CONFLICT, "The show goes on at another screen")


@router.post("/screens/{party_id}/stage")
async def take(form: Take, came: Came) -> Stage:
    party = came.held.party
    if party.stage_attempt != form.attempt:
        if party.stage != form.seen:
            raise _elsewhere()
        party.stage += 1
        party.stage_attempt = form.attempt
        await came.held.session.flush()
    await passes.on_stage(came.held, came.token_hash)
    return Stage(stage=party.stage)


class OfPlay(Form):
    stage: int
    play: uuid.UUID


class StartedWord(OfPlay):
    type: Literal["started"]


class PositionWord(OfPlay):
    type: Literal["position"]
    second: float = Field(ge=0, allow_inf_nan=False)


class FinishedWord(OfPlay):
    type: Literal["finished"]


class FailedWord(OfPlay):
    type: Literal["failed"]
    why: Why


class LineWord(Form):
    stage: int
    type: Literal["shown", "unshown"]
    line: uuid.UUID


Word = Annotated[
    StartedWord | PositionWord | FinishedWord | FailedWord | LineWord,
    Field(discriminator="type"),
]


def _command(word: StartedWord | FinishedWord | FailedWord) -> Command:
    match word:
        case StartedWord():
            return Started(word.play)
        case FinishedWord():
            return Finished(word.play)
        case FailedWord():
            return Failed(word.play, word.why)


@router.post("/screens/{party_id}/events", status_code=204)
async def hear(word: Word, came: Came, core: TheCore) -> None:
    held = came.held
    if held.party.stage != word.stage:
        raise _elsewhere()
    await passes.on_stage(held, came.token_hash)
    if isinstance(word, PositionWord | StartedWord):
        core.crowd.spoke(held.party.id)
    if isinstance(word, LineWord):
        act = lines.shown if word.type == "shown" else lines.unshown
        await act(held, word.line)
    elif isinstance(word, PositionWord):
        await store.reach(held, word.play, word.second)
    else:
        await store.act(held, _command(word))
