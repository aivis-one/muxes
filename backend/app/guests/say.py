"""What the bot says to a guest and to a host, and what comms is told of them.

Nothing is sent here: a letter is a row in the transaction of what led to it, and goes
after it (``app/guests/post.py``). The words are of the brand, by the names below
(``comms-profile/types.yaml``); the product gives the few things that stand in braces.

NOT AN ANSWER FOR EACH MESSAGE. The very same is said once in ``AGAIN``, and nobody is
written to more than ``MOST`` times in it, whatever they send. What comms calls
``other`` is answered once in ``SELDOM``: a sticker is one, and so is a word of
Telegram's own, that a message was pinned, which nobody wrote; comms cannot tell them
apart. Marks of what was said are kept with the guest for as long.

THE HOST'S DECISION is told to the guest whatever was said before: there is one of each
offer (``decided``). WHERE an answer to a guest goes is in one place, ``_to_guest``.

FORGETTING. comms is not told to delete a guest: that would delete, by the number of
Telegram, all that person ever sent the bot, and the same person may be a host, or may
be writing this very moment. It is told that the guest has no chat any more. What came
from them comms forgets by itself, events in a week and files in a month.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.guests.models import Guest, Letter, Offer

AGAIN = timedelta(minutes=1)
MOST = 6
SELDOM = timedelta(hours=1)
LATE = timedelta(hours=1)
"""An answer that waited for so long is of no use to anybody."""

TRACK_LONGEST = 100
UNNAMED = "♪"


class Say(StrEnum):
    """The letters, by their types."""

    WELCOME = "guest.welcome"
    WELCOME_NAMELESS = "guest.welcome_nameless"
    NO_PARTY = "guest.no_party"
    TAKEN = "offer.taken"
    TAKEN_EARLY = "offer.taken_early"
    SAME = "offer.same"
    TOO_MANY = "offer.too_many"
    TOO_LARGE = "offer.too_large"
    NOT_MUSIC = "offer.not_music"
    OVER = "offer.over"
    DELETED = "offer.deleted"
    PLAYING = "offer.playing"
    DECLINED = "offer.declined"
    REFUSED = "offer.refused"
    BROKEN = "offer.broken"
    TWICE = "offer.twice"
    CLOSED = "offer.closed"

    HOST_READY = "host.ready"
    ASK_NEW = "ask.new"
    ASK_NAMELESS = "ask.new_nameless"
    ASK_LOADING = "ask.loading"
    ASK_TAKEN = "ask.taken"
    ASK_DECLINED = "ask.declined"
    ASK_AGAIN = "ask.again"
    ASK_FULL = "ask.full"
    ASK_NO_ROOM = "ask.no_room"
    ASK_NO_DISK = "ask.no_disk"
    ASK_TWICE = "ask.twice"
    ASK_BROKEN = "ask.broken"
    ASK_REMOVED = "ask.removed"
    ASK_OVER = "ask.over"
    ASK_DELETED = "ask.deleted"


ABOUT: dict[Say, tuple[str, ...]] = {
    Say.WELCOME: ("party", "name", "most"),
    Say.WELCOME_NAMELESS: ("party", "most"),
    Say.NO_PARTY: (),
    Say.TAKEN: ("track",),
    Say.TAKEN_EARLY: ("track",),
    Say.SAME: (),
    Say.TOO_MANY: ("most",),
    Say.TOO_LARGE: ("most",),
    Say.NOT_MUSIC: (),
    Say.OVER: ("party",),
    Say.DELETED: (),
    Say.PLAYING: ("track",),
    Say.DECLINED: ("track",),
    Say.REFUSED: (),
    Say.BROKEN: ("track",),
    Say.TWICE: ("track",),
    Say.CLOSED: (),
    Say.HOST_READY: (),
    Say.ASK_NEW: ("track", "length", "guest", "party"),
    Say.ASK_NAMELESS: ("track", "length", "party"),
    Say.ASK_LOADING: ("track",),
    Say.ASK_TAKEN: ("track",),
    Say.ASK_DECLINED: ("track",),
    Say.ASK_AGAIN: ("track",),
    Say.ASK_FULL: ("track", "most"),
    Say.ASK_NO_ROOM: ("track",),
    Say.ASK_NO_DISK: ("track",),
    Say.ASK_TWICE: ("track",),
    Say.ASK_BROKEN: ("track",),
    Say.ASK_REMOVED: ("track",),
    Say.ASK_OVER: ("track",),
    Say.ASK_DELETED: ("track",),
}
"""What stands in the braces of each. The brand is held to the same
(``frontend/src/texts.json``), for comms would send a letter with a bare ``{party}``."""

DECIDES = frozenset(
    {
        Say.ASK_NEW,
        Say.ASK_NAMELESS,
        Say.ASK_AGAIN,
        Say.ASK_FULL,
        Say.ASK_NO_ROOM,
        Say.ASK_NO_DISK,
    }
)
"""Those with the two buttons under them. The brand has their labels."""
YES, NO = "yes", "no"
HOST_CODE = "host"
"""What the cabinet's link to the bot starts it with: a chat that is there already has
the button for it too. No code of a party is so short."""


def _version(now: datetime) -> int:
    """Of a snapshot of the guest: it grows with the time, as the contract advises."""
    return int(now.timestamp() * 1000)


def _snapshot(person: uuid.UUID, telegram_id: int | None, now: datetime) -> Letter:
    data: dict[str, object] = {
        "v": 1,
        "recipient_id": str(person),
        "version": _version(now),
        "telegram_id": telegram_id,
        "email": None,
        "locale": None,
        "timezone": None,
        "active": telegram_id is not None,
    }
    return Letter(event="user_upserted", data=data)


def introduce(session: AsyncSession, guest: Guest, now: datetime) -> None:
    """To comms, which writes to nobody it does not know. Once: nothing of what it is
    told of a guest ever changes."""
    session.add(_snapshot(guest.id, guest.telegram_id, now))


def introduce_host(
    session: AsyncSession, host_id: uuid.UUID, telegram_id: int, now: datetime
) -> None:
    """The same of a host, whenever they let the bot write to them."""
    session.add(_snapshot(host_id, telegram_id, now))


def forget(session: AsyncSession, guest: Guest, now: datetime) -> None:
    """The guest has no chat any more (module docstring)."""
    session.add(_snapshot(guest.id, None, now))


def _since(guest: Guest, since: datetime) -> list[list[object]]:
    return [each for each in guest.said if float(str(each[1])) > since.timestamp()]


def _mark(what: Say, about: Mapping[str, str]) -> str:
    text = json.dumps([what, about], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def say(
    session: AsyncSession,
    guest: Guest,
    what: Say,
    event_id: uuid.UUID,
    now: datetime,
    *,
    each_time: bool = False,
    seldom: bool = False,
    **about: str,
) -> bool:
    """An answer to the event. ``each_time`` -- though the same was just said: two
    tracks may have one name; ``seldom`` -- not if it was said in ``SELDOM``. ``False``
    -- there was enough said already."""
    if set(about) != set(ABOUT[what]):
        raise ValueError(f"{what} is told of {ABOUT[what]}")
    lately = _since(guest, now - AGAIN)
    mark = str(event_id) if each_time else _mark(what, about)
    kept = _since(guest, now - SELDOM)
    same = kept if seldom else lately
    if len(lately) >= MOST or any(each[0] == mark for each in same):
        return False
    guest.said = [*kept, [mark, now.timestamp()]]
    _to_guest(session, guest.id, what, str(event_id), now, about)
    return True


def _to_guest(
    session: AsyncSession,
    guest_id: uuid.UUID,
    what: Say,
    key: str,
    now: datetime,
    about: Mapping[str, str],
) -> None:
    session.add(letter_to(guest_id, what, key, about, until=now + LATE))


def letter_to(
    person: uuid.UUID,
    what: Say,
    key: str,
    about: Mapping[str, str],
    *,
    until: datetime | None = None,
    telegram: Mapping[str, object] | None = None,
) -> Letter:
    data: dict[str, object] = {
        "v": 1,
        "idempotency_key": key,
        "type": what.value,
        "target_type": "user",
        "target_value": str(person),
    }
    if until is not None:
        data["expiry_at"] = until.isoformat()
    if about:
        data["action_data"] = dict(about)
    if telegram is not None:
        data["telegram"] = telegram
    return Letter(event="notification_request", data=data, until=until)


def decided(session: AsyncSession, offer: Offer, what: Say, now: datetime) -> None:
    """What became of the offer, to the guest who made it."""
    about = {"track": track_of(offer.title, offer.artist)} if ABOUT[what] else {}
    _to_guest(session, offer.guest_id, what, f"{offer.id}:{what}", now, about)


def ready(
    session: AsyncSession, host_id: uuid.UUID, event_id: uuid.UUID, now: datetime
) -> None:
    """To a host who started the bot."""
    letter = letter_to(host_id, Say.HOST_READY, str(event_id), {}, until=now + LATE)
    session.add(letter)


def track_of(title: str, artist: str) -> str:
    """The track as it is named to the one who sent it."""
    name = " — ".join(each for each in (artist, title) if each) or UNNAMED
    return name if len(name) <= TRACK_LONGEST else f"{name[: TRACK_LONGEST - 1]}…"
