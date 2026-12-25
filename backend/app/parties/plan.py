"""What the owner enters about a party, checked and turned into what is kept.

THE CLOCK. The page sends the hours of the place, ``YYYY-MM-DDTHH:MM``, and the
name of its zone; the moments are made here, and the hours to show are made of
them here again. So the page counts no time, and it does not matter where the owner
is or how old their browser is. The zones are those of the package ``tzdata``, old
names among them: browsers still send ``Asia/Calcutta``.

- an hour the zone skips when its clocks go forward is refused;
- an hour it has twice is the first of the two;
- another zone for the same hours is another moment: the owner mends a mistake.

THE NAME is somebody's text: kept as it is but for what no name has -- control
characters, halves of surrogates (Postgres takes neither) -- and runs of spaces and
line breaks, each made one space. It is measured in characters of Unicode.

Every field at fault is named at once, each with a word of ``Fault``; the page has
a sentence for each.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from importlib.resources import files
from zoneinfo import ZoneInfo

NAME_LONGEST = 80
SHORTEST = timedelta(hours=1)
LONGEST = timedelta(hours=24)
AHEAD = timedelta(days=366)

ZONES = frozenset(
    files("tzdata").joinpath("zones").read_text(encoding="utf-8").split()
) - {"Factory"}

_CLOCK = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")
# A year of a real party; the ends of the calendar do not survive a zone.
_YEARS = range(2000, 3000)


class Fault(StrEnum):
    """What is wrong with a field."""

    EMPTY = "empty"
    TOO_LONG = "too_long"
    UNKNOWN = "unknown"
    NOT_A_TIME = "not_a_time"
    NO_SUCH_HOUR = "no_such_hour"
    TOO_FAR = "too_far"
    BEFORE_START = "before_start"
    TOO_SHORT = "too_short"
    PAST = "past"


@dataclass(frozen=True)
class Plan:
    """A party as the owner wants it, good to be kept."""

    name: str
    zone: str
    starts_at: datetime
    ends_at: datetime


def clean_name(given: str) -> str:
    """``given`` as it is kept (module docstring)."""
    kept = "".join(
        each
        for each in given
        if each.isspace() or unicodedata.category(each) not in ("Cc", "Cs")
    )
    return " ".join(kept.split())


def _name_fault(name: str) -> Fault | None:
    # Z -- spaces, Cf -- marks with no shape of their own: nothing to see.
    seen = (unicodedata.category(each) for each in name)
    if all(each.startswith("Z") or each == "Cf" for each in seen):
        return Fault.EMPTY
    return Fault.TOO_LONG if len(name) > NAME_LONGEST else None


def checked_name(given: str) -> str | Fault:
    """The name as it is kept, or what is wrong with it."""
    name = clean_name(given)
    return _name_fault(name) or name


def moment(clock: str, zone: ZoneInfo) -> datetime | Fault:
    """The moment when the clocks of ``zone`` show ``clock``."""
    if not _CLOCK.fullmatch(clock) or int(clock[:4]) not in _YEARS:
        return Fault.NOT_A_TIME
    try:
        shown = datetime.fromisoformat(clock)
    except ValueError:
        return Fault.NOT_A_TIME
    # fold=0, the default, is the first of two such hours
    found = shown.replace(tzinfo=zone).astimezone(UTC)
    if clock_of(found, zone) != clock:
        return Fault.NO_SUCH_HOUR
    return found


def clock_of(when: datetime, zone: ZoneInfo) -> str:
    """What the clocks of ``zone`` show at ``when``."""
    return when.astimezone(zone).strftime("%Y-%m-%dT%H:%M")


def _length_fault(starts_at: datetime, ends_at: datetime) -> Fault | None:
    length = ends_at - starts_at
    if length <= timedelta():
        return Fault.BEFORE_START
    if length < SHORTEST:
        return Fault.TOO_SHORT
    return Fault.TOO_LONG if length > LONGEST else None


def make_plan(
    *, name: str, zone: str, starts: str, ends: str, now: datetime
) -> Plan | dict[str, Fault]:
    """The plan, or the fields at fault. The hours of a zone nobody knows are not
    looked at. A start in the past is well: the evening has begun already."""
    faults: dict[str, Fault] = {}
    kept = checked_name(name)
    if isinstance(kept, Fault):
        faults["name"] = kept
    if zone not in ZONES:
        return {**faults, "zone": Fault.UNKNOWN}

    place = ZoneInfo(zone)
    starts_at, ends_at = moment(starts, place), moment(ends, place)
    if isinstance(starts_at, Fault):
        faults["starts"] = starts_at
    elif starts_at - now > AHEAD:
        faults["starts"] = Fault.TOO_FAR
    if isinstance(ends_at, Fault):
        faults["ends"] = ends_at
    else:
        wrong = None
        if not isinstance(starts_at, Fault):
            wrong = _length_fault(starts_at, ends_at)
        if wrong is None and ends_at <= now:
            wrong = Fault.PAST
        if wrong is not None:
            faults["ends"] = wrong

    if faults or isinstance(starts_at, Fault) or isinstance(ends_at, Fault):
        return faults
    return Plan(name=kept, zone=zone, starts_at=starts_at, ends_at=ends_at)
