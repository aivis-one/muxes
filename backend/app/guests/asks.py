"""The message to the host about an offer: the track itself, to listen to, with two
buttons; and what it turns into when something is decided.

WHAT IT IS TO SAY is written with the offer, in one transaction (``want``), and nothing
is sent there. ``worker`` compares it with what the message says and brings the one to
the other, a step at a time (``go_on``):

- an offer that waits, and has no message: one is made, once the bot may write to the
  host. So it is for a host who starts the bot when tracks wait already;
- a message that says another thing than it is to: a request to comms, by a new key. A
  new one, or an edit of the one in the chat, with its own buttons or none;
- a request that has no end yet: comms is asked, more and more seldom.

Of two edits of a message the later one wins, so a new word waits for no edit before it:
comms may try one that Telegram did not answer for minutes. A new message is waited for:
there is nothing to edit until it is there. Whatever fails, and wherever ``worker``
dies, the next step begins from what is written, so the last word comes in the end,
however many there were on the way.

A MESSAGE THAT DOES NOT COME. comms does not say why Telegram refused: the person may
have blocked the bot, or it is the file, or the words. So the same goes once more
without the file; only when that is refused too the host is ``bot_lost``, and nothing is
sent to them until they start the bot again. A message the host deleted is sent anew if
there is something to decide yet; if not, nobody needs it. So is one whose edit came to
nothing (no tries left, or no time) while there is something to decide: its buttons may
be gone from the chat.

A PRESS takes the buttons away in Telegram by itself (``one_shot``), whoever pressed and
whatever comes of it: so after each the message is said again (``pressed``).

KNOWN CEILING: the buttons of a message that is no more followed.
1. Mechanics: a host who blocked the bot and started it again gets the tracks that wait
   anew, and the old messages stay in the chat as they were. So does one that comms does
   not remember any more, 90 days after it was sent.
2. Status: acknowledged by design.
3. Card: none -- a press there decides as any other, or changes nothing, and its buttons
   go.
4. Trigger: a host who takes an old message for a new track.
5. Fix: the row is kept when the host is lost, and its message is edited first of all
   when they come back.
6. Rejected: the same, now -- an edit that Telegram refuses for each track of an
   evening, and the new messages wait behind them.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.core.state import Stores
from app.guests.comms import End, Inbound
from app.guests.models import UNDER_WAY, Ask, Guest, Letter, Offer, Status
from app.guests.say import ABOUT, DECIDES, NO, YES, Say, letter_to, track_of
from app.music.places import TRACKS_MOST
from app.parties.locks import Held, hold_ask, hold_party
from app.parties.models import Party
from app.parties.term import GUESTS_KEPT

LEASE = timedelta(minutes=1)
"""Longer than a question to comms may take."""
LOOK = timedelta(seconds=1)
LOOK_LONGEST = timedelta(seconds=15)
LOOKS_MOST = 240
"""So many questions in an hour, and the request is taken for lost."""
REST = timedelta(minutes=1)
LAST = timedelta(days=1)
"""So long the last word on a deleted party is tried."""


# -- what it is to say -----------------------------------------------------------------


async def want(held: Held, offer_id: uuid.UUID, what: Say) -> None:
    """The message about the offer is to say this now, if there is one."""
    ask = await hold_ask(held.session, offer_id)
    if ask is not None:
        _want(ask, what, held.now)


def _want(ask: Ask, what: Say, now: datetime) -> None:
    ask.what, ask.again_at = what, now
    ask.wanted += 1
    if ask.message is not None:
        ask.key = None  # the edit on its way is not waited for


async def pressed(held: Held, offer_id: uuid.UUID, message: str) -> None:
    """A button of ``message`` was pressed, so it is in the chat, and has none now."""
    ask = await hold_ask(held.session, offer_id)
    if ask is None:
        return
    if ask.message is None:
        ask.message = message
    _want(ask, Say(ask.what), held.now)


async def restored(session: AsyncSession, message: str) -> None:
    """Somebody pressed there who may not decide: the buttons come back."""
    offer_id = await session.scalar(
        select(Ask.offer_id).where(Ask.message == message).limit(1)
    )
    ask = None if offer_id is None else await hold_ask(session, offer_id)
    if ask is not None:
        _want(ask, Say(ask.what), await _clock(session))


async def deleted(held: Held) -> None:
    """The party goes, and its offers. The message of one that was decided is let be; it
    comes to its last word."""
    session, party = held.session, held.party
    open_ones = select(Offer.id).where(
        Offer.party_id == party.id,
        Offer.status.in_((Status.WAITING, *UNDER_WAY, Status.TAKEN)),
    )
    for offer_id in list(await session.scalars(open_ones)):
        await want(held, offer_id, Say.ASK_DELETED)
    await session.execute(
        update(Ask).where(Ask.party_id == party.id).values(until=held.now + LAST)
    )


async def tidy(session: AsyncSession) -> None:
    """Those of parties long over, and what could not be said of the deleted ones."""
    closed = exists().where(
        Party.id == Ask.party_id, Party.ends_at <= func.now() - GUESTS_KEPT
    )
    await session.execute(delete(Ask).where(or_(Ask.until <= func.now(), closed)))


# -- bringing the one to the other -----------------------------------------------------


def length_of(seconds: int | None) -> str:
    return "" if not seconds else f"{seconds // 60}:{seconds % 60:02}"


async def _begin(stores: Stores) -> bool:
    """A message about an offer that has none. ``False`` -- there is no such offer."""
    waits = (
        Offer.status == Status.WAITING,
        Party.ends_at > func.now(),
        User.bot_access,
        ~User.bot_lost,
        ~exists().where(Ask.offer_id == Offer.id),
    )
    query = (
        select(Offer, Guest.name)
        .join(Party, Party.id == Offer.party_id)
        .join(User, User.id == Party.owner_id)
        .join(Guest, Guest.id == Offer.guest_id)
        .where(*waits)
        .order_by(Offer.created_at, Offer.id)
        .limit(1)
    )
    async with stores.sessions() as session:
        found = (await session.execute(query)).first()
    if found is None:
        return False
    async with stores.sessions.begin() as session:
        held = await hold_party(session, found.Offer.party_id, owner_id=None)
        again = await session.execute(query.where(Offer.id == found.Offer.id))
        row = again.first()
        if held is None or row is None:
            return True  # decided meanwhile
        offer, guest = row
        session.add(
            Ask(
                offer_id=offer.id,
                party_id=held.party.id,
                host_id=held.party.owner_id,
                what=Say.ASK_NEW if guest else Say.ASK_NAMELESS,
                about={
                    "track": track_of(offer.title, offer.artist),
                    "length": length_of(offer.seconds),
                    "guest": guest,
                    "party": held.party.name,
                    "most": str(TRACKS_MOST),
                },
                file=offer.file,
                wanted=1,
                sent=0,
                looks=0,
                again_at=held.now,
            )
        )
    return True


def _request(ask: Ask) -> Letter:
    """What the message is to say, to comms by a new key."""
    what = Say(ask.what)
    telegram: dict[str, object] = {}
    if what in DECIDES:
        row = [{"name": each, "data": f"{each}:{ask.offer_id}"} for each in (YES, NO)]
        telegram = {"buttons": [row], "one_shot": True}
    else:
        telegram = {"buttons": []}
    if ask.message is not None:
        telegram["edit_of"] = ask.message
    elif ask.file is not None:
        telegram["file"] = ask.file
    ask.key, ask.sent, ask.looks = f"{ask.offer_id}:{uuid.uuid4()}", ask.wanted, 0
    about = {name: ask.about[name] for name in ABOUT[what]}
    return letter_to(ask.host_id, what, ask.key, about, telegram=telegram)


async def _step(session: AsyncSession, ask: Ask, now: datetime) -> str | None:
    """What can be done with nobody asked; the key to ask comms by, if there is one."""
    if ask.key is not None:
        ask.again_at = now + LEASE
        return ask.key
    if ask.message is None and ask.what not in DECIDES:
        await session.delete(ask)  # nothing is in the chat to be changed
    elif ask.message is not None and ask.sent == ask.wanted:
        await _rest(session, ask)
    else:
        session.add(_request(ask))
        ask.again_at = now + LOOK
    return None


async def _rest(session: AsyncSession, ask: Ask) -> None:
    """It says what it is to; and there is more to come, or not."""
    if ask.what in DECIDES or ask.what == Say.ASK_LOADING:
        ask.again_at = None
    else:
        await session.delete(ask)


async def _ended(
    session: AsyncSession, ask: Ask, end: End, ref: str | None, now: datetime
) -> bool:
    """The request has its end. ``False`` -- the host is lost."""
    ask.key, ask.again_at = None, now
    if end is End.HERE:
        ask.message = ref or ask.message
        if ask.sent == ask.wanted:
            await _rest(session, ask)
        return True
    ask.sent = 0
    if end is End.FAILED and (ask.message is None or ask.what not in DECIDES):
        ask.again_at = now + REST
    elif ask.message is not None:
        ask.message = None  # that one cannot be changed any more
    elif ask.file is not None:
        ask.file = None
    else:
        await session.delete(ask)
        return False
    return True


async def _clock(session: AsyncSession) -> datetime:
    found: datetime = (
        await session.execute(select(func.clock_timestamp()))
    ).scalar_one()
    return found


async def _due(stores: Stores) -> tuple[uuid.UUID, uuid.UUID, str] | bool:
    """The next message: what comms is to be asked of it, or ``True`` when its step is
    done; ``False`` -- there is none."""
    due = (Ask.again_at <= func.now(),)
    query = select(Ask.offer_id).where(*due).order_by(Ask.again_at).limit(1)
    async with stores.sessions.begin() as session:
        offer_id = await session.scalar(query)
        if offer_id is None:
            return False
        ask = await hold_ask(session, offer_id)
        now = await _clock(session)
        if ask is None or ask.again_at is None or ask.again_at > now:
            return True
        key = await _step(session, ask, now)
        return True if key is None else (ask.offer_id, ask.host_id, key)


async def go_on(stores: Stores, comms: Inbound) -> bool:
    """One step of one message. ``False`` -- there is nothing to do now."""
    due = await _due(stores)
    if due is False:
        return await _begin(stores)
    if due is True:
        return True
    offer_id, host_id, key = due
    found = await comms.message(key)
    async with stores.sessions.begin() as session:
        ask = await hold_ask(session, offer_id)
        if ask is None or ask.key != key:
            return True  # a press told of it before
        now = await _clock(session)
        if found.end is End.COMING and ask.looks < LOOKS_MOST:
            pause = min(LOOK * 2 ** min(ask.looks, 9), LOOK_LONGEST)
            ask.looks, ask.again_at = ask.looks + 1, now + pause
            return True
        end = End.FAILED if found.end is End.COMING else found.end
        there = await _ended(session, ask, end, found.ref, now)
    if not there:
        async with stores.sessions.begin() as session:
            lost = update(User).where(User.id == host_id).values(bot_lost=True)
            await session.execute(lost)
    return True
