"""The offers of the guests on the page of the host: what is seen, the word on each, and
whether they are taken at all."""

from collections.abc import Iterator
from uuid import uuid4

import pytest

from tests.comms_double import Double
from tests.conftest import BOT, execute, query_scalar
from tests.hall import code_of, read, told
from tests.inbound_double import Bot, inbound_double
from tests.music import rows
from tests.parties import NOT_FOUND, make
from tests.signin import Browser, browser, client, comms, other, owner

__all__ = ["browser", "client", "comms", "other", "owner"]

ANNA = 7000000001


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


def offered(database: str, bot: Bot, mine: str, *titles: str) -> None:
    bot.start(ANNA, code_of(database, mine.rpartition("/")[2]), name="Anna")
    for title in titles:
        bot.file(ANNA, title=title, name="Anna")
    read(database, bot)


def test_the_host_sees_what_waits_and_decides(
    migrated_db: str, bot: Bot, owner: Browser
) -> None:
    mine = make(owner)
    offered(migrated_db, bot, mine, "One", "Two")
    seen = owner.ask("GET", f"{mine}/offers").json()
    one, two = seen.pop("offers")
    assert seen == {
        "takes": True,
        "bot": "on",
        "link": f"{BOT}?start=host",
        "most": 200,
    }
    number = one.pop("id")
    assert one == {
        "title": "One",
        "artist": "Band",
        "seconds": 100,
        "guest": "Anna",
        "coming": False,
        "why": None,
    }
    taken = owner.ask("POST", f"{mine}/offers/{number}", json={"yes": True}).json()
    assert taken["word"] == "done"
    assert [each["coming"] for each in taken["offers"]["offers"]] == [True, False]
    again = owner.ask("POST", f"{mine}/offers/{number}", json={"yes": False}).json()
    assert again["word"] == "passed"
    no = owner.ask("POST", f"{mine}/offers/{two['id']}", json={"yes": False}).json()
    assert (no["word"], len(no["offers"]["offers"])) == ("done", 1)
    assert told(migrated_db)[-1] == "offer.declined"


def test_a_yes_that_comes_to_nothing_says_why(
    migrated_db: str, bot: Bot, owner: Browser
) -> None:
    mine = make(owner)
    offered(migrated_db, bot, mine, "One")
    execute(migrated_db, rows(mine.rpartition("/")[2], 200))
    number = query_scalar(migrated_db, "SELECT id::text FROM offers")
    said = owner.ask("POST", f"{mine}/offers/{number}", json={"yes": True}).json()
    assert said["word"] == "too_many"
    (offer,) = said["offers"]["offers"]
    assert (offer["coming"], offer["why"]) == (False, "too_many")


def test_probe_MX_16_another_host_sees_and_decides_nothing(
    migrated_db: str, bot: Bot, owner: Browser, other: Browser
) -> None:
    mine, theirs = make(owner), make(other)
    offered(migrated_db, bot, mine, "One")
    number = query_scalar(migrated_db, "SELECT id::text FROM offers")
    for method, path, form in (
        ("GET", f"{mine}/offers", None),
        ("PUT", f"{mine}/offers", {"takes": False}),
        ("POST", f"{mine}/offers/{number}", {"yes": True}),
        ("POST", f"{theirs}/offers/{number}", {"yes": True}),
        ("POST", f"{theirs}/offers/{uuid4()}", {"yes": True}),
    ):
        refused = other.ask(method, path, json=form)
        assert refused.status_code == 404, path
        assert refused.json() == NOT_FOUND
    assert other.ask("GET", f"{theirs}/offers").json()["offers"] == []
    assert query_scalar(migrated_db, "SELECT status FROM offers") == "waiting"
    takes = "SELECT bool_and(takes_offers) FROM parties"
    assert query_scalar(migrated_db, takes) is True


def test_no_more_tracks_and_again(migrated_db: str, bot: Bot, owner: Browser) -> None:
    """What waits is decided as before; a new one has a clear answer."""
    mine = make(owner)
    offered(migrated_db, bot, mine, "One")
    told(migrated_db)
    shut = owner.ask("PUT", f"{mine}/offers", json={"takes": False}).json()
    assert (shut["takes"], len(shut["offers"])) == (False, 1)
    bot.file(ANNA, title="Two")
    read(migrated_db, bot)
    assert told(migrated_db) == ["offer.closed"]
    number = shut["offers"][0]["id"]
    said = owner.ask("POST", f"{mine}/offers/{number}", json={"yes": False}).json()
    assert said["word"] == "done"
    told(migrated_db)
    assert owner.ask("PUT", f"{mine}/offers", json={"takes": True}).json()["takes"]
    bot.file(ANNA, title="Two")
    read(migrated_db, bot)
    assert told(migrated_db) == ["offer.taken_early"]


def test_a_party_that_is_over(migrated_db: str, bot: Bot, owner: Browser) -> None:
    mine = make(owner)
    offered(migrated_db, bot, mine, "One")
    number = query_scalar(migrated_db, "SELECT id::text FROM offers")
    execute(
        migrated_db,
        "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours'",
    )
    for method, path, form in (
        ("PUT", f"{mine}/offers", {"takes": False}),
        ("POST", f"{mine}/offers/{number}", {"yes": True}),
    ):
        refused = owner.ask(method, path, json=form)
        assert refused.json()["error"]["class"] == "conflict"
    assert query_scalar(migrated_db, "SELECT status FROM offers") == "waiting"


@pytest.mark.parametrize(
    ("access", "lost", "bot_is"),
    [("true", "false", "on"), ("false", "false", "off"), ("true", "true", "lost")],
)
def test_may_the_bot_write(
    migrated_db: str, owner: Browser, access: str, lost: str, bot_is: str
) -> None:
    mine = make(owner)
    execute(migrated_db, f"UPDATE users SET bot_access = {access}, bot_lost = {lost}")  # noqa: S608
    assert owner.ask("GET", f"{mine}/offers").json()["bot"] == bot_is


def test_who_wrote_as_a_guest_may_be_written_to_as_a_host(
    migrated_db: str, bot: Bot, browser: Browser, comms: Double
) -> None:
    """The sign-in did not give the right: the chat is there all the same, and comms is
    told of the host. The next sign-in finds a bot that was blocked, and with no right
    given anew it is as it was."""
    comms.bot_access = False
    assert browser.sign_in("9.Vera") == "in"
    known = "SELECT count(*) FROM letters WHERE data->>'active' = 'true'"
    assert query_scalar(migrated_db, known) == 0
    bot.start(7, None)
    read(migrated_db, bot)
    execute(migrated_db, "DELETE FROM letters")
    assert browser.sign_in("7.Anna") == "in"
    anna = (
        "SELECT concat_ws(' ', bot_access, bot_lost) FROM users WHERE telegram_id = 7"
    )
    assert query_scalar(migrated_db, anna) == "t f"
    host = "SELECT id::text FROM users WHERE telegram_id = 7"
    assert query_scalar(
        migrated_db, "SELECT data->>'recipient_id' FROM letters"
    ) == query_scalar(migrated_db, host)
    execute(migrated_db, "UPDATE users SET bot_lost = true")
    assert browser.sign_in("7.Anna") == "in"
    assert query_scalar(migrated_db, anna) == "t t"
    comms.bot_access = True
    assert browser.sign_in("7.Anna") == "in"
    assert query_scalar(migrated_db, anna) == "t f"
