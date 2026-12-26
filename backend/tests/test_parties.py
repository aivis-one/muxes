"""A party by its routes: made, listed, read, changed, deleted -- by its owner."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from redis import Redis

from app.parties.plan import Fault, moment
from tests.comms_double import Double
from tests.conftest import FRONTEND, execute, query_scalar
from tests.failing import NAME
from tests.parties import (
    COUNT,
    NOT_FOUND,
    PARTIES,
    faults,
    form,
    hours,
    later,
    make,
)
from tests.signin import (
    ATTEMPT,
    RETURN,
    SESSION,
    START,
    Browser,
    browser,
    client,
    comms,
    other,
    owner,
)
from tests.test_probe_mx_5 import server

__all__ = ["browser", "client", "comms", "other", "owner"]

ENDED = (
    "UPDATE parties SET ends_at = now() - interval '{0}', "
    "starts_at = now() - interval '{0}' - interval '2 hours' WHERE name = '{1}'"
)
ROW = "SELECT row_to_json(parties)::text FROM parties WHERE name = '{}'"


def names(who: Browser) -> list[tuple[str, str]]:
    answer = who.ask("GET", PARTIES)
    assert answer.status_code == 200, answer.text
    return [(each["name"], each["state"]) for each in answer.json()["parties"]]


# -- the owner's -------------------------------------------------------------------


def test_a_party_lives(owner: Browser, migrated_db: str) -> None:
    """Made, listed, read, changed, deleted."""
    assert owner.ask("GET", PARTIES).json() == {"parties": []}
    asked = form(name="  New \n Year ", zone="Asia/Omsk")
    made = owner.ask("POST", PARTIES, json=asked)
    assert made.status_code == 201
    view = made.json()
    assert view == {
        "id": view["id"],
        "name": "New Year",
        "zone": "Asia/Omsk",
        "starts": asked["starts"],
        "ends": asked["ends"],
        "kept": later(asked["ends"], days=30),
        "state": view["state"],
    }
    path = f"{PARTIES}/{view['id']}"
    assert owner.ask("GET", path).json() == view
    assert owner.ask("GET", PARTIES).json() == {"parties": [view]}

    new = form(name="<b>Old</b>", starts=hours(7), ends=hours(9))
    changed = owner.ask("PUT", path, json=new)
    assert changed.status_code == 200
    assert changed.json() == {
        **{key: new[key] for key in ("name", "zone", "starts", "ends")},
        "id": view["id"],
        "kept": later(new["ends"], days=30),
        "state": "upcoming",
    }
    assert owner.ask("GET", path).json() == changed.json()

    gone = owner.ask("DELETE", path)
    assert (gone.status_code, gone.content) == (204, b"")
    for method in ("GET", "PUT", "DELETE"):
        again = owner.ask(method, path, json=new)
        assert (again.status_code, again.json()) == (404, NOT_FOUND)
    assert query_scalar(migrated_db, COUNT) == 0


def test_the_answers_are_kept_nowhere(owner: Browser) -> None:
    path = make(owner)
    for method, where in (("GET", PARTIES), ("GET", path), ("PUT", path)):
        answer = owner.ask(method, where, json=form())
        assert answer.headers["cache-control"] == "no-store"


def test_the_state_is_told_by_the_time(owner: Browser) -> None:
    make(owner, name="later", starts=hours(30), ends=hours(33))
    make(owner, name="next", starts=hours(5), ends=hours(7))
    make(owner, name="now", starts=hours(-3), ends=hours(2))
    assert names(owner) == [
        ("now", "live"),
        ("next", "upcoming"),
        ("later", "upcoming"),
    ]


def test_the_ended_are_below_the_last_first(owner: Browser, migrated_db: str) -> None:
    for name, ended in (("old", "3 days"), ("older", "32 days"), ("just", "0")):
        make(owner, name=name)
        execute(migrated_db, ENDED.format(ended, name))
    make(owner, name="next")
    assert names(owner) == [
        ("next", "upcoming"),
        ("just", "ended"),
        ("old", "ended"),
        ("older", "closed"),
    ]


def test_a_party_is_closed_thirty_days_after_its_end(
    owner: Browser, migrated_db: str
) -> None:
    """A minute before it is changed, and its music with it; a minute after it is read
    and deleted, and neither its hours nor its name are changed."""
    early, late = make(owner, name="early"), make(owner, name="late")
    execute(
        migrated_db,
        ENDED.format("30 days' + interval '1 minute", "early"),
        ENDED.format("30 days", "late"),
    )
    view = owner.ask("GET", late).json()
    assert view["state"] == "closed"
    assert view["kept"] == later(view["ends"], days=30)
    row = query_scalar(migrated_db, ROW.format("late"))
    for new in ({"name": "x"}, {"starts": hours(5), "ends": hours(9)}, {"name": " "}):
        refused = owner.ask("PUT", late, json={**view, **new})
        assert refused.status_code == 409
        assert refused.json()["error"]["class"] == "conflict"
    assert query_scalar(migrated_db, ROW.format("late")) == row
    assert owner.ask("DELETE", late).status_code == 204

    assert owner.ask("GET", early).json()["state"] == "ended"
    longer = owner.ask("PUT", early, json=form(name="early"))
    assert (longer.status_code, longer.json()["state"]) == (200, "upcoming")


def test_a_party_that_is_over_is_changed_as_any_other(
    owner: Browser, migrated_db: str
) -> None:
    """Changed by MX-7: it was only read and deleted. Its name alone is mended with
    no new hours; any hour touched, all of the form is judged."""
    path = make(owner, name="was", starts=hours(-3), ends=hours(2))
    execute(migrated_db, ENDED.format("30 hours", "was"))
    was = owner.ask("GET", path).json()
    assert was["state"] == "ended"
    named = owner.ask("PUT", path, json={**was, "name": "mended"})
    assert (named.status_code, named.json()) == (200, {**was, "name": "mended"})
    empty = owner.ask("PUT", path, json={**was, "name": " "})
    assert faults(empty) == {"name": "empty"}
    # one end moved, the other days ago: longer than a day
    moved = owner.ask("PUT", path, json={**was, "ends": hours(3)})
    assert faults(moved) == {"ends": "too_long"}
    past = owner.ask("PUT", path, json={**was, "starts": hours(-34)})
    assert faults(past) == {"ends": "past"}
    zone = owner.ask("PUT", path, json={**was, "zone": "Europe/Moscow"})
    assert faults(zone) == {"ends": "past"}
    again = owner.ask("PUT", path, json={**was, "starts": hours(1), "ends": hours(5)})
    assert (again.status_code, again.json()["state"]) == (200, "upcoming")
    execute(
        migrated_db,
        "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours'",
    )
    assert owner.ask("DELETE", path).status_code == 204


# -- the clock of the place --------------------------------------------------------


def test_probe_MX_6_the_same_clock_is_another_moment(
    owner: Browser, migrated_db: str
) -> None:
    """Midnight of one night in Kaliningrad and in Vladivostok: eight hours apart,
    each shown as it was entered. Then the zone is mended: the hours stay."""
    clocks = {"starts": hours(30)[:11] + "00:00", "ends": hours(30)[:11] + "06:00"}
    west = make(owner, name="west", zone="Europe/Kaliningrad", **clocks)
    east = make(owner, name="east", zone="Asia/Vladivostok", **clocks)
    for path in (west, east):
        shown = owner.ask("GET", path).json()
        assert {key: shown[key] for key in clocks} == clocks
    apart = (
        "SELECT extract(epoch FROM w.{0} - e.{0})::int / 3600 "
        "FROM parties w, parties e WHERE w.name = 'west' AND e.name = 'east'"
    )
    assert query_scalar(migrated_db, apart.format("starts_at")) == 8
    assert query_scalar(migrated_db, apart.format("ends_at")) == 8

    mended = form(name="west", zone="Asia/Vladivostok", **clocks)
    assert owner.ask("PUT", west, json=mended).json()["starts"] == clocks["starts"]
    assert query_scalar(migrated_db, apart.format("starts_at")) == 0


# -- another's ---------------------------------------------------------------------


def test_probe_MX_6_a_foreign_party_is_no_party(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    """By every way: one that is another's, one that never was, one deleted, and an
    address that names none are one answer, to the byte; the row is as it was."""
    path = make(owner, name="of Anna")
    make(other, name="of Boris")
    deleted = make(other, name="gone")
    assert other.ask("DELETE", deleted).status_code == 204
    before = query_scalar(migrated_db, ROW.format("of Anna"))
    number = path.rpartition("/")[2]
    none = [
        str(uuid4()),
        deleted.rpartition("/")[2],
        "x",
        "%00",
        number.upper(),
        number.replace("-", ""),
        f"{{{number}}}",
        f"{number}%0A",
    ]
    for method, asked in {
        "GET": None,
        "PUT": form(name="stolen"),
        "DELETE": None,
    }.items():
        said = set()
        for each in (number, *none):
            answer = other.ask(method, f"{PARTIES}/{each}", json=asked)
            headers = dict(answer.headers)
            headers.pop("x-request-id")
            said.add((answer.status_code, answer.content, str(headers)))
        ((status, body, _),) = said
        assert (status, json.loads(body)) == (404, NOT_FOUND)
        # nor does a bad form tell one from another
        bad = {"name": "", "zone": "", "starts": "", "ends": ""}
        assert other.ask(method, path, json=bad).status_code == 404
    assert query_scalar(migrated_db, ROW.format("of Anna")) == before
    assert names(other) == [("of Boris", "upcoming")]
    assert names(owner) == [("of Anna", "upcoming")]  # the pair: it is there
    assert owner.ask("GET", path).status_code == 200
    # nor has their own party another address
    for each in none:
        assert owner.ask("GET", f"{PARTIES}/{each}").status_code == 404, each


def test_nobody_signed_in_has_no_party(owner: Browser, migrated_db: str) -> None:
    path = make(owner)
    stranger = Browser(owner.client)
    for method, where in (
        ("GET", PARTIES),
        ("POST", PARTIES),
        ("GET", path),
        ("PUT", path),
        ("DELETE", path),
        ("GET", f"{PARTIES}/x"),
    ):
        assert stranger.ask(method, where, json=form()).status_code == 401
    assert query_scalar(migrated_db, COUNT) == 1


# -- what cannot be taken ----------------------------------------------------------


def spring(today: date) -> date:
    """The next day after ``today`` when Berlin has no hour from two to three: the last
    Sunday of March. It may be 371 days ahead, and that is no matter: whether there is
    such an hour is asked before whether it is too far (``app/parties/plan.py``)."""
    for year in (today.year, today.year + 1):
        last = date(year, 3, 31)
        day = last - timedelta(days=last.isoweekday() % 7)
        if day > today:
            return day
    raise AssertionError(today)


SPRING = spring(datetime.now(UTC).date())

LIMITS: dict[str, tuple[dict[str, object], dict[str, str]]] = {
    "no name": ({"name": " "}, {"name": "empty"}),
    "a long name": ({"name": "a" * 81}, {"name": "too_long"}),
    "no zone": ({"zone": "Mars/Olympus"}, {"zone": "unknown"}),
    "no start": ({"starts": ""}, {"starts": "not_a_time"}),
    "no end": ({"ends": ""}, {"ends": "not_a_time"}),
    "an hour that is skipped": (
        {
            "zone": "Europe/Berlin",
            "starts": f"{SPRING}T02:30",
            "ends": f"{SPRING}T08:00",
        },
        {"starts": "no_such_hour"},
    ),
    "too far": (
        {"starts": hours(24 * 366 + 2), "ends": hours(24 * 366 + 5)},
        {"starts": "too_far"},
    ),
    "the end first": ({"starts": hours(9), "ends": hours(8)}, {"ends": "before_start"}),
    "too short": ({"starts": hours(9), "ends": hours(9.5)}, {"ends": "too_short"}),
    "too long": ({"starts": hours(5), "ends": hours(30)}, {"ends": "too_long"}),
    "over already": ({"starts": hours(-9), "ends": hours(-5)}, {"ends": "past"}),
    "all at once": (
        {"name": "", "starts": "x", "ends": "y"},
        {"name": "empty", "starts": "not_a_time", "ends": "not_a_time"},
    ),
}


def test_probe_MX_6_every_limit_names_its_field(
    owner: Browser, migrated_db: str
) -> None:
    """To make and to change: the field and the word of its fault, no value of what
    was entered, and nothing written."""
    path = make(owner, name="kept")
    before = query_scalar(migrated_db, ROW.format("kept"))
    for name, (wrong, fields) in LIMITS.items():
        for method, where in (("POST", PARTIES), ("PUT", path)):
            assert faults(owner.ask(method, where, json=form(**wrong))) == fields, name
    assert query_scalar(migrated_db, COUNT) == 1
    assert query_scalar(migrated_db, ROW.format("kept")) == before


def test_the_day_of_the_skipped_hour_is_always_ahead() -> None:
    """Of any day: written out are the last of a year, the first, a leap day, the day
    itself and the one before it, and the longest wait."""
    known = {
        "2026-12-31": "2027-03-28",
        "2027-01-01": "2027-03-28",
        "2027-03-27": "2027-03-28",
        "2027-03-28": "2028-03-26",
        "2028-02-29": "2028-03-26",
        "2029-03-25": "2030-03-31",
    }
    found = {each: str(spring(date.fromisoformat(each))) for each in known}
    assert found == known
    berlin = ZoneInfo("Europe/Berlin")
    for each in {*known.values(), str(SPRING)}:
        assert moment(f"{each}T02:30", berlin) is Fault.NO_SUCH_HOUR


def test_a_request_of_no_form_has_no_fields(owner: Browser, migrated_db: str) -> None:
    """The fault of the page and not of the person: the refusal as it was."""
    for key in ("name", "zone", "starts", "ends", "attempt"):
        without = form()
        del without[key]
        for asked in (without, form(**{key: None}), form(**{key: 7})):
            answer = owner.ask("POST", PARTIES, json=asked)
            message = f"The request does not match the API: body.{key}"
            error = {"error": {"class": "invalid", "message": message}}
            assert (answer.status_code, answer.json()) == (422, error)
    assert query_scalar(migrated_db, COUNT) == 0


def test_the_database_holds_the_limits_it_can(owner: Browser, migrated_db: str) -> None:
    """Whoever writes past the code is refused by the table."""
    make(owner)
    write = "UPDATE parties SET {}"
    for wrong in (
        "name = ''",
        "name = repeat('a', 81)",
        "ends_at = starts_at",
        "ends_at = starts_at + interval '59 minutes'",
        "ends_at = starts_at + interval '24 hours 1 minute'",
        "zone = NULL",
    ):
        with pytest.raises(Exception, match=r"sqlstate 235(02|14)"):
            execute(migrated_db, write.format(wrong))
    execute(
        migrated_db,
        write.format("name = repeat('ы', 80)"),
        write.format("ends_at = starts_at + interval '24 hours'"),
    )


def test_twenty_that_are_not_over(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    paths = [make(owner, name=f"n{number}") for number in range(20)]
    refused = owner.ask("POST", PARTIES, json=form())
    many = {"class": "conflict", "message": "Too many parties that are not over"}
    assert (refused.status_code, refused.json()) == (409, {"error": many})
    assert owner.ask("PUT", paths[0], json=form(ends=hours(11))).status_code == 200
    make(other)  # another's do not count
    execute(migrated_db, ENDED.format("0", "n5"))
    make(owner)  # nor does one that is over
    assert owner.ask("POST", PARTIES, json=form()).status_code == 409
    assert owner.ask("DELETE", paths[7]).status_code == 204
    make(owner)


# -- the same press again ----------------------------------------------------------


def test_the_same_attempt_makes_one_party(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    """Its answer was lost: the party it made is the answer, though the form has
    become wrong meanwhile. Another's attempt by the same name is their own."""
    asked = form()
    made = owner.ask("POST", PARTIES, json=asked)
    again = owner.ask("POST", PARTIES, json={**asked, "name": ""})
    assert (made.status_code, again.status_code) == (201, 200)
    assert made.json() == again.json()
    theirs = other.ask("POST", PARTIES, json=asked)
    assert theirs.status_code == 201
    assert theirs.json()["id"] != made.json()["id"]
    assert query_scalar(migrated_db, COUNT) == 2
    # deleted: the attempt is free
    owner.ask("DELETE", f"{PARTIES}/{made.json()['id']}")
    assert owner.ask("POST", PARTIES, json=asked).status_code == 201


def test_the_same_attempt_is_the_party_even_at_the_limit(owner: Browser) -> None:
    asked = form()
    assert owner.ask("POST", PARTIES, json=asked).status_code == 201
    for _ in range(19):
        make(owner)
    assert owner.ask("POST", PARTIES, json=asked).status_code == 200


# -- the log -------------------------------------------------------------------------


def test_the_name_of_a_party_is_in_no_line(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double, tmp_path: Path
) -> None:
    """Taken, refused, and refused by the database: the server's own log has none."""
    log = tmp_path / "log"
    with server(log, migrated_db, redis_url, comms) as url:
        state = httpx.get(url + START).cookies[ATTEMPT]
        entered = httpx.get(
            f"{url}{RETURN}?code=7.Anna&state={state}",
            headers={"Cookie": f"{ATTEMPT}={state}"},
        )
        mine = {
            "Origin": FRONTEND,
            "Cookie": f"{SESSION}={entered.cookies[SESSION]}",
        }
        codes = []
        for asked in (form(name=NAME), form(name=NAME * 9), form(name=NAME)):
            answer = httpx.post(url + PARTIES, json=asked, headers=mine)
            codes.append(answer.status_code)
            if answer.status_code != 201:
                assert NAME not in answer.text
            elif answer.json()["name"] == NAME:
                check = f"CONSTRAINT nobody CHECK (name <> '{NAME}') NOT VALID"
                execute(migrated_db, f"ALTER TABLE parties ADD {check}")
    assert codes == [201, 422, 500]
    written = log.read_text(encoding="utf-8")
    assert NAME not in written
    assert "constraint_name nobody" in written
