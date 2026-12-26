"""How long what is of a party is kept: its music, and its guests with their offers.

THE MUSIC is kept ``MUSIC_KEPT`` after the end of the party. One rule for all who ask
it, each with the party under its lock: a change of the party
(``app/parties/router.py``), the worker that removes the music (``app/worker/tidy.py``)
and the others. At that very moment the party is closed: it is read and deleted, and not
changed, and its hours stay as they are, so it is never open again. The rule is of the
time alone: a party with no music closes as any other.

THE GUESTS are strangers, and what they told us goes sooner: ``GUESTS_KEPT``. The party
is not closed by that. Held once more after it, it has the same code and new guests.
"""

from datetime import datetime, timedelta
from enum import StrEnum

from app.parties.models import Party

MUSIC_KEPT = timedelta(days=30)
GUESTS_KEPT = timedelta(days=7)


def kept_until(party: Party) -> datetime:
    return party.ends_at + MUSIC_KEPT


def is_closed(party: Party, now: datetime) -> bool:
    return kept_until(party) <= now


def guests_are_over(party: Party, now: datetime) -> bool:
    return party.ends_at + GUESTS_KEPT <= now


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
