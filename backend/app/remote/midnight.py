"""The switch of midnight: the owner may have a party with no scene of the New Year.

It is changed at any moment but in the scene itself: that is played out. The scene goes
by the time alone, and the screen begins it by itself, so what is said in its last
seconds before would come too late, or would cut it for a page that is loaded again:
``SAFE`` is for the way to the screen. Nobody asks whether a screen is there: ninety
seconds of a year are no loss to one who has none.

The switch is written here and read by ``midnight_of`` (``app/screens/stream.py``)."""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.access.rules import PartyWrite
from app.core.errors import AppError, ErrorClass
from app.parties.locks import Held
from app.parties.models import Party
from app.remote.rehearsal import AFTER_S, LEAD_S
from app.screens.stream import moment_of

SAFE = timedelta(seconds=3)

router = APIRouter(prefix="/api/v1/parties/{party_id}/midnight", tags=["remote"])


class Came(StrEnum):
    """What came of it."""

    DONE = "done"
    SCENE = "scene"
    """The scene is on, or as good as on: it is played out."""


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


class Switched(BaseModel):
    """``on`` -- as it is now."""

    came: Came
    on: bool


def _in_scene(party: Party, now: datetime) -> bool:
    moment = moment_of(party)
    if moment is None:
        return False
    begins = moment.at - timedelta(seconds=LEAD_S) - SAFE
    return begins <= now < moment.at + timedelta(seconds=AFTER_S)


@router.put("")
async def switch(
    form: Switch, held: Annotated[Held, Depends(PartyWrite())]
) -> Switched:
    party = held.party
    if party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")
    if party.midnight != form.on and _in_scene(party, held.now):
        return Switched(came=Came.SCENE, on=party.midnight)
    party.midnight = form.on
    return Switched(came=Came.DONE, on=party.midnight)
