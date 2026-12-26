"""The queue in the database: what a command writes, what the screen is shown, and
what the measure, a removal and a party held once more do to it."""

import asyncio
import logging
import statistics
import time
from collections.abc import Awaitable, Callable, Iterator
from uuid import UUID, uuid4

import pytest
from redis import Redis
from sqlalchemy.exc import IntegrityError

from app.main import create_app
from app.music import places
from app.music.models import Track
from app.parties.locks import Held, hold_party
from app.queue import store
from app.queue.order import (
    Answer,
    Command,
    Failed,
    Finished,
    Shuffle,
    Skip,
    Started,
    Why,
)
from app.queue.store import View
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from app.worker.work import measure_next
from tests.comms_double import Double as Comms
from tests.conftest import execute, query_scalar, settings_for
from tests.evening import (
    ASTRAY,
    KEPT,
    evening,
    good,
    held_do,
    kept,
    playing,
    see,
    tell,
)
from tests.heard import heard
from tests.parties import hours
from tests.s3_double import Double, s3_double
from tests.signin import comms
from tests.sounds import NOISE
from tests.test_party_races import make, sign_in
from tests.test_signin_races import Page, pages
from tests.working import by_worker, of, party, track

__all__ = ["comms"]

# To the minute, as whatever comes of the form.
ENDED = (
    "UPDATE parties SET starts_at = date_trunc('minute', now()) - interval '3 hours', "
    "ends_at = date_trunc('minute', now()) - interval '1 minute' WHERE id = '{}'"
)
CLOSED = (
    "UPDATE parties SET starts_at = now() - interval '30 days 3 hours', "
    "ends_at = now() - interval '30 days' WHERE id = '{}'"
)
ORDER = "SELECT string_agg(track_id::text, ' ' ORDER BY place) FROM turns"


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    return lambda: create_app(settings)


async def begin(own: Own, mine: str, at: int = 0) -> View:
    """The screen begins the ``at``-th of the nearest."""
    view = await see(own, mine)
    assert await tell(own, mine, Started(view.next[at].play)) is Answer.DONE
    return await see(own, mine)


def removing(gone: str) -> Callable[[Held], Awaitable[object]]:
    return lambda held: places.forget(held, Track.id == UUID(gone))


def plays(view: View) -> list[UUID]:
    return [each.play for each in view.next]


# -- what the screen is shown ----------------------------------------------------------


def test_the_screen_is_shown_what_sounds_and_the_nearest_three(
    migrated_db: str,
) -> None:
    mine = party(migrated_db)
    made = good(migrated_db, mine, 5)
    order = str(query_scalar(migrated_db, ORDER)).split()
    assert sorted(order) == sorted(made)

    async def run(own: Own) -> None:
        view = await see(own, mine)
        assert (view.playing, view.skip) == (None, False)
        assert [str(each.track) for each in view.next] == order[:3]
        first = view.next[0]
        assert (first.title, first.artist) == (f"t {order[0]}", "a")
        assert (first.sound_from, first.sound_to, first.loudness) == (1.5, 190, -14)
        assert first.there
        view = await begin(own, mine)
        assert view.playing == first
        assert [str(each.track) for each in view.next] == order[1:4]

    evening(migrated_db, run)


@pytest.mark.parametrize("count", [0, 1, 2])
def test_of_few_tracks_few_are_shown(migrated_db: str, count: int) -> None:
    """The one that sounds is to come again, by another number."""
    mine = party(migrated_db)
    good(migrated_db, mine, count)

    async def run(own: Own) -> None:
        assert len((await see(own, mine)).next) == count
        if count:
            view = await begin(own, mine)
            assert len(view.next) == count
            assert view.next[-1].track == playing(view).track
            assert view.next[-1].play != playing(view).play

    evening(migrated_db, run)


def test_probe_MX_9_a_party_of_another(migrated_db: str) -> None:
    """A stranger finds no party, as where there is none; a number of another's queue
    is nothing in one's own, whatever is asked by it; and neither queue changes."""
    mine, others, silent = (party(migrated_db) for _ in range(3))
    for each in (mine, silent):
        good(migrated_db, each, 4)
    good(migrated_db, others, 4)

    async def run(own: Own) -> None:
        ours = playing(await begin(own, mine)).play
        view = await begin(own, others)
        async with own.sessions() as session:
            stranger = uuid4()
            for number in (UUID(others), uuid4()):
                assert await store.look(session, number, owner_id=stranger) is None
                assert await hold_party(session, number, owner_id=stranger) is None
            assert await store.look(session, uuid4(), owner_id=None) is None
            owner = UUID("11111111-1111-4111-8111-111111111111")
            seen = await store.look(session, UUID(others), owner_id=owner)
            assert seen == view
        before = await asyncio.to_thread(kept, migrated_db)
        for there in (playing(view).play, *plays(view)):
            for number in (there, uuid4()):  # another's, and nobody's
                for given in (
                    Started(number),
                    Failed(number, Why.FILE),
                    Finished(number),
                    Skip(number),
                ):
                    assert await tell(own, mine, given) is Answer.PASSED
                    assert await tell(own, silent, given) is Answer.PASSED
        for there in (ours, playing(view).play):  # and where nothing sounds
            assert await tell(own, silent, Skip(there)) is Answer.PASSED
        assert await asyncio.to_thread(kept, migrated_db) == before
        # a shuffle and a new evening are of one party
        rows = "SELECT string_agg(t::text, ';' ORDER BY place) FROM turns AS t WHERE "
        there_too = f"{rows} party_id = '{others}'"
        old = await asyncio.to_thread(query_scalar, migrated_db, there_too)
        assert await tell(own, mine, Shuffle(0)) is Answer.DONE
        await held_do(own, mine, store.anew)
        assert await asyncio.to_thread(query_scalar, migrated_db, there_too) == old
        assert await see(own, others) == view
        assert (await see(own, mine)).playing is None

    evening(migrated_db, run)


# -- the commands ----------------------------------------------------------------------


def test_probe_MX_9_twice_and_late(migrated_db: str) -> None:
    """Each command, then again, then once more after others: the second time and the
    third everything there is stays the same, to the byte."""
    mine = party(migrated_db)
    good(migrated_db, mine, 8)

    async def run(own: Own) -> None:
        said: list[Command] = []

        async def say(command: Command) -> None:
            assert await tell(own, mine, command) is Answer.DONE, command
            said.append(command)
            before = await asyncio.to_thread(kept, migrated_db)
            for each in said:
                assert await tell(own, mine, each) is Answer.PASSED, each
                assert await asyncio.to_thread(kept, migrated_db) == before

        await say(Started((await see(own, mine)).next[0].play))
        await say(Shuffle(0))
        await say(Skip(playing(await see(own, mine)).play))
        await say(Started((await see(own, mine)).next[1].play))
        await say(Failed((await see(own, mine)).next[0].play, Why.FILE))
        await say(Shuffle(1))
        await say(Failed(playing(await see(own, mine)).play, Why.FILE))
        await say(Started((await see(own, mine)).next[0].play))
        await say(Finished(playing(await see(own, mine)).play))
        assert (await see(own, mine)).playing is None

    evening(migrated_db, run)


def test_probe_MX_9_the_second_before_the_first(migrated_db: str) -> None:
    """The first was not there yet, and the screen took the second, or the third:
    those passed over stay the nearest, by the numbers they had."""
    mine = party(migrated_db)
    good(migrated_db, mine, 6)

    async def run(own: Own) -> None:
        old = await see(own, mine)
        network = Failed(old.next[0].play, Why.NETWORK)
        assert await tell(own, mine, network) is Answer.PASSED
        assert await see(own, mine) == old
        view = await begin(own, mine, 1)
        assert playing(view) == old.next[1]
        assert view.next[:2] == (old.next[0], old.next[2])
        third = view.next[2]
        view = await begin(own, mine, 2)
        assert playing(view) == third
        assert view.next[:2] == (old.next[0], old.next[2])

    evening(migrated_db, run)


def test_a_screen_with_no_network_plays_what_it_had(migrated_db: str) -> None:
    """Three were given it; meanwhile the queue was shuffled, and the third is far."""
    mine = party(migrated_db)
    good(migrated_db, mine, 40)

    async def run(own: Own) -> None:
        had = (await see(own, mine)).next
        mix = 0
        while had[2].play in plays(await see(own, mine)):
            assert await tell(own, mine, Shuffle(mix)) is Answer.DONE
            mix += 1
        assert (await see(own, mine)).next[0] == had[0]
        for each in had:
            assert await tell(own, mine, Started(each.play)) is Answer.DONE
            assert playing(await see(own, mine)) == each

    evening(migrated_db, run)


def test_a_file_the_screen_cannot_play(
    app: Callable[[], object], migrated_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    """It leaves the queue, and its owner sees it is no good; the log tells of it, and
    of what begins, for whoever looks for a screen that is broken."""
    caplog.set_level(logging.INFO, logger="app.queue.store")

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            mine = path.rpartition("/")[2]
            made = await asyncio.to_thread(good, migrated_db, mine, 3)

            async def play(own: Own) -> str:
                await begin(own, mine)
                bad = (await see(own, mine)).next[0]
                failed = Failed(bad.play, Why.FILE)
                assert await tell(own, mine, failed) is Answer.DONE
                left = await see(own, mine)
                assert bad.track not in [each.track for each in left.next]
                assert len(left.next) == 2
                return str(bad.track)

            bad = await asyncio.to_thread(evening, migrated_db, play)
            listed = (await page.get(f"{path}/tracks")).json()["tracks"]
            assert {each["id"]: each["verdict"] for each in listed} == {
                each: "unplayable" if each == bad else "ok" for each in made
            }

    asyncio.run(run())
    said = [r.__dict__["event"] for r in caplog.records if hasattr(r, "event")]
    assert [e for e in said if e.startswith("queue.")] == [
        "queue.started",
        "queue.refused",
    ]


def test_before_the_party_after_it_and_when_it_is_closed(migrated_db: str) -> None:
    """What sounds, sounds: the hours are not asked. A closed party is not changed."""
    ahead = party(migrated_db, "5 hours", "9 hours")
    over = party(migrated_db, "-9 hours", "-5 hours")
    closed = party(migrated_db)
    for each in (ahead, over, closed):
        good(migrated_db, each, 5)

    async def run(own: Own) -> None:
        for each in (ahead, over, closed):
            await begin(own, each)
            assert await tell(own, each, Shuffle(0)) is Answer.DONE
        await asyncio.to_thread(execute, migrated_db, CLOSED.format(closed))
        view = await see(own, closed)
        before = await asyncio.to_thread(kept, migrated_db)
        for given in (
            Started(view.next[0].play),
            Failed(view.next[0].play, Why.FILE),
            Skip(playing(view).play),
            Finished(playing(view).play),
            Shuffle(1),
        ):
            assert await tell(own, closed, given) is Answer.PASSED
        assert await asyncio.to_thread(kept, migrated_db) == before

    evening(migrated_db, run)


def test_the_version_is_of_what_is_shown(migrated_db: str) -> None:
    """It grows by one with each change the screen sees, and with no other."""
    mine = party(migrated_db)
    good(migrated_db, mine, 30)
    grew = []

    async def run(own: Own) -> None:
        async def step(do: Awaitable[object]) -> None:
            old = await see(own, mine)
            await do
            new = await see(own, mine)
            seen = [(each.playing, each.skip, each.next) for each in (old, new)]
            assert new.version - old.version == (0 if seen[0] == seen[1] else 1)
            grew.append(new.version - old.version)

        def told(command: Command) -> Awaitable[object]:
            return tell(own, mine, command)

        view = await see(own, mine)
        await step(told(Started(view.next[0].play)))
        await step(told(Started(view.next[0].play)))
        await step(told(Skip(view.next[0].play)))
        await step(told(Failed(view.next[1].play, Why.LINK)))
        for mix in range(5):
            await step(told(Shuffle(mix)))
        view = await see(own, mine)
        assert view.mix == 5
        far = (await asyncio.to_thread(query_scalar, migrated_db, ORDER)) or ""
        last_fresh, sounds = str(far).split()[-2:]
        assert sounds == str(playing(view).track)
        # removed: one that is far, the one that sounds, the nearest
        for gone in (last_fresh, sounds, str(view.next[0].track)):
            await step(held_do(own, mine, removing(gone)))
        await step(told(Finished(playing(view).play)))

    evening(migrated_db, run)
    assert grew[:4] == [1, 0, 1, 0]
    assert grew[-4:-3] == [0]
    assert grew[-2:] == [1, 1]


# -- the measure -----------------------------------------------------------------------


def test_a_track_enters_when_it_is_found_good(migrated_db: str, s3: Double) -> None:
    """And no other does; one good for another party is not of this one."""
    mine, others = party(migrated_db), party(migrated_db, "9 hours", "12 hours")
    fine = track(migrated_db, s3, mine, heard("flac", 6))
    bad = track(migrated_db, s3, mine, NOISE)
    assert query_scalar(migrated_db, ORDER) is None

    async def run(own: Own) -> None:
        while await measure_next(own):
            pass
        for each in (fine, bad):
            await held_do(own, others, lambda h, e=each: store.enter(h, [UUID(e)]))  # type: ignore[misc]
            await held_do(own, mine, lambda h, e=each: store.enter(h, [UUID(e)]))  # type: ignore[misc]

    by_worker(migrated_db, s3.url, run)
    assert (of(migrated_db, fine), of(migrated_db, bad)) == ("ok", "unplayable")
    assert query_scalar(migrated_db, ORDER) == fine
    assert query_scalar(migrated_db, ASTRAY) == 0
    assert query_scalar(migrated_db, "SELECT sum(version) FROM parties") == 1


# -- the removal -----------------------------------------------------------------------


def test_probe_MX_9_the_last_one_goes_and_a_new_one_comes(
    app: Callable[[], object], migrated_db: str
) -> None:
    """The page removes what sounds, the last there is: it sounds on, nothing is
    next, a skip has nowhere to go. A new one comes, and the evening goes on."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            mine = path.rpartition("/")[2]
            (last,) = await asyncio.to_thread(good, migrated_db, mine)

            async def first(own: Own) -> View:
                return await begin(own, mine)

            before = await asyncio.to_thread(evening, migrated_db, first)
            assert (await page.delete(f"{path}/tracks/{last}")).status_code == 204

            async def then(own: Own) -> None:
                view = await see(own, mine)
                assert view.version == before.version + 1
                assert view.next == ()
                sounds = playing(view)
                assert not sounds.there
                assert (sounds.play, sounds.title, sounds.sound_to) == (
                    playing(before).play,
                    f"t {last}",
                    190,
                )
                skip = Skip(sounds.play)
                assert await tell(own, mine, skip) is Answer.NOTHING_NEXT
                (new,) = await asyncio.to_thread(good, migrated_db, mine)
                view = await see(own, mine)
                assert [str(each.track) for each in view.next] == [new]
                assert playing(view) == sounds
                assert await tell(own, mine, skip) is Answer.DONE
                view = await begin(own, mine)
                assert str(playing(view).track) == new
                assert playing(view).there

            await asyncio.to_thread(evening, migrated_db, then)
            assert (await page.delete(path)).status_code == 204

    asyncio.run(run())
    for table in ("turns", "playing", "tracks", "parties"):
        assert query_scalar(migrated_db, f"SELECT count(*) FROM {table}") == 0  # noqa: S608


def test_music_out_of_its_term_leaves_the_queue(migrated_db: str, s3: Double) -> None:
    """That of the closed party alone; what sounds there is told of still."""
    old, young = party(migrated_db), party(migrated_db)
    for each in (old, young):
        good(migrated_db, each, 4)

    async def run(own: Own) -> None:
        for each in (old, young):
            await begin(own, each)
        there = await see(own, young)
        await asyncio.to_thread(execute, migrated_db, CLOSED.format(old))
        assert await tidy(own) is True
        view = await see(own, old)
        assert view.next == ()
        assert not playing(view).there
        assert await see(own, young) == there

    by_worker(migrated_db, s3.url, run)
    assert query_scalar(migrated_db, ASTRAY) == 0


# -- a party held once more ------------------------------------------------------------


async def _change(page: Page, path: str, **changed: object) -> None:
    now = (await page.get(path)).json()
    same = {key: now[key] for key in ("name", "zone", "starts", "ends")}
    answer = await page.put(path, json={**same, **changed})
    assert answer.status_code == 200, answer.text


def test_a_party_held_once_more_begins_with_nothing_heard(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Another name, a longer evening -- going on or just over -- and hours moved
    before the end change nothing of the queue. One that was over and begins at
    another time begins anew, and the screen left on names what is no more."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page, starts=hours(-3), ends=hours(2))
            mine = path.rpartition("/")[2]
            made = await asyncio.to_thread(good, migrated_db, mine, 6)

            async def play(own: Own) -> View:
                for _ in range(2):
                    await begin(own, mine)
                assert await tell(own, mine, Shuffle(0)) is Answer.DONE
                return await see(own, mine)

            old = await asyncio.to_thread(evening, migrated_db, play)
            turns = "SELECT string_agg(t::text, ';' ORDER BY place) FROM turns AS t"
            queue = await asyncio.to_thread(query_scalar, migrated_db, turns)

            async def as_it_was() -> None:
                found = await asyncio.to_thread(query_scalar, migrated_db, turns)
                assert found == queue
                view = await asyncio.to_thread(
                    evening, migrated_db, lambda own: see(own, mine)
                )
                assert view == old

            await _change(page, path, ends=hours(3))
            await as_it_was()
            await _change(page, path, starts=hours(-4))
            await as_it_was()
            await asyncio.to_thread(execute, migrated_db, ENDED.format(mine))
            assert (await page.get(path)).json()["state"] == "ended"
            await _change(page, path, name="other")
            await as_it_was()
            await _change(page, path, ends=hours(1))
            assert (await page.get(path)).json()["state"] == "live"
            await as_it_was()
            await asyncio.to_thread(execute, migrated_db, ENDED.format(mine))
            await _change(page, path, starts=hours(20), ends=hours(25))

            async def once_more(own: Own) -> None:
                view = await see(own, mine)
                assert view.playing is None
                assert view.version == old.version + 1
                assert view.mix == old.mix
                late: list[Command] = [Started(each) for each in plays(old)]
                late += [Skip(playing(old).play), Finished(playing(old).play)]
                before = await asyncio.to_thread(kept, migrated_db)
                for each in late:
                    assert await tell(own, mine, each) is Answer.PASSED
                assert await asyncio.to_thread(kept, migrated_db) == before
                first = [str(playing(await begin(own, mine)).track) for _ in made]
                assert sorted(first) == sorted(made)

            await asyncio.to_thread(evening, migrated_db, once_more)

    asyncio.run(run())


# -- a restart, a broken row, the price ------------------------------------------------


def test_a_restart_changes_nothing(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The application and the worker begin, look around and stop."""
    mine = party(migrated_db)
    good(migrated_db, mine, 5)

    async def play(own: Own) -> View:
        view = await begin(own, mine)
        assert await tell(own, mine, Skip(playing(view).play)) is Answer.DONE
        return await see(own, mine)

    old = evening(migrated_db, play)
    before = kept(migrated_db)

    async def restart(own: Own) -> View:
        async with pages(app(), 1):
            pass
        assert not await measure_next(own)
        assert await tidy(own)
        return await see(own, mine)

    assert by_worker(migrated_db, s3.url, restart) == old
    assert query_scalar(migrated_db, KEPT) == before


@pytest.mark.parametrize("change", ["place = 1", "play = '{0}'"])
def test_the_database_takes_no_two_in_one_place(migrated_db: str, change: str) -> None:
    good(migrated_db, party(migrated_db), 2)
    with pytest.raises(IntegrityError):
        execute(migrated_db, f"UPDATE turns SET {change.format(uuid4())}")  # noqa: S608


def test_probe_MX_9_the_price_of_two_hundred(
    migrated_db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Of the longest queue: no command and no read is near what a person notices.
    The bounds are of a slow machine, the numbers are printed."""
    mine = party(migrated_db)
    good(migrated_db, mine, 200)
    spent: dict[str, list[float]] = {}

    async def run(own: Own) -> None:
        async def timed[T](what: str, do: Awaitable[T]) -> T:
            begun = time.perf_counter()
            result = await do
            spent.setdefault(what, []).append((time.perf_counter() - begun) * 1000)
            return result

        for number in range(100):
            view = await timed("look", see(own, mine))
            assert len(view.next) == 3
            await timed("started", tell(own, mine, Started(view.next[0].play)))
            await timed("skip", tell(own, mine, Skip(view.next[0].play)))
            await timed("shuffle", tell(own, mine, Shuffle(number)))

    evening(migrated_db, run)
    medians = {what: statistics.median(each) for what, each in spent.items()}
    with capsys.disabled():
        print("\n200 tracks, ms:", {w: round(m, 2) for w, m in medians.items()})
    assert medians["look"] < 50
    assert max(medians.values()) < 250
