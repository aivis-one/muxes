"""MX-24: midnight is switched off and on; what is of a party, and how long."""

import asyncio
import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from redis import Redis

from app.main import create_app
from app.remote import midnight, router
from app.remote.screen import Screen
from app.screens import passes, stream
from app.screens.crowd import Crowd
from app.screens.stream import Midnight
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from tests.conftest import client_for, execute, query_scalar, settings_for
from tests.evening import evening, good
from tests.hall import Hall, code_of, in_hall, read, there
from tests.inbound_double import Bot
from tests.parties import PARTIES, hours, later, make
from tests.s3_double import Double
from tests.served import pass_of
from tests.signin import Browser, browser, comms, other, owner
from tests.sounds import mp3
from tests.test_guests import bot, s3
from tests.test_remote import OVER, number, seen
from tests.test_screens import _Core
from tests.working import by_worker, party, track

__all__ = ["bot", "browser", "comms", "other", "owner", "s3"]

NEW_YEAR = "SELECT midnight FROM parties WHERE id = '{}'"
ANNA = 7_000_000_100


@pytest.fixture
def client(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: object
) -> Iterator[TestClient]:
    url = str(comms.url)  # type: ignore[attr-defined]
    yield from client_for(create_app(settings_for(migrated_db, redis_url, comms=url)))


def put(who: Browser, path: str, on: object) -> httpx.Response:
    return who.ask("PUT", f"{path}/midnight", json={"on": on})


def comes_in(monkeypatch: pytest.MonkeyPatch, seconds: float | None) -> None:
    """The New Year begins so far from now, for every party; none, and it has none."""
    at = None if seconds is None else datetime.now(UTC) + timedelta(seconds=seconds)
    found = None if at is None else Midnight(at, 2027)
    for module in (stream, midnight, router):
        monkeypatch.setattr(module, "moment_of", lambda _: found)


# -- the switch --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ahead", "came"),
    [
        (3600, "done"),
        (60, "done"),
        (19, "done"),
        (17.5, "scene"),
        (5, "scene"),
        (-1, "scene"),
        (-74, "scene"),
        (-76, "done"),
        (None, "done"),
    ],
)
def test_probe_MX_24_midnight_is_switched(
    ahead: float | None,
    came: str,
    owner: Browser,
    migrated_db: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An hour before, a minute before, as the digits count, in the scene and after it;
    off, and on again. The scene that is on is played out, so nothing changes in it."""
    path = make(owner)
    kept = NEW_YEAR.format(number(path))
    comes_in(monkeypatch, ahead)
    for on in (False, True):
        execute(
            migrated_db,
            f"UPDATE parties SET midnight = {not on} WHERE id = '{number(path)}'",  # noqa: S608
        )
        now = on if came == "done" else not on
        for _ in range(2):  # said twice, it is one
            answer = put(owner, path, on)
            assert (answer.status_code, answer.json()) == (
                200,
                {"came": came, "on": now},
            )
        assert query_scalar(migrated_db, kept) is now
        # what it is already is no change, in the scene too
        assert put(owner, path, now).json() == {"came": "done", "on": now}
        remote = seen(owner, path)
        assert remote["midnight_on"] is (None if ahead is None else now)
        assert remote["midnight"] is (now and ahead is not None and -120 < ahead < 300)


def test_a_party_with_no_midnight_has_no_scene_and_is_rehearsed(
    owner: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make(owner)
    comes_in(monkeypatch, 60)
    monkeypatch.setattr(router, "screen_of", lambda *_: Screen.ON)
    press = {"id": str(uuid4())}

    def rehearsed() -> object:
        return owner.ask("POST", f"{path}/remote/rehearse", json=press).json()["word"]

    assert rehearsed() == "midnight"
    assert put(owner, path, False).json()["came"] == "done"
    comes_in(monkeypatch, 5)
    assert seen(owner, path)["scene"] is False
    assert rehearsed() == "done"


def test_the_switch_is_the_owners(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    path = make(owner)
    kept = NEW_YEAR.format(number(path))
    for where in (path, f"{PARTIES}/{uuid4()}", f"{PARTIES}/x"):
        assert put(other, where, False).status_code == 404
    assert put(Browser(owner.client), path, False).status_code == 401
    for wrong in (None, "maybe", 5):
        assert put(owner, path, wrong).status_code == 422
    assert query_scalar(migrated_db, kept) is True
    # the form of the party does not know of it, and leaves it as it is
    assert put(owner, path, False).status_code == 200
    view = owner.ask("GET", path).json()
    assert owner.ask("PUT", path, json={**view, "name": "y"}).status_code == 200
    assert query_scalar(migrated_db, kept) is False
    execute(migrated_db, OVER.format(number(path)))
    assert put(owner, path, True).status_code == 409
    assert query_scalar(migrated_db, kept) is False


def test_the_screen_is_told_of_the_switch(migrated_db: str) -> None:
    """The New Year of a party that is to come: there, gone, and there again."""
    mine = party(migrated_db)
    year = datetime.now(UTC).year + 1
    execute(
        migrated_db,
        f"UPDATE parties SET starts_at = '{year - 1}-12-31 20:00Z', "  # noqa: S608
        f"ends_at = '{year}-01-01 02:00Z'",
    )
    good(migrated_db, mine, 1)

    async def run(own: Own) -> None:
        crowd = Crowd()
        listener = crowd.come(UUID(mine), uuid4())
        assert listener is not None
        token = passes.hash_of(await pass_of(own, mine))
        told = stream.tell(_Core(own, crowd), listener, token, None)  # type: ignore[arg-type]
        at = int(datetime(year, 1, 1, tzinfo=UTC).timestamp()) * 1000
        for on in (True, False, True):
            change = f"UPDATE parties SET midnight = {on}"  # noqa: S608
            await asyncio.to_thread(execute, migrated_db, change)
            async with asyncio.timeout(3):
                event = await anext(told)
            shown = json.loads(event.partition("data: ")[2])
            assert shown["midnight"] == ({"at": at, "year": year} if on else None)
        await told.aclose()  # type: ignore[attr-defined]

    evening(migrated_db, run)


# -- the terms ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ago", "guests", "music"),
    [
        ("6 days", True, True),
        ("7 days' - interval '1 minute", True, True),
        ("7 days", False, True),
        ("8 days", False, True),
        ("29 days", False, True),
        ("30 days' - interval '1 minute", False, True),
        ("30 days", False, False),
        ("31 days", False, False),
    ],
)
def test_probe_MX_24_the_days_of_a_party(
    ago: str,
    guests: bool,
    music: bool,
    owner: Browser,
    migrated_db: str,
    bot: Bot,
    s3: Double,
) -> None:
    """What is whole, what is gone, what the host sees, and whether the party may be
    held once more; tidied up twice, for the second time finds nothing."""
    path = make(owner)
    mine = number(path)
    execute(
        migrated_db,
        f"UPDATE parties SET starts_at = now() - interval '1 hour', "  # noqa: S608
        f"ends_at = now() + interval '1 hour' WHERE id = '{mine}'",
    )
    track(migrated_db, s3, mine, b"x")
    bot.start(ANNA, code_of(migrated_db, mine))
    bot.file(ANNA, mp3("a"))
    read(migrated_db, bot)
    assert there(migrated_db) == f"{ANNA}:{mine}:waiting"
    ends = f"now() - (interval '{ago}')"
    execute(
        migrated_db,
        f"UPDATE parties SET starts_at = {ends} - interval '2 hours', "  # noqa: S608
        f"ends_at = {ends} WHERE id = '{mine}'",
        "UPDATE guests SET seen_at = now() - interval '25 hours'",
    )
    for _ in range(2):
        in_hall(migrated_db, bot, Hall.tidy, s3)
        assert by_worker(migrated_db, s3.url, tidy)
        for what, stays in (("guests", guests), ("offers", guests), ("tracks", music)):
            count = query_scalar(migrated_db, f"SELECT count(*) FROM {what}")  # noqa: S608
            assert (what, count) == (what, int(stays))
        assert bool(s3.there) is music

    view = owner.ask("GET", path).json()
    assert view["state"] == ("ended" if music else "closed")
    screens = owner.ask("POST", f"{path}/screens")
    assert screens.status_code == (201 if music else 409)
    ends = hours(24 * 30)
    ahead = {"starts": later(ends, hours=-6), "ends": ends}
    again = owner.ask("PUT", path, json={**view, **ahead})
    assert again.status_code == (200 if music else 409)
    if music:
        # and its music is kept from the new end
        assert again.json()["kept"] == later(ends, days=30)
        assert owner.ask("GET", f"{path}/tracks").json()["tracks"]


def test_a_party_held_once_more_on_its_twentieth_day_has_new_guests(
    owner: Browser, migrated_db: str, bot: Bot, s3: Double
) -> None:
    path = make(owner)
    mine = number(path)
    move: Callable[[str, str], None] = lambda starts, ends: execute(  # noqa: E731
        migrated_db,
        f"UPDATE parties SET starts_at = now() {starts}, "  # noqa: S608
        f"ends_at = now() {ends} WHERE id = '{mine}'",
    )
    code = code_of(migrated_db, mine)
    for _ in range(2):  # the second time is on the twentieth day after the first
        move("- interval '1 hour'", "+ interval '1 hour'")
        bot.start(ANNA, code)
        bot.file(ANNA, mp3(str(uuid4())))
        read(migrated_db, bot)
        assert there(migrated_db) == f"{ANNA}:{mine}:waiting"
        move("- interval '20 days 2 hours'", "- interval '20 days'")
        execute(migrated_db, "UPDATE guests SET seen_at = now() - interval '25 hours'")
        in_hall(migrated_db, bot, Hall.tidy, s3)
        assert there(migrated_db) == ""
        assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 0


def test_a_guest_of_two_parties_goes_with_the_last_of_them(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Changed by MX-16: what waited at a party that is over waits no more (``failed``);
    the guest and the offer are kept as long as before."""
    old, young = party(migrated_db, "-1 hour"), party(migrated_db, "-1 hour")
    for mine in (old, young):
        bot.start(ANNA, code_of(migrated_db, mine))
        bot.file(ANNA, mp3(mine))
        read(migrated_db, bot)
    for mine, days in ((old, 8), (young, 6)):
        execute(
            migrated_db,
            f"UPDATE parties SET starts_at = now() - interval '{days} days 2 hours', "  # noqa: S608
            f"ends_at = now() - interval '{days} days' WHERE id = '{mine}'",
        )
    execute(migrated_db, "UPDATE guests SET seen_at = now() - interval '25 hours'")
    in_hall(migrated_db, bot, Hall.tidy, s3)
    assert there(migrated_db) == f"{ANNA}:{young}:failed"
    execute(
        migrated_db,
        f"UPDATE parties SET starts_at = starts_at - interval '1 day', "  # noqa: S608
        f"ends_at = ends_at - interval '1 day' WHERE id = '{young}'",
    )
    in_hall(migrated_db, bot, Hall.tidy, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 0


# -- the revision ------------------------------------------------------------------


def test_a_party_there_was_has_its_midnight(migrated_db: str) -> None:
    party(migrated_db)
    assert query_scalar(migrated_db, "SELECT midnight FROM parties") is True
