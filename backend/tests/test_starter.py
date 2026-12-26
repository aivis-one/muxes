"""The starter set in the parties: the button, the places, the removal, the owner, and
what the administrator is told."""

import asyncio
import hashlib
from collections.abc import Callable, Collection, Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import make_engine, make_sessions
from app.main import create_app
from app.music.models import Track
from app.music.places import FILE_LARGEST, SET, file_of
from app.parties.locks import Held, hold_set, share_set
from app.queue import store
from app.queue.order import Answer, Failed, Started, Why
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from tests.comms_double import Double as Comms
from tests.conftest import (
    alembic_config,
    client_for,
    execute,
    query_scalar,
    settings_for,
)
from tests.evening import ASTRAY, evening, good, kept, playing, see, tell
from tests.music import LEFT, TRACKS, place, rows, send, titles, wrong
from tests.parties import NOT_FOUND, PARTIES, make
from tests.s3_double import Double, s3_double
from tests.signin import Browser, browser, comms, other, owner
from tests.starters import (
    CURRENT,
    SAID,
    by_hand,
    entry,
    keep,
    names_of,
    package,
    sound,
    write,
)
from tests.test_music import OVER
from tests.test_party_races import make as make_on
from tests.test_party_races import sign_in
from tests.test_signin_races import pages
from tests.working import PARTY, by_worker

__all__ = ["browser", "comms", "other", "owner"]

NEW = [f"new {at:02}" for at in range(40)]


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        double.looks = True
        yield double


@pytest.fixture
def client(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Iterator[TestClient]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    yield from client_for(create_app(settings))


def press(who: Browser, party: str) -> tuple[int, int]:
    answer = who.ask("POST", f"{party}/starter")
    assert answer.status_code == 200, answer.text
    assert set(answer.json()) == {"added", "lacked"}
    return answer.json()["added"], answer.json()["lacked"]


def more(who: Browser, party: str) -> object:
    return who.ask("GET", f"{party}/tracks").json()["starter"]


# -- the button --------------------------------------------------------------------


def test_the_set_is_in_the_party_and_ready(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """In its order, measured, with where it is from; of the person's room it takes
    nothing, and its files are not one more."""
    party = make(owner)
    assert more(owner, party) is None
    assert press(owner, party) == (0, 0)  # no set: nothing, and no failure
    keep(migrated_db, s3.url, package(tmp_path / "set", "b", "a", "c"))
    files = dict(s3.there)
    assert more(owner, party) == 3
    assert press(owner, party) == (3, 0)
    listed = owner.ask("GET", f"{party}/tracks").json()
    assert [each["title"] for each in listed["tracks"]] == ["b", "a", "c"]
    assert (listed["used"], listed["starter"]) == (0, 0)
    first = listed["tracks"][0]
    assert (first["artist"], first["verdict"], round(first["seconds"])) == (
        "by b",
        "ok",
        6,
    )
    assert first["origin"] == {
        "source": "https://music.example.test/1",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
    }
    assert s3.there == files
    good = (
        "SELECT count(*) FROM tracks JOIN starter_files AS f ON f.id = starter_id "
        "WHERE tracks.loudness = f.loudness AND tracks.sound_from = f.sound_from "
        "AND tracks.sound_to = f.sound_to AND tracks.id <> f.id"
    )
    assert query_scalar(migrated_db, good) == 3


@pytest.mark.parametrize(
    ("taken", "came"),
    [(0, (40, 0)), (160, (40, 0)), (180, (20, 20)), (199, (1, 39)), (200, (0, 40))],
)
def test_as_many_as_there_are_places(
    taken: int, came: tuple[int, int], owner: Browser, migrated_db: str
) -> None:
    """The first of the set, in its order."""
    party = make(owner)
    execute(migrated_db, *by_hand(NEW))
    if taken:
        execute(migrated_db, rows(party, taken))
    assert press(owner, party) == came
    assert titles(owner, party)[taken:] == NEW[: came[0]]
    assert more(owner, party) == 40 - came[0]
    assert press(owner, party) == (0, came[1])
    assert query_scalar(migrated_db, TRACKS) == taken + came[0]


def test_what_the_party_has_is_not_put_twice(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """A file the owner brought is the owner's; one still on its way gives way, and its
    place goes to the track of the set, in a party that is full too."""
    keep(migrated_db, s3.url, package(tmp_path / "set", "a", "b", "c"))
    party = make(owner)
    mine = send(owner, party, sound("a"), "mine.flac").json()
    late = place(owner, party, sound("b"))
    execute(migrated_db, rows(party, 198))
    assert press(owner, party) == (1, 1)
    assert owner.ask("PUT", late, content=sound("b")).status_code == 404
    listed = owner.ask("GET", f"{party}/tracks").json()["tracks"]
    assert [each["title"] for each in listed if each["origin"]] == ["b"]
    assert [each["title"] for each in listed if each["id"] == mine["id"]] == ["mine"]
    # and the other way round: the file of the set, brought by the owner
    owner.ask("DELETE", f"{party}/tracks/{mine['id']}")
    refused = owner.ask(
        "POST",
        f"{party}/tracks",
        json={"name": "x", "size": len(sound("b")), "sha256": _sha("b")},
    )
    assert wrong(refused) == "twice"


def _sha(name: str) -> str:
    return hashlib.sha256(sound(name)).hexdigest()


def test_an_upload_that_gave_way_is_left_over(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """It had begun, so there may be a file: it is written down, to its term."""
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    party = make(owner)
    place(owner, party, sound("a"))
    execute(migrated_db, "UPDATE tracks SET claimed = true")
    assert press(owner, party) == (1, 0)
    assert query_scalar(migrated_db, LEFT) == 1
    away = "SELECT count(*) FROM leftovers WHERE not_before > now()"
    assert query_scalar(migrated_db, away) == 1


def test_a_removed_track_comes_back_by_the_button(
    owner: Browser, migrated_db: str
) -> None:
    party = make(owner)
    execute(migrated_db, *by_hand(["a", "b"]))
    press(owner, party)
    track = owner.ask("GET", f"{party}/tracks").json()["tracks"][0]["id"]
    assert owner.ask("DELETE", f"{party}/tracks/{track}").status_code == 204
    assert (titles(owner, party), more(owner, party)) == (["b"], 1)
    assert press(owner, party) == (1, 0)
    assert titles(owner, party) == ["b", "a"]


def test_the_room_of_the_person_is_not_touched(
    owner: Browser, migrated_db: str
) -> None:
    """Full of their own music they still take the set, and it does not count after."""
    full = make(owner)
    execute(migrated_db, rows(full, 200, FILE_LARGEST), *by_hand(["a"]))
    execute(migrated_db, "UPDATE starter_files SET size = 52428800")
    party = make(owner)
    used = owner.ask("GET", f"{party}/tracks").json()["used"]
    assert press(owner, party) == (1, 0)
    assert owner.ask("GET", f"{party}/tracks").json()["used"] == used


def test_a_party_that_is_over_takes_nothing(owner: Browser, migrated_db: str) -> None:
    party = make(owner)
    execute(migrated_db, *by_hand(["a"]), OVER.format(party.rpartition("/")[2]))
    refused = owner.ask("POST", f"{party}/starter")
    assert (refused.status_code, refused.json()["error"]["class"]) == (409, "conflict")
    assert query_scalar(migrated_db, TRACKS) == 0


def test_probe_MX_18_a_stranger_gets_404(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    """Of another's party the same as of none, and nothing is written; the set in one
    party is in no other, of the same person or not."""
    execute(migrated_db, *by_hand(["a"]))
    mine, second, theirs = make(owner), make(owner), make(other)
    answers = [
        other.ask("POST", f"{path}/starter")
        for path in (mine, f"{PARTIES}/{uuid4()}", f"{PARTIES}/x")
    ]
    assert [each.status_code for each in answers] == [404] * 3
    assert [each.json() for each in answers] == [NOT_FOUND] * 3
    assert query_scalar(migrated_db, TRACKS) == 0
    assert press(owner, mine) == (1, 0)
    assert [more(owner, mine), more(owner, second), more(other, theirs)] == [0, 1, 1]
    assert press(other, theirs) == (1, 0)
    assert titles(owner, second) == []


# -- the removal -------------------------------------------------------------------


def test_probe_MX_18_a_removal_leaves_the_file(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """A track removed, a party removed, a party out of its term: no file of the set is
    asked to go, none is written down as left, and another party has all of it. The
    owner's own file beside them goes each time."""
    at = package(tmp_path / "set", "a", "b")
    keep(migrated_db, s3.url, at)
    files = names_of(migrated_db)
    parties = [make(owner) for _ in range(4)]
    for number, party in enumerate(parties):
        assert press(owner, party) == (2, 0)
        assert send(owner, party, sound(f"own {number}")).status_code == 200
    one, gone, old, kept = parties
    for track in owner.ask("GET", f"{one}/tracks").json()["tracks"][1:]:
        owner.ask("DELETE", f"{one}/tracks/{track['id']}")
    assert owner.ask("DELETE", gone).status_code == 204
    execute(
        migrated_db,
        "UPDATE parties SET ends_at = now() - interval '30 days', "  # noqa: S608
        "starts_at = now() - interval '30 days 2 hours' "
        f"WHERE id = '{old.rpartition('/')[2]}'",
    )
    assert by_worker(migrated_db, s3.url, tidy) is True
    keep(migrated_db, s3.url, at)
    assert [len(titles(owner, each)) for each in (one, old, kept)] == [1, 0, 3]
    assert query_scalar(migrated_db, LEFT) == 0
    assert files <= set(s3.there)
    assert len(s3.there) == 3  # the two of the set, and the own one of the last party
    asked = [path for method, path in s3.asked if method == "DELETE"]
    assert len(asked) == 3
    assert not any(str(SET) in path for path in asked)


def test_probe_MX_18_a_new_version(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """It dropped a track and has another: the party of before keeps its own and may
    take the new one too, a new party does not see the old one."""
    keep(migrated_db, s3.url, package(tmp_path / "one", "a", "b"))
    old, new = make(owner), make(owner)
    press(owner, old)
    keep(migrated_db, s3.url, package(tmp_path / "two", "b", "c"))
    assert titles(owner, old) == ["a", "b"]
    assert more(owner, old) == 1
    assert press(owner, new) == (2, 0)
    assert titles(owner, new) == ["b", "c"]
    assert names_of(migrated_db) == set(s3.there)
    assert len(s3.there) == 3


# -- the queue ---------------------------------------------------------------------

QUEUED = "SELECT count(*) FROM turns"


def _number(party: str) -> str:
    return party.rpartition("/")[2]


def test_what_is_taken_is_in_the_queue(owner: Browser, migrated_db: str) -> None:
    """Every track once, beside the party's own, and at once: nothing waits for the
    worker. What found no place is in no queue, and a second press moves nothing."""
    party = make(owner)
    good(migrated_db, _number(party), 180)
    execute(migrated_db, *by_hand(NEW))
    assert press(owner, party) == (20, 20)
    assert query_scalar(migrated_db, ASTRAY) == 0
    assert query_scalar(migrated_db, QUEUED) == 200
    before = kept(migrated_db)
    assert press(owner, party) == (0, 20)
    assert kept(migrated_db) == before


def test_they_enter_in_the_order_of_the_set(
    owner: Browser, migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    party, true, asked = make(owner), store.enter, []

    async def seen(held: Held, tracks: Collection[UUID]) -> None:
        asked.append([str(each) for each in tracks])
        await true(held, tracks)

    monkeypatch.setattr(store, "enter", seen)
    execute(migrated_db, *by_hand(NEW))
    press(owner, party)
    listed = owner.ask("GET", f"{party}/tracks").json()["tracks"]
    assert asked == [[each["id"] for each in listed]]  # all of them at once
    assert [each["title"] for each in listed] == NEW


def test_all_of_it_or_nothing(
    owner: Browser, migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The queue fails half-way: the party has no track of the set, not a half."""
    party, true = make(owner), store.enter

    async def fails(held: Held, tracks: Collection[UUID]) -> None:
        await true(held, list(tracks)[:3])
        raise RuntimeError

    monkeypatch.setattr(store, "enter", fails)
    execute(migrated_db, *by_hand(NEW))
    assert owner.ask("POST", f"{party}/starter").status_code == 500
    assert query_scalar(migrated_db, TRACKS) == query_scalar(migrated_db, QUEUED) == 0


def test_what_goes_leaves_the_queue_and_not_the_storage(
    owner: Browser, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """One removed while it sounds: it sounds on, for the screen has it. A party out of
    its term: no turn of it is left. The files of the set stay each time."""
    keep(migrated_db, s3.url, package(tmp_path / "set", "a", "b"))
    party = make(owner)
    press(owner, party)
    number = _number(party)

    async def begin(own: Own) -> UUID:
        first = (await see(own, number)).next[0]
        assert await tell(own, number, Started(first.play)) is Answer.DONE
        return first.track

    track = evening(migrated_db, begin)
    assert owner.ask("DELETE", f"{party}/tracks/{track}").status_code == 204
    view = evening(migrated_db, lambda own: see(own, number))
    assert (playing(view).track, playing(view).there) == (track, False)
    assert query_scalar(migrated_db, ASTRAY) == 0
    execute(
        migrated_db,
        "UPDATE parties SET ends_at = now() - interval '30 days', "
        "starts_at = now() - interval '30 days 2 hours'",
    )
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert query_scalar(migrated_db, TRACKS) == query_scalar(migrated_db, QUEUED) == 0
    assert query_scalar(migrated_db, LEFT) == 0
    assert set(s3.there) == names_of(migrated_db)
    assert len(s3.there) == 2


def test_one_the_screen_cannot_play_is_no_good_in_that_party_alone(
    owner: Browser, migrated_db: str
) -> None:
    """The refusal of a screen is the track's of one party: the set and the other party
    have it as it was. Removed and taken again, it is good again."""
    execute(migrated_db, *by_hand(["a"]))
    party, second = make(owner), make(owner)
    press(owner, party)
    press(owner, second)
    number = _number(party)

    async def refuse(own: Own) -> Answer:
        first = (await see(own, number)).next[0]
        return await tell(own, number, Failed(first.play, Why.FILE))

    assert evening(migrated_db, refuse) is Answer.DONE

    def verdict(of: str) -> object:
        (track,) = owner.ask("GET", f"{of}/tracks").json()["tracks"]
        return track["verdict"]

    assert (verdict(party), verdict(second)) == ("unplayable", "ok")
    assert query_scalar(migrated_db, CURRENT) == "a"
    assert press(owner, party) == (0, 0)
    track = owner.ask("GET", f"{party}/tracks").json()["tracks"][0]["id"]
    owner.ask("DELETE", f"{party}/tracks/{track}")
    assert press(owner, party) == (1, 0)
    assert verdict(party) == "ok"
    assert query_scalar(migrated_db, ASTRAY) == 0


# -- at once -----------------------------------------------------------------------


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    return lambda: create_app(settings)


@pytest.mark.parametrize(("taken", "came"), [(0, 40), (180, 20), (200, 0)])
def test_probe_MX_18_the_button_twice(
    taken: int, came: int, app: Callable[[], object], migrated_db: str
) -> None:
    """From two tabs at once, many rounds: one adds it all, the other nothing."""

    async def run() -> None:
        async with pages(app(), 2) as made:
            for page in made:
                await sign_in(page)
            await asyncio.to_thread(execute, migrated_db, *by_hand(NEW))
            for _ in range(8):
                party = await make_on(made[0])
                if taken:
                    await asyncio.to_thread(execute, migrated_db, rows(party, taken))
                answers = await asyncio.gather(
                    *(page.post(f"{party}/starter") for page in made)
                )
                said = [each.json() for each in answers]
                assert sorted(each["added"] for each in said) == [0, came]
                assert [each["lacked"] for each in said] == [40 - came] * 2
                there = (await made[0].get(f"{party}/tracks")).json()["tracks"]
                assert len(there) == taken + came
                assert (await made[0].delete(party)).status_code == 204

    asyncio.run(run())


def test_the_button_and_a_removal_of_the_party(
    app: Callable[[], object], migrated_db: str
) -> None:
    async def run() -> None:
        async with pages(app(), 2) as made:
            for page in made:
                await sign_in(page)
            await asyncio.to_thread(execute, migrated_db, *by_hand(NEW))
            for _ in range(20):
                party = await make_on(made[0])
                pressed, gone = await asyncio.gather(
                    made[0].post(f"{party}/starter"), made[1].delete(party)
                )
                assert (pressed.status_code, gone.status_code) in {
                    (200, 204),
                    (404, 204),
                }

    asyncio.run(run())
    assert query_scalar(migrated_db, TRACKS) == query_scalar(migrated_db, LEFT) == 0


def test_the_button_and_a_new_set(
    app: Callable[[], object], migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """The two sets by turns while parties press: each has one of them whole."""
    sets = {
        ("a", "b", "c"): package(tmp_path / "one", "a", "b", "c"),
        ("d", "e"): package(tmp_path / "two", "d", "e"),
    }
    keep(migrated_db, s3.url, sets["a", "b", "c"])

    async def run() -> set[tuple[str, ...]]:
        found = set()
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            for each in [*sets.values()] * 3:
                party = [await make_on(page) for _ in range(3)]
                change = asyncio.to_thread(keep, migrated_db, s3.url, each)
                task = asyncio.create_task(change)
                for path in party:
                    pressed = await page.post(f"{path}/starter")
                    assert pressed.status_code == 200, pressed.text
                    there = (await page.get(f"{path}/tracks")).json()["tracks"]
                    found.add(tuple(track["title"] for track in there))
                    await page.delete(path)
                await task
        return found

    assert asyncio.run(run()) <= set(sets)


@pytest.mark.parametrize("first", ["press", "change"])
def test_who_has_the_set_is_waited_for(
    first: str, app: Callable[[], object], migrated_db: str
) -> None:
    """Each order by itself: the second does nothing till the first has ended."""
    execute(migrated_db, *by_hand(["a", "b"]))
    share = "SELECT pg_advisory_xact_lock_shared(1808)"
    alone = "SELECT pg_advisory_xact_lock(1808)"

    async def run() -> None:
        engine = make_engine(migrated_db)
        async with pages(app(), 1) as (page,), engine.connect() as holder:
            await sign_in(page)
            party = await make_on(page)
            await holder.execute(text(share if first == "press" else alone))

            async def change() -> None:
                async with make_sessions(engine).begin() as session:
                    await hold_set(session)

            second = change() if first == "press" else page.post(f"{party}/starter")
            task = asyncio.ensure_future(second)
            done, _ = await asyncio.wait([task], timeout=0.5)
            assert not done
            await holder.rollback()
            await asyncio.wait_for(task, 5)
        await engine.dispose()

    asyncio.run(run())


def test_parties_that_go_on_pressing_do_not_keep_the_set(migrated_db: str) -> None:
    """Eight share the lock of the set all the time, one after another and at once, so
    it is never free by itself. Whoever changes the set has it soon: with the lock of a
    row it waited for ever."""

    async def run() -> float:
        engine = make_engine(migrated_db)
        sessions, over, pressed = make_sessions(engine), asyncio.Event(), []

        async def presses(number: int) -> None:
            await asyncio.sleep(number * 0.01)
            while not over.is_set():
                async with sessions.begin() as session:
                    await share_set(session)
                    await asyncio.sleep(0.08)
                pressed.append(number)

        tasks = [asyncio.create_task(presses(number)) for number in range(8)]
        await asyncio.sleep(0.4)
        clock = asyncio.get_running_loop().time
        began, waits = clock(), []
        for _ in range(5):
            async with sessions.begin() as session:
                await hold_set(session)
            waits.append(clock() - began)
            began = clock()
        over.set()
        await asyncio.gather(*tasks)
        await engine.dispose()
        assert len(set(pressed)) == 8
        return max(waits)

    assert asyncio.run(run()) < 3


# -- what the database holds, and what the administrator is told ---------------------


def test_what_is_said_of_the_set_is_in_health(
    client: TestClient, migrated_db: str
) -> None:
    """Anew at every question, and it makes nothing of the product worse. The words
    cannot be read -- the database is well all the same."""
    assert "warnings" not in client.get("/health").json()
    execute(migrated_db, "UPDATE starter SET said = ARRAY['one', '01.mp3: two']")
    health = client.get("/health").json()
    assert health["warnings"] == ["one", "01.mp3: two"]
    assert health["status"] == "ok"
    assert client.get("/ready").status_code == 200
    execute(migrated_db, "UPDATE starter SET said = ARRAY[]::varchar[]")
    assert "warnings" not in client.get("/health").json()
    execute(migrated_db, "DROP TABLE starter")
    health = client.get("/health").json()
    assert (health["status"], health["checks"]["db"]) == ("ok", "ok")


def test_what_health_takes_of_the_worst_set(
    client: TestClient, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """A set all wrong: the lines are in the form ``/health`` takes, none left out.
    Changed by MX-21: a line of the ten is kept for ``grid``."""
    listed = [entry(1, "x" * 9999, file="\u0007" * 400)] * 200
    keep(migrated_db, s3.url, write(tmp_path / "set", listed, {}))
    said = client.get("/health").json()["warnings"]
    assert len(said) == 8
    assert "|".join(said) == query_scalar(migrated_db, SAID)


def test_the_step_of_the_set_goes_down_and_up(clean_db: str) -> None:
    """With the set in a party: down, its tracks go, its files are left over for the
    worker of before, and the owner's own track stays. Up again there is no set.
    Changed by MX-10: the step is named, for it is not the last any more."""
    command.upgrade(alembic_config(), "head")
    number = str(uuid4())
    execute(
        clean_db,
        "INSERT INTO users (id, telegram_id, bot_access) VALUES "
        "('11111111-1111-4111-8111-111111111111', 7, true)",
        PARTY.format(number, "1 hour", "3 hours"),
        rows(number, 1),
        *by_hand(["a", "b"]),
        "INSERT INTO tracks (id, party_id, starter_id, sha256, size, title, artist, "  # noqa: S608
        "claimed, verdict, seconds, loudness, sound_from, sound_to) SELECT "
        f"gen_random_uuid(), '{number}', id, sha256, 1, 't', '', true, 'ok', 9, -9, 0, "
        "9 FROM starter_files WHERE title = 'a'",
    )
    command.downgrade(alembic_config(), "0006")
    assert query_scalar(clean_db, TRACKS) == 1
    left = f"SELECT count(*) FROM leftovers WHERE party_id = '{SET}'"  # noqa: S608
    assert query_scalar(clean_db, left) == 2
    command.upgrade(alembic_config(), "head")
    assert (query_scalar(clean_db, CURRENT), query_scalar(clean_db, SAID)) == (None, "")
    assert query_scalar(clean_db, TRACKS) == 1


@pytest.mark.parametrize(
    "change", ["verdict = NULL", "verdict = 'lost'", "until = now()"]
)
def test_a_track_of_the_set_is_there_and_good(
    change: str, owner: Browser, migrated_db: str
) -> None:
    party = make(owner)
    execute(migrated_db, *by_hand(["a"]))
    press(owner, party)
    with pytest.raises(IntegrityError):
        execute(migrated_db, f"UPDATE tracks SET {change}")  # noqa: S608
    with pytest.raises(IntegrityError):
        execute(migrated_db, "DELETE FROM starter_files")


def test_where_the_file_of_a_track_is() -> None:
    party, track, file = UUID(int=1), UUID(int=2), UUID(int=3)
    assert file_of(Track(id=track, party_id=party)) == (party, track)
    assert file_of(Track(id=track, party_id=party, starter_id=file)) == (SET, file)
