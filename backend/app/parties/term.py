"""How long the music of a party is kept: seven days after its end.

One rule for both who ask it, each with the party under its lock: a change of the
party (``app/parties/router.py``) and the worker that removes the music
(``app/worker/tidy.py``). At that very moment the party is closed: it is read and
deleted, and not changed, and its hours stay as they are, so it is never open again.
The rule is of the time alone: a party with no music closes as any other.
"""

from datetime import datetime, timedelta
from enum import StrEnum

from app.parties.models import Party

KEPT = timedelta(days=7)


def kept_until(party: Party) -> datetime:
    return party.ends_at + KEPT


def is_closed(party: Party, now: datetime) -> bool:
    return kept_until(party) <= now


class State(StrEnum):
    """Where in its time a party is: told by the clock and kept nowhere."""

    UPCOMING = "upcoming"
    LIVE = "live"
    ENDED = "ended"
    CLOSED = "closed"


def state_of(party: Party, now: datetime) -> State:
    if now < party.starts_at:
        return State.UPCOMING
    if now < party.ends_at:
        return State.LIVE
    return State.CLOSED if is_closed(party, now) else State.ENDED
