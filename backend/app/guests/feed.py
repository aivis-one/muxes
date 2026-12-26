"""What people send the bot, read by ``worker`` from the feed of comms, one by one.

ONE EVENT, ONE TRANSACTION: what it does, its number in ``events_seen`` and the answer
to the guest are written together or not at all. The cursor goes on after the page. So a
page that is read again, after a failure or because comms gave it twice, changes
nothing: its events are seen. A page in one transaction would hold the locks of many
parties at once, and one bad event in it would undo the others.

The numbers are forgotten in ``SEEN``: comms keeps an event for seven days, and an older
one cannot come again.

A CURSOR COMMS DOES NOT KEEP any more (the product was down for a week) is thrown away,
and the feed is read from its beginning: what of it was seen is passed by.

A FAILURE of comms or of the database stops the reading where it is, and it is tried
again. Any other is of the event itself: after ``TRIES`` it is told in the log, by its
number and the class of the failure, and passed by, for those behind it wait.

WHERE A GUEST IS. The last code wins, by the time of Telegram, which is whole seconds:
of two in one second it is the later in the feed. A start that is older than the last
one is not answered. A good code of a party that is over does not take the guest from
where they are, and neither does a bad one.

A HOST is found by the number of Telegram too, whether comms knows one person of it or
two. Who starts the bot with no code and is a host is answered as a host. A button is
the host's alone, of a party of their own: whoever else presses it, or with what else,
changes nothing.

Nothing of what a person wrote is kept, and nothing of it is in the log.
"""

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.core import disk
from app.core.state import Stores
from app.guests import asks, offers
from app.guests.comms import (
    Came,
    Copy,
    Event,
    File,
    FileResult,
    Inbound,
    InboundError,
    OfPerson,
    Press,
    Start,
    Words,
)
from app.guests.models import EventSeen, Feed, Guest, Offer, Status
from app.guests.say import (
    HOST_CODE,
    NO,
    YES,
    Say,
    forget,
    introduce,
    introduce_host,
    ready,
    say,
    track_of,
)
from app.mc.titles import first_name
from app.music.about import by_words
from app.music.places import RESERVED
from app.parties.locks import (
    Held,
    hold_feed,
    hold_guest,
    hold_party,
    hold_person,
)
from app.parties.models import Party
from app.parties.term import GUESTS_KEPT

logger = logging.getLogger(__name__)

SEEN = timedelta(days=8)
IDLE = timedelta(days=1)
"""A guest of no party who is silent for so long is forgotten."""
TRIES = 3
WAITING_MOST = 3
"""Tracks of one guest that wait for the host of one party."""

MOST_MB = str(RESERVED // 2**20)

KINDS = frozenset(
    {
        "audio/aac",
        "audio/flac",
        "audio/m4a",
        "audio/mp3",
        "audio/mp4",
        "audio/mpeg",
        "audio/ogg",
        "audio/opus",
        "audio/vnd.wave",
        "audio/wav",
        "audio/wave",
        "audio/x-aac",
        "audio/x-flac",
        "audio/x-m4a",
        "audio/x-wav",
    }
)
ENDINGS = (".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".oga", ".opus")


def looks_like_music(file: File) -> bool:
    """By what is said of it. What it is, is seen when the host takes it."""
    if file.as_ == "audio" or (file.mime_type or "").lower() in KINDS:
        return True
    return (file.file_name or "").strip().lower().endswith(ENDINGS)


# -- one event -------------------------------------------------------------------------


class Answering:
    """An event of a person, and the way to answer them."""

    def __init__(
        self, session: AsyncSession, event: OfPerson, guest: Guest, now: datetime
    ) -> None:
        self.session, self.event, self.guest, self.now = session, event, guest, now
        self.seldom = isinstance(event, Words) and event.kind == "other"

    def say(self, what: Say, *, each_time: bool = False, **about: str) -> None:
        say(
            self.session,
            self.guest,
            what,
            self.event.event_id,
            self.now,
            each_time=each_time,
            seldom=self.seldom,
            **about,
        )


async def _guest(session: AsyncSession, event: OfPerson, now: datetime) -> Answering:
    """Whoever sent it, under their lock; one who comes for the first time is made
    known to comms."""
    guest = await hold_guest(session, event.telegram_id)
    name = first_name(event.name)
    if guest is None:
        guest = Guest(
            id=uuid.uuid4(),
            telegram_id=event.telegram_id,
            name=name,
            seen_at=now,
            said=[],
        )
        session.add(guest)
        await session.flush()
        introduce(session, guest, now)
    guest.name, guest.seen_at = name, now
    return Answering(session, event, guest, now)


async def _clock(session: AsyncSession) -> datetime:
    found: datetime = (
        await session.execute(select(func.clock_timestamp()))
    ).scalar_one()
    return found


async def _welcome(held: Held, to: Answering) -> None:
    if held.party.ends_at <= held.now:
        to.say(Say.OVER, party=held.party.name)
    elif to.guest.name:
        to.say(Say.WELCOME, party=held.party.name, name=to.guest.name, most=MOST_MB)
    else:
        to.say(Say.WELCOME_NAMELESS, party=held.party.name, most=MOST_MB)


async def _party_by(session: AsyncSession, code: str) -> Held | None:
    party_id = await session.scalar(select(Party.id).where(Party.guest_code == code))
    if party_id is None:
        return None
    held = await hold_party(session, party_id, owner_id=None)
    # Changed while its lock was waited for.
    return held if held is not None and held.party.guest_code == code else None


async def _where(session: AsyncSession, telegram_id: int) -> tuple[Held | None, bool]:
    """The party the guest is at, under its lock; and is it one that was deleted. The
    feed is held: nobody else brings a guest to another party meanwhile."""
    found = (
        await session.execute(
            select(Guest.party_id, Guest.code).where(Guest.telegram_id == telegram_id)
        )
    ).one_or_none()
    if found is None or found.party_id is None:
        return None, False
    held = await hold_party(session, found.party_id, owner_id=None)
    if held is None:
        return None, True
    return (held if held.party.guest_code == found.code else None), False


async def _host_starts(session: AsyncSession, event: Start) -> uuid.UUID | None:
    """The host who started the bot, which may write to them from now on."""
    may = update(User).where(User.telegram_id == event.telegram_id)
    host_id = await session.scalar(
        may.values(bot_access=True, bot_lost=False).returning(User.id)
    )
    if host_id is not None:
        now = await _clock(session)
        introduce_host(session, host_id, event.telegram_id, now)
    return host_id


async def _start(session: AsyncSession, event: Start) -> None:
    host_id = await _host_starts(session, event)
    if host_id is not None and event.code in (None, HOST_CODE):
        ready(session, host_id, event.event_id, await _clock(session))
        return
    if event.code is None:
        held, _ = await _where(session, event.telegram_id)
    else:
        held = await _party_by(session, event.code)
    to = await _guest(session, event, held.now if held else await _clock(session))
    guest = to.guest
    if event.code is not None:
        if guest.came_at is not None and event.at < guest.came_at:
            return
        if held is not None and held.party.ends_at > held.now:
            guest.party_id, guest.code = held.party.id, event.code
            guest.came_at = event.at
    if held is None:
        to.say(Say.NO_PARTY)
    else:
        await _welcome(held, to)


async def _offer(held: Held, to: Answering, file: File) -> None:
    party, session = held.party, held.session
    if not looks_like_music(file):
        to.say(Say.NOT_MUSIC)
        return
    if file.size is not None and file.size > RESERVED:
        to.say(Say.TOO_LARGE, most=MOST_MB)
        return
    if not party.takes_offers:
        to.say(Say.CLOSED)
        return
    before = await offers.already(held, file.file_unique)
    if before is not None:
        to.say(Say.REFUSED if before is Status.DECLINED else Say.SAME)
        return
    waiting = await session.scalar(
        select(func.count())
        .select_from(Offer)
        .where(
            Offer.party_id == party.id,
            Offer.guest_id == to.guest.id,
            Offer.status == Status.WAITING,
        )
    )
    if (waiting or 0) >= WAITING_MOST:
        to.say(Say.TOO_MANY, most=str(WAITING_MOST))
        return
    title, artist = by_words(
        file.title or "", file.performer or "", file.file_name or ""
    )
    session.add(
        Offer(
            id=uuid.uuid4(),
            party_id=party.id,
            guest_id=to.guest.id,
            file=file.file,
            file_unique=file.file_unique,
            title=title,
            artist=artist,
            seconds=file.duration,
            status=Status.WAITING,
        )
    )
    early = held.now < party.starts_at
    to.say(
        Say.TAKEN_EARLY if early else Say.TAKEN,
        each_time=True,
        track=track_of(title, artist),
    )


async def _other(session: AsyncSession, event: OfPerson) -> None:
    held, deleted = await _where(session, event.telegram_id)
    to = await _guest(session, event, held.now if held else await _clock(session))
    if held is None:
        to.say(Say.DELETED if deleted else Say.NO_PARTY)
    elif held.party.ends_at <= held.now:
        to.say(Say.OVER, party=held.party.name)
    elif isinstance(event, File):
        await _offer(held, to, event)
    else:
        to.say(Say.NOT_MUSIC)


async def _press(session: AsyncSession, event: Press) -> None:
    word, _, number = event.data.partition(":")
    try:
        offer_id = uuid.UUID(number)
    except ValueError:
        return  # comms gives back what it was given: it is of no message of these
    query = (
        select(Party.id, Party.owner_id)
        .join(Offer, Offer.party_id == Party.id)
        .join(User, User.id == Party.owner_id)
        .where(Offer.id == offer_id, User.telegram_id == event.telegram_id)
    )
    found = (await session.execute(query)).one_or_none()
    if found is None or word not in (YES, NO):
        await asks.restored(session, event.message)
        return
    await hold_person(session, found.owner_id)
    held = await hold_party(session, found.id, owner_id=found.owner_id)
    if held is not None:
        await offers.decide(held, offer_id, yes=word == YES, disk_is_low=disk.is_low())
        await asks.pressed(held, offer_id, event.message)


async def act(stores: Stores, event: Event) -> bool:
    """What an event does, once. ``False`` -- it was seen."""
    async with stores.sessions.begin() as session:
        await hold_feed(session)
        if not await _is_new(session, event.event_id):
            return False
        match event:
            case Start():
                await _start(session, event)
            case Press():
                await _press(session, event)
            case FileResult():
                copy = Copy(event.outcome, event.failure)
                await offers.by_key(session, event.idempotency_key, copy)
            case _:
                await _other(session, event)
    return True


async def _is_new(session: AsyncSession, event_id: uuid.UUID) -> bool:
    new = insert(EventSeen).values(event_id=event_id).on_conflict_do_nothing()
    return await session.scalar(new.returning(EventSeen.event_id)) is not None


# -- the reading -----------------------------------------------------------------------


class Reader:
    """The reading of the feed, by one process. It keeps how often the event it stands
    before has failed; begun anew, it begins to count anew."""

    def __init__(self, stores: Stores, comms: Inbound) -> None:
        self._stores, self._comms = stores, comms
        self._failing: tuple[uuid.UUID, int] | None = None

    async def _act(self, came: Came) -> None:
        if came.event is None:
            logger.warning(
                "an event of comms is not known",
                extra={"event": "guests.unknown", "ctx": {"id": str(came.event_id)}},
            )
            return
        try:
            await act(self._stores, came.event)
        except Exception as error:
            if isinstance(error, (SQLAlchemyError, OSError)) and not isinstance(
                error, (DataError, IntegrityError)
            ):
                raise  # the database: the event has no fault
            number = came.event.event_id
            before, count = self._failing or (number, 0)
            count = count + 1 if before == number else 1
            self._failing = (number, count)
            if count < TRIES:
                raise InboundError("event_failed") from None
            # Its text may have what the person wrote: the class alone.
            ctx = {"id": str(number), "class": type(error).__name__}
            logger.error(
                "an event of comms is passed by: %s",
                type(error).__name__,
                extra={"event": "guests.dropped", "ctx": ctx},
            )

    async def read(self) -> bool:
        """A page. ``False`` -- there is nothing more now."""
        async with self._stores.sessions() as session:
            cursor = await session.scalar(select(Feed.cursor))
        try:
            page = await self._comms.read(cursor)
        except InboundError as error:
            if error.said != "cursor_expired" or cursor is None:
                raise
            logger.warning(
                "the feed is read from its beginning",
                extra={"event": "guests.cursor_expired"},
            )
            page = await self._comms.read(None)
        for came in page.came:
            await self._act(came)
        async with self._stores.sessions.begin() as session:
            (await hold_feed(session)).cursor = page.cursor
        return bool(page.came)


# -- what is no longer anybody's -------------------------------------------------------


async def tidy(stores: Stores) -> None:
    """The offers of parties long over, guests with nothing left, the old numbers."""
    await offers.tidy(stores)
    here = exists().where(
        Party.id == Guest.party_id,
        Party.guest_code == Guest.code,
        Party.ends_at > func.now() - GUESTS_KEPT,
    )
    nothing = (
        Guest.seen_at < func.now() - IDLE,
        ~here,
        ~exists().where(Offer.guest_id == Guest.id),
    )
    async with stores.sessions() as session:
        numbers = list(await session.scalars(select(Guest.telegram_id).where(*nothing)))
    for number in numbers:
        async with stores.sessions.begin() as session:
            guest = await hold_guest(session, number)
            again = select(Guest.id).where(Guest.telegram_id == number, *nothing)
            if guest is not None and await session.scalar(again) is not None:
                forget(session, guest, await _clock(session))
                await session.delete(guest)
    async with stores.sessions.begin() as session:
        await asks.tidy(session)
        await session.execute(delete(EventSeen).where(EventSeen.at < func.now() - SEEN))
