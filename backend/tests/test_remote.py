"""The remote of a party: its commands, each done once, and who may give them."""

import asyncio
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient
from redis import Redis

from app.main import create_app
from app.queue.order import Answer, Started
from app.remote import router as remote
from app.remote.rehearsal import SCENE_S
from app.remote.screen import Screen
from app.screens.stream import Midnight
from app.worker.__main__ import Own
from tests.comms_double import Double as Comms
from tests.conftest import (
    alembic_config,
    client_for,
    execute,
    query_scalar,
    settings_for,
)
from tests.evening import KEPT, evening, good, see, tell
from tests.failing import inner_app
from tests.parties import NOT_FOUND, PARTIES, faults, form, make
from tests.signin import Browser, browser, comms, other, owner
from tests.test_party_races import make as make_on
from tests.test_party_races import sign_in
from tests.test_signin_races import pages
from tests.working import PARTY, PERSON

__all__ = ["browser", "comms", "other", "owner"]

OVER = (
    "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours' "
    "WHERE id = '{}'"
)
VERSION = "SELECT version FROM parties WHERE id = '{}'"
WORN = "SELECT look || ' ' || light FROM parties WHERE id = '{}'"
COMMANDS = {
    "skip": ("POST", {"play": str(uuid4())}),
    "shuffle": ("POST", {"mix": 0}),
    "look": ("PUT", {"look": "neon"}),
    "rehearse": ("POST", {"id": str(uuid4())}),
}


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, comms=comms.url)
    return lambda: create_app(settings)


@pytest.fixture
def client(app: Callable[[], object]) -> Iterator[TestClient]:
    yield from client_for(app())  # type: ignore[arg-type]


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """What the screen is, as the remote is told of it: the test says."""
    said: dict[str, object] = {"is": Screen.ON, "midnight": None}
    monkeypatch.setattr(remote, "screen_of", lambda *args: said["is"])
    monkeypatch.setattr(remote, "midnight_of", lambda *args: said["midnight"])
    return said


def number(party: str) -> str:
    return party.rpartition("/")[2]


def seen(who: Browser, party: str) -> dict[str, object]:
    answer = who.ask("GET", f"{party}/remote")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert isinstance(found, dict)
    return found


def give(
    who: Browser, party: str, name: str, **said: object
) -> tuple[str, dict[str, object]]:
    method = COMMANDS[name][0]
    answer = who.ask(method, f"{party}/remote/{name}", json=said)
    assert answer.status_code == 200, answer.text
    assert set(answer.json()) == {"word", "remote"}
    return answer.json()["word"], answer.json()["remote"]


def begins(database: str, party: str) -> UUID:
    """The nearest track begins to sound; the number of its playing."""

    async def begin(own: Own) -> UUID:
        first = (await see(own, number(party))).next[0]
        assert await tell(own, number(party), Started(first.play)) is Answer.DONE
        return first.play

    return evening(database, begin)


# -- what is seen ------------------------------------------------------------------


def test_the_remote_of_a_new_party(owner: Browser, screen: dict[str, object]) -> None:
    screen["is"] = Screen.NONE
    assert seen(owner, make(owner)) == {
        "screen": "none",
        "playing": None,
        "skipping": False,
        "next": [],
        "mix": 0,
        "look": "new-year",
        "light": "show",
        "rehearsal": None,
        "midnight": False,
        "midnight_on": None,
        "scene": False,
        "mc": {
            "edge": "usual",
            "pace": "usual",
            "model": True,
            "shown": 0,
            "most": 600,
        },
    }


def test_what_sounds_and_the_three_after_it(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    party = make(owner)
    made = good(migrated_db, number(party), 5)
    assert len(seen(owner, party)["next"]) == 3  # type: ignore[arg-type]
    play = begins(migrated_db, party)
    now = seen(owner, party)
    assert now["playing"] == {
        "play": str(play),
        "track": (track := now["playing"]["track"]),  # type: ignore[index]
        "title": f"t {track}",
        "artist": "a",
        "second": 0,
        "ago": None,
    }
    assert track in made
    assert track not in [each["track"] for each in now["next"]]  # type: ignore[attr-defined]
    # the screen counts from the beginning of the file, the sound of it begins at 1.5
    core = inner_app(owner.client.app).state.core
    execute(migrated_db, "UPDATE playing SET second = 63")
    core.crowd.spoke(UUID(number(party)))
    said = core.crowd.clock()
    core.crowd.clock = lambda: said + 2
    playing = seen(owner, party)["playing"]
    assert playing["second"] == 61.5  # type: ignore[index]
    assert playing["ago"] == pytest.approx(2, abs=0.1)  # type: ignore[index]
    # another party's screen is another's
    second = make(owner)
    good(migrated_db, number(second))
    begins(migrated_db, second)
    assert seen(owner, second)["playing"]["ago"] is None  # type: ignore[index]


# -- the commands ------------------------------------------------------------------


def test_probe_MX_12_a_command_is_done_once(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    """Each twice, then late: after it the second changes nothing, to the byte."""
    party = make(owner)
    good(migrated_db, number(party), 6)
    play = begins(migrated_db, party)
    press = str(uuid4())
    said: dict[str, dict[str, object]] = {
        "skip": {"play": str(play)},
        "shuffle": {"mix": 0},
        "look": {"look": "golden", "light": "off"},
        "rehearse": {"id": press},
    }
    for name, given in said.items():
        word, after = give(owner, party, name, **given)
        assert word == "done", name
        kept = query_scalar(migrated_db, KEPT)
        assert give(owner, party, name, **given) == ("passed", after), name
        assert query_scalar(migrated_db, KEPT) == kept, name
    assert seen(owner, party)["skipping"] is True
    later = begins(migrated_db, party)
    kept = query_scalar(migrated_db, KEPT)
    for name, given in said.items():  # an old tab, an hour later
        assert give(owner, party, name, **given)[0] == "passed", name
    assert query_scalar(migrated_db, KEPT) == kept
    assert seen(owner, party)["skipping"] is False
    assert give(owner, party, "skip", play=str(later))[0] == "done"


def test_the_commands_of_two_tabs_at_once(
    app: Callable[[], object], migrated_db: str, screen: dict[str, object]
) -> None:
    async def run() -> None:
        async with pages(app(), 2) as made:
            for page in made:
                await sign_in(page)
            for at in range(12):
                party = await make_on(made[0])
                await asyncio.to_thread(good, migrated_db, number(party), 5)
                play = await asyncio.to_thread(begins, migrated_db, party)
                said = [
                    ("POST", "skip", {"play": str(play)}, {"play": str(play)}),
                    ("POST", "shuffle", {"mix": 0}, {"mix": 0}),
                    ("POST", "rehearse", *({"id": str(uuid4())} for _ in range(2))),
                ]
                for method, name, *bodies in said:
                    assert isinstance(method, str)
                    answers = await asyncio.gather(
                        *(
                            page.request(method, f"{party}/remote/{name}", json=body)
                            for page, body in zip(made, bodies, strict=True)
                        )
                    )
                    words = sorted(each.json()["word"] for each in answers)
                    assert words == ["done", "passed"], (at, name)
                before = await asyncio.to_thread(
                    query_scalar, migrated_db, VERSION.format(number(party))
                )
                await asyncio.gather(  # a look and a light do not undo each other
                    made[0].put(f"{party}/remote/look", json={"look": "neon"}),
                    made[1].put(f"{party}/remote/look", json={"light": "colours"}),
                )
                now = (await made[0].get(f"{party}/remote")).json()
                assert (now["look"], now["light"]) == ("neon", "colours")
                after = await asyncio.to_thread(
                    query_scalar, migrated_db, VERSION.format(number(party))
                )
                assert isinstance(before, int)
                assert after == before + 2

    asyncio.run(run())


def test_a_command_and_a_removal_of_the_party(
    app: Callable[[], object], migrated_db: str, screen: dict[str, object]
) -> None:
    async def run() -> None:
        async with pages(app(), 2) as made:
            for page in made:
                await sign_in(page)
            for at in range(20):
                party = await make_on(made[0])
                name = list(COMMANDS)[at % 4]
                method, body = COMMANDS[name]
                told, gone = await asyncio.gather(
                    made[0].request(method, f"{party}/remote/{name}", json=body),
                    made[1].delete(party),
                )
                assert told.status_code in (200, 404)
                assert gone.status_code == 204
                assert (await made[0].get(f"{party}/remote")).status_code == 404

    asyncio.run(run())


def test_probe_MX_12_an_empty_party_and_one_track(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    """Nothing to leave, nothing to mix, each in its word; one track goes on from its
    beginning; one removed while it sounds has nothing after it. When all were heard,
    they are mixed all the same."""
    party = make(owner)
    assert give(owner, party, "skip", play=str(uuid4()))[0] == "passed"
    assert give(owner, party, "shuffle", mix=0)[0] == "nothing_to_mix"
    (track,) = good(migrated_db, number(party))
    play = begins(migrated_db, party)
    now = seen(owner, party)
    assert [each["track"] for each in now["next"]] == [track]  # type: ignore[attr-defined]
    assert give(owner, party, "shuffle", mix=0)[0] == "nothing_to_mix"
    assert give(owner, party, "skip", play=str(play))[0] == "done"
    play = begins(migrated_db, party)
    assert owner.ask("DELETE", f"{party}/tracks/{track}").status_code == 204
    word, now = give(owner, party, "skip", play=str(play))
    assert (word, now["skipping"], now["next"]) == ("nothing_next", False, [])
    good(migrated_db, number(party), 5)
    for _ in range(5):
        begins(migrated_db, party)
    word, now = give(owner, party, "shuffle", mix=0)
    assert (word, now["mix"]) == ("done", 1)


def test_probe_MX_12_an_unknown_name_is_refused(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    """Of a look, of a light, of either beside a good one: named, nothing changed."""
    party = make(owner)
    give(owner, party, "look", look="plain", light="colours")
    kept = query_scalar(migrated_db, KEPT)
    unknown = "unknown"
    for said, wrong in (
        ({"look": "toString"}, {"look": unknown}),
        ({"look": "winter"}, {"look": unknown}),
        ({"look": ""}, {"look": unknown}),
        ({"light": "Show"}, {"light": unknown}),
        ({"look": "neon", "light": "x"}, {"light": unknown}),
        ({"look": "x", "light": "x"}, {"look": unknown, "light": unknown}),
    ):
        answer = owner.ask("PUT", f"{party}/remote/look", json=said)
        assert faults(answer) == wrong
    assert query_scalar(migrated_db, KEPT) == kept
    assert give(owner, party, "look")[0] == "passed"  # nothing asked, nothing done


def test_the_look_is_told_by_the_version(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    """The stream of the screen knows by it that there is something new."""
    party = make(owner)
    versions = [query_scalar(migrated_db, VERSION.format(number(party)))]
    for said in ({"look": "neon"}, {"light": "off"}, {"light": "off"}):
        give(owner, party, "look", **said)
        versions.append(query_scalar(migrated_db, VERSION.format(number(party))))
    assert versions == [0, 1, 2, 2]


def test_probe_MX_12_the_look_is_kept(
    app: Callable[[], object],
    migrated_db: str,
    clean_redis: Redis,
    screen: dict[str, object],
) -> None:
    """By an application started anew, and by a party held once more. A press of the
    rehearsal is not: an old scene does not begin after a restart."""
    party = ""
    for turn in range(2):
        for client in client_for(app()):  # type: ignore[arg-type]
            owner = Browser(client)
            assert owner.sign_in("7.Anna") == "in"
            if turn == 0:
                party = make(owner)
                give(owner, party, "look", look="golden", light="off")
                give(owner, party, "rehearse", id=str(uuid4()))
                assert seen(owner, party)["rehearsal"] == "waiting"
                continue
            now = seen(owner, party)
            assert (now["look"], now["light"]) == ("golden", "off")
            assert now["rehearsal"] is None
            execute(migrated_db, OVER.format(number(party)))
            assert owner.ask("PUT", party, json=form()).status_code == 200
            assert query_scalar(migrated_db, WORN.format(number(party))) == "golden off"


# -- the screen --------------------------------------------------------------------


def test_the_screen_is_known_by_its_stream(owner: Browser, migrated_db: str) -> None:
    """And not by its words: in a rehearsal it says none for as long as the scene is
    on, and is connected. A stream whose stage another has taken is only an open one."""
    party = make(owner)
    good(migrated_db, number(party), 2)
    begins(migrated_db, party)
    mine = UUID(number(party))
    execute(migrated_db, "UPDATE parties SET stage = 3")
    core = inner_app(owner.client.app).state.core
    crowd, since = core.crowd, core.crowd.clock()
    crowd.clock = lambda: since
    assert seen(owner, party)["screen"] == "none"
    looks = crowd.come(mine, uuid4())
    assert crowd.come(mine, uuid4(), 2) is not None
    assert seen(owner, party)["screen"] == "open"
    plays = crowd.come(mine, uuid4(), 3)
    crowd.spoke(mine)
    assert give(owner, party, "rehearse", id=str(uuid4()))[0] == "done"
    assert core.rehearsals.take(mine) is not None
    for silent in (0.0, 16.0, SCENE_S, 3000.0):
        crowd.clock = lambda silent=silent: since + silent
        now = seen(owner, party)
        assert (now["screen"], now["rehearsal"]) == ("on", "on"), silent
        assert now["scene"] is True
    crowd.leave(plays)
    assert seen(owner, party)["screen"] == "open"
    crowd.leave(looks)


# -- the rehearsal -----------------------------------------------------------------


@pytest.mark.parametrize("state", [Screen.NONE, Screen.OPEN])
def test_no_rehearsal_without_a_screen_that_plays(
    state: Screen, owner: Browser, screen: dict[str, object]
) -> None:
    """And it is not kept for one that comes later."""
    screen["is"] = state
    party = make(owner)
    word, now = give(owner, party, "rehearse", id=str(uuid4()))
    assert (word, now["rehearsal"], now["screen"]) == ("no_screen", None, state.value)


@pytest.mark.parametrize(
    ("ahead", "word"),
    [
        (timedelta(minutes=5, seconds=20), "done"),
        (timedelta(minutes=4, seconds=50), "midnight"),
        (timedelta(0), "midnight"),
        (-timedelta(minutes=1, seconds=50), "midnight"),
        (-timedelta(minutes=2, seconds=1), "done"),
        (None, "done"),
    ],
)
def test_near_the_true_midnight_nothing_is_rehearsed(
    ahead: timedelta | None, word: str, owner: Browser, screen: dict[str, object]
) -> None:
    """From five minutes before it to two after; a party with no midnight has none."""
    at = None if ahead is None else datetime.now(UTC) + ahead
    screen["midnight"] = None if at is None else Midnight(at, 2027)
    party = make(owner)
    assert seen(owner, party)["midnight"] is (word == "midnight")
    said, now = give(owner, party, "rehearse", id=str(uuid4()))
    assert said == word
    assert now["rehearsal"] == ("waiting" if word == "done" else None)


@pytest.mark.parametrize(
    ("ahead", "scene"),
    [(16, False), (14, True), (0, True), (-74, True), (-76, False), (None, False)],
)
def test_what_is_asked_waits_for_the_end_of_the_scene(
    owner: Browser,
    migrated_db: str,
    screen: dict[str, object],
    ahead: int | None,
    scene: bool,
) -> None:
    """From 15 seconds before the true midnight to 75 after; with no screen that plays
    there is no scene."""
    party = make(owner)
    good(migrated_db, number(party), 2)
    at = None if ahead is None else datetime.now(UTC) + timedelta(seconds=ahead)
    screen["midnight"] = None if at is None else Midnight(at, 2027)
    assert seen(owner, party)["scene"] is scene
    screen["is"] = Screen.OPEN
    assert seen(owner, party)["scene"] is False


# -- who may -----------------------------------------------------------------------


def _all(who: Browser, party: str) -> list[httpx.Response]:
    asked = [who.ask("GET", f"{party}/remote")]
    for name, (method, body) in COMMANDS.items():
        asked.append(who.ask(method, f"{party}/remote/{name}", json=body))
    return asked


def test_probe_MX_12_a_stranger_has_no_remote(
    owner: Browser, other: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    """Another's party is as one that never was, in every way; and nobody signed in has
    a remote at all."""
    party = make(owner)
    good(migrated_db, number(party), 3)
    kept = query_scalar(migrated_db, KEPT)
    for path in (party, f"{PARTIES}/{uuid4()}", f"{PARTIES}/x"):
        answers = _all(other, path)
        assert [each.status_code for each in answers] == [404] * 5
        assert [each.json() for each in answers] == [NOT_FOUND] * 5
    nobody = Browser(owner.client)
    assert [each.status_code for each in _all(nobody, party)] == [401] * 5
    assert query_scalar(migrated_db, KEPT) == kept
    assert seen(owner, party)["rehearsal"] is None


def test_a_party_that_is_over_takes_no_command(
    owner: Browser, migrated_db: str, screen: dict[str, object]
) -> None:
    party = make(owner)
    good(migrated_db, number(party), 3)
    execute(migrated_db, OVER.format(number(party)))
    kept = query_scalar(migrated_db, KEPT)
    first, *rest = _all(owner, party)
    assert first.status_code == 200
    assert [each.status_code for each in rest] == [409] * 4
    assert query_scalar(migrated_db, KEPT) == kept


def test_a_command_of_no_form_is_refused(owner: Browser) -> None:
    party = make(owner)
    for name, body in (
        ("skip", {"play": "x"}),
        ("skip", {}),
        ("shuffle", {"mix": -1}),
        ("shuffle", {"mix": 2**31}),
        ("rehearse", {"id": 1}),
    ):
        answer = owner.ask("POST", f"{party}/remote/{name}", json=body)
        assert answer.status_code == 422, name


def test_the_step_of_the_looks_keeps_the_parties(clean_db: str) -> None:
    """Down and up again: a party stays, and looks as a new one."""
    command.upgrade(alembic_config(), "head")
    mine = str(uuid4())
    execute(clean_db, PERSON, PARTY.format(mine, "1 hour", "3 hours"))
    execute(clean_db, "UPDATE parties SET look = 'neon', light = 'off'")
    command.downgrade(alembic_config(), "0008")
    assert query_scalar(clean_db, "SELECT count(*) FROM parties") == 1
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, WORN.format(mine)) == "new-year show"
