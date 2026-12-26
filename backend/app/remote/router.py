"""The remote of a party: its owner leads the evening from a telephone.

A COMMAND says what it is about -- the number of the playing it leaves, the count of the
shuffles it saw, the number of the press -- so one that is said twice, late, or from two
tabs does one thing. Its answer has a word of what came of it (``Word``) and the remote
as it is after it: nothing needs to be asked again.

A party that is over takes no command: ``conflict``. The look and the light are asked
one by one, so a tab that is old does not bring back the other; so are the edge and the
pace of the fly.

The remote of the bot is to come (MX-16) and will call what is called here."""

import uuid
from datetime import timedelta
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import PartyRead, PartyWrite, Seen
from app.core.database import get_db_reader
from app.core.errors import AppError, ErrorClass, invalid_fields
from app.core.state import Core, get_core
from app.mc import lines
from app.mc.settings import MC
from app.parties.locks import Held
from app.parties.looks import LIGHTS, LOOKS
from app.parties.models import Party
from app.queue import store
from app.queue.order import Answer, Shuffle, Skip
from app.queue.store import Item, View
from app.remote.rehearsal import AFTER_S, LEAD_S, Stage
from app.remote.screen import Screen, screen_of
from app.screens.stream import midnight_of, moment_of

BEFORE = timedelta(minutes=5)
AFTER = timedelta(minutes=2)
"""So near the true midnight nothing is rehearsed."""

router = APIRouter(prefix="/api/v1/parties/{party_id}/remote", tags=["remote"])


class Word(StrEnum):
    """What came of a command."""

    DONE = Answer.DONE.value
    PASSED = Answer.PASSED.value
    """It is done already, or is of what is over."""
    NOTHING_NEXT = Answer.NOTHING_NEXT.value
    NOTHING_TO_MIX = Answer.NOTHING_TO_MIX.value
    NO_SCREEN = "no_screen"
    MIDNIGHT = "midnight"
    """The true one is near."""


class Turn(BaseModel):
    play: uuid.UUID
    track: uuid.UUID
    title: str
    artist: str


class Sounding(Turn):
    """``second`` -- how long it had sounded by the last word of the screen, ``ago``
    seconds ago; none -- it is not known when."""

    second: float
    ago: float | None


class Fly(BaseModel):
    """How the fly speaks. ``shown`` -- the lines a model wrote that were on the screen,
    of ``most`` there may be; ``model`` -- there is one: without it she has the ready
    phrases alone, and the edge and the pace are theirs."""

    edge: str
    pace: str
    model: bool
    shown: int
    most: int


class Remote(BaseModel):
    """``skipping`` -- the screen is asked to leave what sounds and has not yet.
    ``scene`` -- midnight is on it, the true one or a rehearsal, and what is asked waits
    for its end. ``mix`` -- what a shuffle must bring. ``rehearsal`` -- how the last
    press fares, if there was one; ``midnight`` -- the true one is near;
    ``midnight_on`` -- the switch of it, none when the hours have no midnight."""

    screen: Screen
    playing: Sounding | None
    skipping: bool
    scene: bool
    next: list[Turn]
    mix: int
    look: str
    light: str
    rehearsal: Stage | None
    midnight: bool
    mc: Fly
    midnight_on: bool | None


class Told(BaseModel):
    word: Word
    remote: Remote


class SkipForm(BaseModel):
    play: uuid.UUID


class ShuffleForm(BaseModel):
    mix: int = Field(ge=0, lt=2**31)


class LookForm(BaseModel):
    """One of the two, or both."""

    look: str | None = None
    light: str | None = None


class FlyForm(BaseModel):
    """One of the two, or both."""

    edge: str | None = None
    pace: str | None = None


class RehearseForm(BaseModel):
    id: uuid.UUID


Mine = Annotated[Held, Depends(PartyWrite())]
TheCore = Annotated[Core, Depends(get_core)]


def _is_near(
    seen: Seen | Held, before: timedelta = BEFORE, after: timedelta = AFTER
) -> bool:
    midnight = midnight_of(seen.party)
    if midnight is None:
        return False
    return midnight.at - before <= seen.now < midnight.at + after


def _in_scene(core: Core, seen: Seen | Held) -> bool:
    if screen_of(core, seen.party) is not Screen.ON:
        return False
    return core.rehearsals.stage(seen.party.id) is Stage.ON or _is_near(
        seen, timedelta(seconds=LEAD_S), timedelta(seconds=AFTER_S)
    )


def _turn(item: Item) -> dict[str, object]:
    return {
        "play": item.play,
        "track": item.track,
        "title": item.title,
        "artist": item.artist,
    }


async def _remote(core: Core, session: AsyncSession, seen: Seen | Held) -> Remote:
    party: Party = seen.party
    view: View | None = await store.look(session, party.id, owner_id=None)
    if view is None:
        raise RuntimeError("a party that is held is gone")
    playing = None
    if view.playing is not None:
        playing = Sounding.model_validate(
            _turn(view.playing)
            | {
                "second": max(0, view.second - view.playing.sound_from),
                "ago": core.crowd.silent_for(party.id),
            }
        )
    return Remote(
        screen=screen_of(core, party),
        playing=playing,
        skipping=view.skip,
        scene=_in_scene(core, seen),
        next=[Turn.model_validate(_turn(each)) for each in view.next],
        mix=view.mix,
        look=view.look,
        light=view.light,
        rehearsal=core.rehearsals.stage(party.id),
        midnight=_is_near(seen),
        mc=Fly(
            edge=party.edge,
            pace=party.pace,
            model=core.settings.llm_enabled,
            shown=await lines.shown_of(session, party.id),
            most=MC.shown_most,
        ),
        midnight_on=None if moment_of(party) is None else party.midnight,
    )


def _going(held: Held) -> None:
    if held.party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")


@router.get("")
async def look(
    seen: Annotated[Seen, Depends(PartyRead())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
    core: TheCore,
) -> Remote:
    return await _remote(core, session, seen)


@router.post("/skip")
async def skip(form: SkipForm, held: Mine, core: TheCore) -> Told:
    """Leave what sounds: that very playing, and no other."""
    _going(held)
    answer = await store.act(held, Skip(form.play))
    return Told(word=Word(answer), remote=await _remote(core, held.session, held))


@router.post("/shuffle")
async def shuffle(form: ShuffleForm, held: Mine, core: TheCore) -> Told:
    _going(held)
    answer = await store.act(held, Shuffle(form.mix))
    return Told(word=Word(answer), remote=await _remote(core, held.session, held))


@router.put("/look")
async def wear(form: LookForm, held: Mine, core: TheCore) -> Told:
    """A look, a light, or both."""
    _going(held)
    wrong = {}
    if form.look is not None and form.look not in LOOKS:
        wrong["look"] = "unknown"
    if form.light is not None and form.light not in LIGHTS:
        wrong["light"] = "unknown"
    if wrong:
        raise invalid_fields(wrong)
    changed = await store.wear(held, look=form.look, light=form.light)
    word = Word.DONE if changed else Word.PASSED
    return Told(word=word, remote=await _remote(core, held.session, held))


@router.put("/mc")
async def speak(form: FlyForm, held: Mine, core: TheCore) -> Told:
    """How far the jokes of the fly go, how often she speaks, or both."""
    _going(held)
    wrong = {}
    if form.edge is not None and form.edge not in MC.edges:
        wrong["edge"] = "unknown"
    if form.pace is not None and form.pace not in MC.paces:
        wrong["pace"] = "unknown"
    if wrong:
        raise invalid_fields(wrong)
    changed = lines.tune(held, edge=form.edge, pace=form.pace)
    word = Word.DONE if changed else Word.PASSED
    return Told(word=word, remote=await _remote(core, held.session, held))


@router.post("/rehearse")
async def rehearse(form: RehearseForm, held: Mine, core: TheCore) -> Told:
    """The scene of midnight, once, on the screen that plays: it stops the music."""
    _going(held)
    if screen_of(core, held.party) is not Screen.ON:
        word = Word.NO_SCREEN
    elif _is_near(held):
        word = Word.MIDNIGHT
    elif core.rehearsals.press(held.party.id, form.id):
        word = Word.DONE
    else:
        word = Word.PASSED
    return Told(word=word, remote=await _remote(core, held.session, held))
