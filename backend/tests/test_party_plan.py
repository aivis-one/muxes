"""What the owner enters, checked: every border on both of its sides, by a clock of
the test."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.parties.plan import ZONES, Plan, clean_name, clock_of, make_plan, moment

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
GOOD = {
    "name": "Party",
    "zone": "UTC",
    "starts": "2026-12-31T22:00",
    "ends": "2027-01-01T04:00",
}


def plan(**changed: str) -> Plan | dict[str, str]:
    made = make_plan(**{**GOOD, **changed}, now=NOW)
    return made if isinstance(made, Plan) else {k: str(v) for k, v in made.items()}


def test_a_good_form_is_a_plan() -> None:
    assert plan() == Plan(
        name="Party",
        zone="UTC",
        starts_at=datetime(2026, 12, 31, 22, 0, tzinfo=UTC),
        ends_at=datetime(2027, 1, 1, 4, 0, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("  New   Year ", "New Year"),
        ("a\nb\r\n\tc\u2028d\u00a0e", "a b c d e"),
        ("a\0b\x07\x9f\ud800c", "abc"),
        ("a \0 b", "a b"),
        ("<b>x</b>", "<b>x</b>"),
        ("👩\u200d🎤", "👩\u200d🎤"),  # a joiner is a part of the sign
        ("\u202eabc", "\u202eabc"),
    ],
)
def test_a_name_is_cleaned(given: str, kept: str) -> None:
    assert clean_name(given) == kept
    made = plan(name=given)
    assert isinstance(made, Plan)
    assert made.name == kept


@pytest.mark.parametrize(
    ("name", "fault"),
    [
        ("", "empty"),
        (" \n\t\u00a0", "empty"),
        ("\0", "empty"),
        ("\u200b\u2060 \ufeff", "empty"),
        ("a", None),
        ("a" * 80, None),
        ("👾" * 80, None),
        ("  " + "a" * 80 + "  ", None),
        ("a" * 81, "too_long"),
        ("👾" * 81, "too_long"),
    ],
)
def test_the_length_of_a_name(name: str, fault: str | None) -> None:
    made = plan(name=name)
    assert (made if fault else isinstance(made, Plan)) == (
        {"name": fault} if fault else True
    )


@pytest.mark.parametrize(
    "zone",
    ["", "Mars/Olympus", "../etc/passwd", "America", "Factory", "europe/moscow", "\0"],
)
def test_a_zone_nobody_knows(zone: str) -> None:
    """Its hours are not judged: there is nothing to judge them by."""
    assert plan(zone=zone) == {"zone": "unknown"}
    assert plan(zone=zone, starts="x", name="") == {"zone": "unknown", "name": "empty"}


def test_the_zones_browsers_send_are_known() -> None:
    old = {"Asia/Calcutta", "Europe/Kiev", "Asia/Saigon", "Asia/Katmandu", "UTC"}
    assert old <= ZONES
    assert len(ZONES) > 500
    for zone in sorted(ZONES):
        assert isinstance(plan(zone=zone, ends="2027-01-01T20:00"), Plan), zone


@pytest.mark.parametrize(
    "clock",
    [
        "",
        "x",
        "2026-12-31",
        "2026-12-31T22:00:00",
        "2026-12-31T22:00Z",
        "2026-12-31 22:00",
        "2026-12-31T24:00",
        "2026-02-30T22:00",
        "2026-13-01T22:00",
        "٢٠٢٦-12-31T22:00",
        "2026-12-31T22:00\n",
        "0001-01-01T00:00",
        "1999-12-31T22:00",
        "3000-01-01T00:00",
        "9999-12-31T23:59",
    ],
)
def test_what_is_no_time(clock: str) -> None:
    for zone in ("UTC", "Asia/Vladivostok", "America/New_York"):
        assert plan(zone=zone, starts=clock) == {"starts": "not_a_time"}
        assert plan(zone=zone, ends=clock) == {"ends": "not_a_time"}


@pytest.mark.parametrize(
    ("starts", "ends", "faults"),
    [
        ("2026-12-31T22:00", "2026-12-31T21:59", {"ends": "before_start"}),
        ("2026-12-31T22:00", "2026-12-31T22:00", {"ends": "before_start"}),
        ("2026-12-31T22:00", "2026-12-31T22:01", {"ends": "too_short"}),
        ("2026-12-31T22:00", "2026-12-31T22:59", {"ends": "too_short"}),
        ("2026-12-31T22:00", "2026-12-31T23:00", None),
        ("2026-12-31T22:00", "2027-01-01T22:00", None),
        ("2026-12-31T22:00", "2027-01-01T22:01", {"ends": "too_long"}),
        ("2026-12-31T02:00", "2026-12-31T12:00", {"ends": "past"}),  # just now
        ("2026-12-31T02:00", "2026-12-31T12:01", None),  # it goes on
        ("2026-12-30T12:00", "2026-12-31T11:00", {"ends": "past"}),
        ("2028-01-01T12:00", "2028-01-01T14:00", None),  # 366 days
        ("2028-01-01T12:01", "2028-01-01T14:00", {"starts": "too_far"}),
        ("x", "2026-12-31T11:00", {"starts": "not_a_time", "ends": "past"}),
        ("x", "2030-12-31T11:00", {"starts": "not_a_time"}),
        (
            "2028-01-01T12:01",
            "2028-01-01T12:00",
            {"starts": "too_far", "ends": "before_start"},
        ),
    ],
)
def test_the_borders_of_the_time(
    starts: str, ends: str, faults: dict[str, str] | None
) -> None:
    made = plan(starts=starts, ends=ends)
    assert isinstance(made, Plan) if faults is None else made == faults


def test_every_field_at_fault_is_named_at_once() -> None:
    assert plan(name="", starts="x", ends="y") == {
        "name": "empty",
        "starts": "not_a_time",
        "ends": "not_a_time",
    }


# -- clocks that go forward and back -----------------------------------------------

BERLIN = ZoneInfo("Europe/Berlin")


def test_an_hour_the_zone_skips() -> None:
    """28.03.2027 the clocks go from 02:00 to 03:00."""
    for clock, there in {
        "2027-03-28T01:59": True,
        "2027-03-28T02:00": False,
        "2027-03-28T02:59": False,
        "2027-03-28T03:00": True,
    }.items():
        assert isinstance(moment(clock, BERLIN), datetime) is there, clock
    skipped = {"starts": "2027-03-28T02:30", "ends": "2027-03-28T08:00"}
    assert plan(zone="Europe/Berlin", **skipped) == {"starts": "no_such_hour"}
    skipped = {"starts": "2027-03-27T22:00", "ends": "2027-03-28T02:30"}
    assert plan(zone="Europe/Berlin", **skipped) == {"ends": "no_such_hour"}


def test_an_hour_the_zone_has_twice_is_the_first() -> None:
    """31.10.2027 the clocks go from 03:00 back to 02:00."""
    first = datetime(2027, 10, 31, 0, 30, tzinfo=UTC)
    assert moment("2027-10-31T02:30", BERLIN) == first
    for when in (first, first + timedelta(hours=1)):
        assert clock_of(when, BERLIN) == "2027-10-31T02:30"


def test_a_party_is_as_long_as_it_lasts_and_not_as_its_clocks_show() -> None:
    zone = "Europe/Berlin"
    # 01:30 -> 03:00 is half an hour of a night in March
    assert plan(zone=zone, starts="2027-03-28T01:30", ends="2027-03-28T03:00") == {
        "ends": "too_short"
    }
    # and a day of October lasts 25 hours
    assert plan(zone=zone, starts="2027-10-30T12:00", ends="2027-10-31T12:00") == {
        "ends": "too_long"
    }
    made = plan(zone=zone, starts="2027-10-30T12:00", ends="2027-10-31T11:00")
    assert isinstance(made, Plan)
