"""The guests as the owner has them on the page: another code, and what they offer.

ANOTHER CODE: what they offered stays, for it is the owner's to decide; whoever came by
the code before has no party until they come by the new one. The screen shows it by
itself (``app/screens/stream.py``).

THE OFFERS are those that wait and those on their way. The word of the owner is the same
as a press in the chat (``app/guests/offers.py``, ``decide``), and its answer has what
came of it and the offers as they are after it. The file is with Telegram until then:
there is nothing to listen to here."""

import uuid
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.access.rules import PartyRead, PartyWrite, Seen
from app.core.database import get_db_reader
from app.core.errors import PHRASE, AppError, ErrorClass
from app.core.state import Core, get_core
from app.guests import offers
from app.guests.models import UNDER_WAY, Guest, Offer, Status
from app.guests.offers import Word
from app.guests.say import HOST_CODE
from app.music.places import TRACKS_MOST
from app.parties.locks import Held
from app.parties.models import NEW_CODE

router = APIRouter(prefix="/api/v1", tags=["guests"])

Mine = Annotated[Held, Depends(PartyWrite())]
MineAndMyRoom = Annotated[Held, Depends(PartyWrite(owner_first=True))]
TheCore = Annotated[Core, Depends(get_core)]


class Bot(StrEnum):
    """May the bot write to the owner."""

    ON = "on"
    OFF = "off"
    LOST = "lost"
    """The last message did not come."""


class Offered(BaseModel):
    """``guest`` -- the name, ``""`` when it may not be shown. ``coming`` -- the owner
    took it, and it is on its way. ``why`` -- the last yes came to nothing."""

    id: uuid.UUID
    title: str
    artist: str
    seconds: int | None
    guest: str
    coming: bool
    why: str | None


class Offers(BaseModel):
    """``takes`` -- the owner wants the tracks of guests; ``link`` -- to the bot;
    ``most`` -- so many tracks a party may have."""

    takes: bool
    bot: Bot
    link: str
    most: int
    offers: list[Offered]


class Told(BaseModel):
    word: Word
    offers: Offers


class DecideForm(BaseModel):
    yes: bool


class TakesForm(BaseModel):
    takes: bool


async def _offers(core: Core, session: AsyncSession, seen: Seen | Held) -> Offers:
    party = seen.party
    host = (
        await session.execute(
            select(User.bot_access, User.bot_lost).where(User.id == party.owner_id)
        )
    ).one()
    bot = Bot.LOST if host.bot_lost else Bot.ON if host.bot_access else Bot.OFF
    found = await session.execute(
        select(Offer, Guest.name)
        .join(Guest, Guest.id == Offer.guest_id)
        .where(
            Offer.party_id == party.id,
            Offer.status.in_((Status.WAITING, *UNDER_WAY, Status.TAKEN)),
        )
        .order_by(Offer.created_at, Offer.id)
    )
    return Offers(
        takes=party.takes_offers,
        bot=bot,
        link=f"{core.settings.telegram_bot_url}?start={HOST_CODE}",
        most=TRACKS_MOST,
        offers=[
            Offered(
                id=offer.id,
                title=offer.title,
                artist=offer.artist,
                seconds=offer.seconds,
                guest=name,
                coming=offer.status != Status.WAITING,
                why=offer.why,
            )
            for offer, name in found
        ],
    )


def _going(held: Held) -> None:
    if held.party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")


@router.get("/parties/{party_id}/offers")
async def look(
    seen: Annotated[Seen, Depends(PartyRead())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
    core: TheCore,
) -> Offers:
    return await _offers(core, session, seen)


@router.put("/parties/{party_id}/offers")
async def take_or_not(form: TakesForm, held: Mine, core: TheCore) -> Offers:
    """Those that wait stay, and are decided as before."""
    _going(held)
    held.party.takes_offers = form.takes
    await held.session.flush()
    return await _offers(core, held.session, held)


@router.post("/parties/{party_id}/offers/{offer_id}")
async def decide(
    offer_id: uuid.UUID, form: DecideForm, held: MineAndMyRoom, core: TheCore
) -> Told:
    _going(held)
    low = core.arriving.disk_is_low()
    word = await offers.decide(held, offer_id, yes=form.yes, disk_is_low=low)
    if word is None:
        raise AppError(ErrorClass.NOT_FOUND, PHRASE[ErrorClass.NOT_FOUND])
    await held.session.flush()
    return Told(word=word, offers=await _offers(core, held.session, held))


@router.post("/parties/{party_id}/guests/code", status_code=204)
async def change_code(held: Mine) -> None:
    _going(held)
    held.party.guest_code = text(NEW_CODE)  # type: ignore[assignment]
    await held.session.flush()
