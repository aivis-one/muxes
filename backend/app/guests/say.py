"""What the bot says to a guest, and what comms is told of the guest.

Nothing is sent here: a letter is a row in the transaction of what led to it, and goes
after it (``app/guests/post.py``). The words are of the brand, by the names below
(``comms-profile/types.yaml``); the product gives the few things that stand in braces.

NOT AN ANSWER FOR EACH MESSAGE. The very same is said once in ``AGAIN``, and nobody is
written to more than ``MOST`` times in it, whatever they send. What comms calls
``other`` is answered once in ``SELDOM``: a sticker is one, and so is a word of
Telegram's own, that a message was pinned, which nobody wrote; comms cannot tell them
apart. Marks of what was said are kept with the guest for as long.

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

from app.guests.models import Guest, Letter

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
}
"""What stands in the braces of each. The brand is held to the same
(``frontend/src/texts.json``), for comms would send a letter with a bare ``{party}``."""


def _version(now: datetime) -> int:
    """Of a snapshot of the guest: it grows with the time, as the contract advises."""
    return int(now.timestamp() * 1000)


def _snapshot(guest: Guest, now: datetime, *, there: bool) -> Letter:
    data: dict[str, object] = {
        "v": 1,
        "recipient_id": str(guest.id),
        "version": _version(now),
        "telegram_id": guest.telegram_id if there else None,
        "email": None,
        "locale": None,
        "timezone": None,
        "active": there,
    }
    return Letter(event="user_upserted", data=data)


def introduce(session: AsyncSession, guest: Guest, now: datetime) -> None:
    """To comms, which writes to nobody it does not know. Once: nothing of what it is
    told of a guest ever changes."""
    session.add(_snapshot(guest, now, there=True))


def forget(session: AsyncSession, guest: Guest, now: datetime) -> None:
    """The guest has no chat any more (module docstring)."""
    session.add(_snapshot(guest, now, there=False))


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
    data: dict[str, object] = {
        "v": 1,
        "idempotency_key": str(event_id),
        "type": what.value,
        "target_type": "user",
        "target_value": str(guest.id),
        "expiry_at": (now + LATE).isoformat(),
    }
    if about:
        data["action_data"] = about
    session.add(Letter(event="notification_request", data=data, until=now + LATE))
    return True


def track_of(title: str, artist: str) -> str:
    """The track as it is named to the one who sent it."""
    name = " — ".join(each for each in (artist, title) if each) or UNNAMED
    return name if len(name) <= TRACK_LONGEST else f"{name[: TRACK_LONGEST - 1]}…"
