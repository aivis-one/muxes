"""A file the storage does not give or delete, an upload too many, a disk that is full,
a sign-in of two tabs: each is one's own trouble and nobody else's. The cage of
``ffmpeg`` is in ``test_cage.py``."""

import asyncio
import errno
import logging
import shutil
import tempfile
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import suppress
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from redis import Redis
from sqlalchemy import text

from app.core import disk
from app.core.database import make_engine, make_sessions
from app.core.refusals import Refusals
from app.core.storage import StorageError
from app.main import create_app
from app.music import jobs, places
from app.music import upload as uploads
from app.music.arriving import Arriving, Coming
from app.starter import keep as keeping
from app.worker import work
from app.worker.__main__ import Own
from app.worker.pulse import Loop
from app.worker.tidy import tidy
from app.worker.work import measure_next
from tests.comms_double import Double as Comms
from tests.conftest import execute, query_scalar, settings_for
from tests.disks import Disk
from tests.heard import heard
from tests.music import LEFT, TRACKS, address, known, said
from tests.s3_double import Double, s3_double
from tests.signin import ATTEMPT, comms
from tests.sounds import mp3
from tests.starters import CURRENT, SAID, keep, package
from tests.test_party_races import make, sign_in
from tests.test_signin_races import Page, back, begin, pages
from tests.working import by_worker, of, party, stores, track

__all__ = ["comms"]

GOOD = heard("flac", 6)
GB = 2**30
WELL = "SELECT count(*) FROM tracks WHERE verdict = 'ok'"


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


async def value(database: str, statement: str) -> object:
    return await asyncio.to_thread(query_scalar, database, statement)


async def until(database: str, statement: str, is_: object, seconds: float) -> None:
    async with asyncio.timeout(seconds):
        while await value(database, statement) != is_:  # noqa: ASYNC110 -- of the database
            await asyncio.sleep(0.05)


def bad(s3: Double, party: str, *tracks: str) -> None:
    s3.bad.update(f"/music/{party}/{each}" for each in tracks)


# -- a file that is not given -------------------------------------------------------


async def with_loops(own: Own, meanwhile: Callable[[], object]) -> None:
    """The loops of the worker as they are, beside ``meanwhile``."""
    loops = [
        asyncio.create_task(work.turn(Loop(str(at), 600), work.measuring(own)))
        for at in range(work.MEASURE_AT_ONCE)
    ]
    loops.append(asyncio.create_task(work.turn(Loop("tidy", 600), work.tidying(own))))
    try:
        await meanwhile()  # type: ignore[misc]
        assert not any(each.done() for each in loops)
    finally:
        for each in loops:
            each.cancel()
        await asyncio.gather(*loops, return_exceptions=True)


@pytest.mark.parametrize("many", [1, work.MEASURE_AT_ONCE + 1])
def test_probe_MX_19_a_file_not_given_stops_nobody(
    many: int, migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first in the order is not given, and both loops work: with the pauses as they
    are, the ten after it are measured at once. Then it is given, and is as any."""
    monkeypatch.setattr(jobs, "REST", timedelta(seconds=1))
    monkeypatch.setattr(work, "IDLE_S", 0.1)
    mine = party(migrated_db)
    first = [track(migrated_db, s3, mine, GOOD) for _ in range(many)]
    for _ in range(10):
        track(migrated_db, s3, mine, GOOD)
    bad(s3, mine, *first)

    async def run(own: Own) -> None:
        async def meanwhile() -> None:
            await until(migrated_db, WELL, 10, 8)
            await asyncio.sleep(2)  # it is asked for again and again
            for each in first:
                state = f"SELECT coalesce(verdict, '-') || tries FROM tracks WHERE id = '{each}'"  # noqa: S608, E501
                assert await value(migrated_db, state) in ("-0", "-1")
                asked = sum(path.endswith(each) for _, path in s3.asked)
                assert 2 <= asked <= 8
            s3.bad.clear()
            await until(migrated_db, WELL, 10 + many, 8)

        await with_loops(own, meanwhile)

    by_worker(migrated_db, s3.url, run)
    assert query_scalar(migrated_db, "SELECT max(tries) FROM tracks") == 1


def test_probe_MX_19_the_storage_was_down(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the middle of the measuring and of the tidying, and back: all is done by
    itself, nothing lost, nothing blamed."""
    for module in (jobs, places):
        monkeypatch.setattr(module, "REST", timedelta(seconds=0.5))
    monkeypatch.setattr(work, "IDLE_S", 0.1)
    monkeypatch.setattr(work, "TIDY_S", 0.2)
    mine = party(migrated_db)
    for _ in range(12):
        track(migrated_db, s3, mine, GOOD)

    async def run(own: Own) -> None:
        async def meanwhile() -> None:
            while await value(migrated_db, WELL) == 0:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
            s3.answers = [(503, "SlowDown")]
            old = await asyncio.to_thread(party, migrated_db, "-31 days", "-30 days")
            for _ in range(5):
                await asyncio.to_thread(track, migrated_db, s3, old, b"x")
            await until(migrated_db, LEFT, 5, 5)
            await asyncio.sleep(1.5)
            assert await value(migrated_db, LEFT) == 5
            done = await value(migrated_db, WELL)
            assert isinstance(done, int)
            assert done < 12
            s3.answers = [(200, "")]
            await until(migrated_db, WELL, 12, 10)
            await until(migrated_db, LEFT, 0, 10)

        await with_loops(own, meanwhile)

    by_worker(migrated_db, s3.url, run)
    assert known(migrated_db, s3) == (12, 0, 12)
    assert query_scalar(migrated_db, "SELECT max(tries) FROM tracks") == 1


def test_it_rests_a_minute_and_for_every_worker(migrated_db: str, s3: Double) -> None:
    mine = party(migrated_db)
    one = track(migrated_db, s3, mine, GOOD)
    bad(s3, mine, one)

    async def run() -> None:
        async with stores(migrated_db, s3.url) as a, stores(migrated_db, s3.url) as b:
            assert await measure_next(a) is True
            assert [await measure_next(each) for each in (a, b)] == [False, False]

    asyncio.run(run())
    assert len(s3.asked) == 1
    rest = of(migrated_db, one, "again_at - now()")
    assert isinstance(rest, timedelta)
    assert timedelta(seconds=45) < rest <= timedelta(minutes=1)


def test_who_was_not_tried_goes_before_who_was(migrated_db: str, s3: Double) -> None:
    """Whatever their parties; and of those who rested, whoever is free the longest."""
    near, far = party(migrated_db), party(migrated_db, "5 hours", "9 hours")
    made = {
        "near, rested": track(migrated_db, s3, near, until="NULL"),
        "far, rested before": track(migrated_db, s3, far),
        "far": track(migrated_db, s3, far),
        "near": track(migrated_db, s3, near),
        "near, rests": track(migrated_db, s3, near),
    }
    for name, when in (
        ("near, rested", "- interval '1 minute'"),
        ("far, rested before", "- interval '2 minutes'"),
        ("near, rests", "+ interval '1 minute'"),
    ):
        execute(
            migrated_db,
            f"UPDATE tracks SET again_at = now() {when} WHERE id = '{made[name]}'",  # noqa: S608
        )
    names = {number: name for name, number in made.items()}
    order = []

    async def run(own: Own) -> None:
        while (job := await work._take(own)) is not None:
            order.append(names[str(job.track_id)])

    by_worker(migrated_db, s3.url, run)
    assert order == ["near", "far", "far, rested before", "near, rested"]


def test_a_disk_with_no_room_for_it_is_no_fault_of_a_track(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = track(migrated_db, s3, party(migrated_db), GOOD)

    async def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "x")

    async def run(own: Own) -> bool:
        monkeypatch.setattr(own.storage, "get", full)
        return await measure_next(own)

    assert by_worker(migrated_db, s3.url, run) is True
    left = "coalesce(verdict, '-') || tries || (again_at > now())"
    assert of(migrated_db, mine, left) == "-0true"


def test_a_track_that_waits_too_long_is_late(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """After an hour, and only while it waits."""

    async def run() -> list[tuple[bool, bool]]:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            mine = path.rpartition("/")[2]
            for age, verdict in ((59, "NULL"), (61, "NULL"), (61, "'silent'")):
                number = await asyncio.to_thread(track, migrated_db, s3, mine)
                change = (
                    f"UPDATE tracks SET verdict = {verdict}, created_at = "  # noqa: S608
                    f"now() - interval '{age} minutes' WHERE id = '{number}'"
                )
                await asyncio.to_thread(execute, migrated_db, change)
            listed = (await page.get(f"{path}/tracks")).json()["tracks"]
            return sorted((each["verdict"] is None, each["late"]) for each in listed)

    assert asyncio.run(run()) == [(False, False), (True, False), (True, True)]


# -- a file that does not go --------------------------------------------------------


def test_probe_MX_19_a_hundred_that_stay(migrated_db: str, s3: Double) -> None:
    """They are before the ordinary one, a whole portion of a pass: it goes in the very
    first, they are written down and not asked again before a minute is out."""
    old = party(migrated_db, "-32 days", "-31 days")
    stay = [track(migrated_db, s3, old, b"x") for _ in range(100)]
    bad(s3, old, *stay)
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 100, 100)
    execute(migrated_db, "UPDATE leftovers SET not_before = now() - interval '1 hour'")
    track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"), b"x")
    for _ in range(2):
        assert by_worker(migrated_db, s3.url, tidy) is True
        assert known(migrated_db, s3) == (0, 100, 100)
        assert len(s3.asked) == 201
    rest = query_scalar(migrated_db, "SELECT min(not_before) - now() FROM leftovers")
    assert isinstance(rest, timedelta)
    assert timedelta(seconds=30) < rest <= timedelta(minutes=1)
    s3.bad.clear()
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 0, 0)


def leftovers(database: str, count: int, when: str = "now()") -> list[places.File]:
    """The files, the greatest number first: so they lie in the table."""
    files = sorted(((uuid4(), uuid4()) for _ in range(count)), key=lambda f: f[1])[::-1]
    values = ", ".join(f"('{track}', '{party}', {when})" for party, track in files)
    execute(
        database,
        f"INSERT INTO leftovers (track_id, party_id, not_before) VALUES {values}",  # noqa: S608
    )
    return files


def test_a_silent_storage_ends_the_pass(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A minute of silence in all, not half a minute for each of a hundred. Those that
    were not tried keep their turn."""
    assert places.FAILURES_S == 60
    monkeypatch.setattr(places, "FAILURES_S", 0.3)
    files = leftovers(migrated_db, 100)
    tried = []

    async def run(own: Own) -> bool:
        async def silent(party: UUID, track: UUID) -> None:
            tried.append(track)
            await asyncio.sleep(0.2)
            raise StorageError("x")

        monkeypatch.setattr(own.storage, "delete", silent)
        return await tidy(own)

    assert by_worker(migrated_db, s3.url, run) is False
    assert len(tried) == 2
    resting = "SELECT count(*) FROM leftovers WHERE not_before > now()"
    assert (query_scalar(migrated_db, resting), len(files)) == (2, 100)


def test_a_term_is_never_made_shorter(migrated_db: str, s3: Double) -> None:
    """An upload may be on its way to the file for longer than it rests."""
    files = leftovers(migrated_db, 1, "now() + interval '30 minutes'")
    bad(s3, str(files[0][0]), str(files[0][1]))
    assert by_worker(migrated_db, s3.url, lambda own: places.sweep(own, files))
    longer = "SELECT not_before > now() + interval '29 minutes' FROM leftovers"
    assert query_scalar(migrated_db, longer) is True


def test_two_that_sweep_the_same_files_do_not_stop_each_other(
    migrated_db: str,
) -> None:
    """Each has them in an order of its own, some to strike out and some to let be. The
    database is made to look for them in two ways, for it is free to: by the index and
    as they lie, which is the other way round here."""
    by_index = ("enable_seqscan", "enable_bitmapscan")
    as_they_lie = ("enable_indexscan", "enable_bitmapscan", "enable_indexonlyscan")

    async def run() -> None:
        engine = make_engine(migrated_db)
        sessions = make_sessions(engine)
        for _ in range(15):
            await asyncio.to_thread(execute, migrated_db, "DELETE FROM leftovers")
            files = await asyncio.to_thread(leftovers, migrated_db, 1000)
            half = len(files) // 2

            async def one(
                gone: list[places.File], stay: list[places.File], off: tuple[str, ...]
            ) -> None:
                async with sessions.begin() as session:
                    for way in off:
                        await session.execute(text(f"SET LOCAL {way} = off"))
                    await places._deleted(session, gone, stay)

            await asyncio.gather(
                one(files[:half], files[half:], by_index),
                one(files[half:], files[:half], as_they_lie),
                one([], files[::-1], by_index),
                one([], files, as_they_lie),
            )
        await engine.dispose()

    asyncio.run(run())


def test_the_same_failure_is_told_once(caplog: pytest.LogCaptureFixture) -> None:
    """The first of a file whole; then the files are counted, a line at a time; one that
    went well is new again."""
    told = Refusals(logging.getLogger("app.x"), "x.failed", "a file")
    files = [uuid4() for _ in range(3)]

    def fail(*which: UUID) -> list[tuple[str, bool]]:
        caplog.clear()
        for each in which:
            try:
                raise StorageError("x")
            except StorageError:
                told.failed(each)
        told.tell()
        return [(each.getMessage(), bool(each.exc_info)) for each in caplog.records]

    assert fail(*files) == [("a file", True)] * 3
    assert fail(*files, *files) == [("a file, once more: 3 files", False)]
    assert fail() == []
    told.went_well(files[0])
    assert fail(*files) == [("a file", True), ("a file, once more: 2 files", False)]
    with suppress(StorageError):
        fail(files[1])
    caplog.clear()
    told.failed(files[1])
    told.tell(60)
    assert caplog.records == []  # a line a minute, whoever asks


def test_a_hundred_that_stay_are_not_a_hundred_traces_a_minute(
    migrated_db: str, s3: Double, caplog: pytest.LogCaptureFixture
) -> None:
    files = leftovers(migrated_db, 5)
    for each, number in files:
        bad(s3, str(each), str(number))
    for _ in range(3):
        execute(migrated_db, "UPDATE leftovers SET not_before = now()")
        by_worker(migrated_db, s3.url, tidy)
    lines = [
        bool(each.exc_info)
        for each in caplog.records
        if each.__dict__.get("event") == "music.left"
    ]
    assert lines == [True] * 5 + [False] * 2


# -- the sign-in --------------------------------------------------------------------


def test_probe_MX_19_of_two_tabs_the_last_signs_in(app: Callable[[], object]) -> None:
    """The cookies are the browser's all the way, nobody puts them back. Whichever comes
    first, or both at once; somebody's link; the same address once more."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            old, new = await begin(page), await begin(page)
            assert await back(page, old, "7.Anna") == "again"
            assert await back(page, "x" * 43, "8.Boris") == "again"
            assert await back(page, "", "8.Boris") == "again"
            assert await back(page, new, "7.Anna") == "in"
            assert ATTEMPT not in page.cookies
            assert await back(page, new, "7.Anna") == "again"

            old, new = await begin(page), await begin(page)
            assert await back(page, new, "7.Anna") == "in"
            assert await back(page, old, "7.Anna") == "again"
            assert (await page.get("/api/v1/me")).status_code == 200

            for _ in range(5):
                old, new = await begin(page), await begin(page)
                ends = await asyncio.gather(
                    *(back(page, state, "7.Anna") for state in (old, new))
                )
                assert ends == ["again", "in"]

    asyncio.run(run())


def test_any_other_refusal_ends_the_attempt(app: Callable[[], object]) -> None:
    """The cookie stays for an attempt that is still to come back, and for no other."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            assert await back(page, await begin(page), "") == "cancelled"
            assert ATTEMPT not in page.cookies

    asyncio.run(run())


# -- eight at once ------------------------------------------------------------------


async def ask(page: Page, party: str, body: bytes) -> httpx.Response:
    return await page.post(f"{party}/tracks", json=said(body))


def word(answer: httpx.Response) -> str:
    """The refusal, or that there is none."""
    if answer.is_success:
        return "taken"
    assert answer.status_code == 422, answer.text
    return str(answer.json()["error"]["fields"]["file"])


def test_probe_MX_19_eight_at_once(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """Nine places at the same moment, by two tabs, for two parties: eight are given.
    One is free, however it came to be, and the next is given; of another person they
    count nothing."""
    bodies = [mp3(str(number)) for number in range(12)]

    async def run() -> None:
        async with pages(app(), 3) as (one, two, other):
            for page in (one, two):
                await sign_in(page)
            await sign_in(other, "8.Boris")
            parties = [await make(one), await make(one)]
            asked = [
                ask((one, two)[at % 2], parties[at // 2 % 2], bodies[at])
                for at in range(9)
            ]
            answers = await asyncio.gather(*asked)
            assert sorted(map(word, answers)) == ["at_once"] + ["taken"] * 8
            assert word(await ask(other, await make(other), bodies[0])) == "taken"
            again = next(at for at, each in enumerate(answers) if each.is_success)
            where = parties[again // 2 % 2]

            async def is_full() -> None:
                assert word(await ask(two, parties[0], bodies[11])) == "at_once"

            # the same file once more takes its own place
            taken = await ask(one, where, bodies[again])
            assert word(taken) == "taken"
            await is_full()
            # it came
            track = address(where, taken.json()["id"])
            assert (await one.put(track, content=bodies[again])).status_code == 200
            assert word(await ask(two, parties[0], bodies[9])) == "taken"
            await is_full()
            # it was cut off
            (cut, *_) = [
                (parties[at // 2 % 2], each.json()["id"], bodies[at])
                for at, each in enumerate(answers)
                if each.is_success and at != again
            ]
            broken = await one.put(address(cut[0], cut[1]), content=cut[2][:-1])
            assert word(broken) == "broken"
            assert word(await ask(two, parties[1], bodies[10])) == "taken"
            await is_full()
            # its term is out
            soon = "UPDATE tracks SET until = now() WHERE until IS NOT NULL"
            await asyncio.to_thread(execute, migrated_db, soon)
            assert word(await ask(two, parties[0], bodies[11])) == "taken"

    asyncio.run(run())


def test_places_out_of_their_term_count_nothing(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Of a party nobody comes to: only the next pass of the worker clears them."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            left, now = await make(page), await make(page)
            for number in range(8):
                assert word(await ask(page, left, mp3(str(number)))) == "taken"
            assert word(await ask(page, now, mp3())) == "at_once"
            soon = "UPDATE tracks SET until = now()"
            await asyncio.to_thread(execute, migrated_db, soon)
            assert word(await ask(page, now, mp3())) == "taken"
            assert await value(migrated_db, TRACKS) == 9

    asyncio.run(run())


def test_bodies_that_outlive_their_rows_are_counted(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The same file sent again and again: each takes the place of the one before, whose
    body goes on. Eight of a person come at once and no more, the ninth keeps its place,
    another person's is not held up."""
    body = mp3("same")

    async def run() -> None:
        async with pages(app(), 2) as (page, other):
            await sign_in(page)
            await sign_in(other, "8.Boris")
            mine = await make(page)
            go, coming = asyncio.Event(), 0

            async def slowly(where: str) -> str:
                async def pieces() -> AsyncIterator[bytes]:
                    nonlocal coming
                    yield body[:1000]
                    coming += 1
                    await go.wait()
                    yield body[1000:]

                return word_or_code(await page.put(where, content=pieces()))

            tasks: list[asyncio.Task[str]] = []
            for at in range(8):
                place = address(mine, (await ask(page, mine, body)).json()["id"])
                tasks.append(asyncio.create_task(slowly(place)))
                claimed = "SELECT count(*) FROM tracks WHERE claimed"
                await until(migrated_db, claimed, 1, 5)
                async with asyncio.timeout(5):
                    while coming <= at:  # noqa: ASYNC110 -- of the server
                        await asyncio.sleep(0.01)
            assert await value(migrated_db, TRACKS) == 1

            last = address(mine, (await ask(page, mine, body)).json()["id"])
            assert word(await page.put(last, content=body)) == "at_once"
            theirs = await make(other)
            place = address(theirs, (await ask(other, theirs, body)).json()["id"])
            assert (await other.put(place, content=body)).status_code == 200
            go.set()
            ends = [await each for each in tasks]
            assert ends == ["404"] * 8  # each found its row gone
            assert word(await page.put(last, content=body)) == "taken"

    asyncio.run(run())
    tracks, left, there = known(migrated_db, s3)
    assert (tracks, left, there) == (2, 0, 2)


def word_or_code(answer: httpx.Response) -> str:
    return word(answer) if answer.status_code == 422 else str(answer.status_code)


def test_the_starter_set_is_taken_by_whoever_uploads_eight(
    app: Callable[[], object], migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """It brings no file."""
    s3.looks = True
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))

    async def run() -> object:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            for number in range(8):
                assert word(await ask(page, path, mp3(str(number)))) == "taken"
            return (await page.post(f"{path}/starter")).json()

    assert asyncio.run(run()) == {"added": 1, "lacked": 0}


# -- the disk -----------------------------------------------------------------------


def test_probe_MX_19_the_disk_was_full(
    app: Callable[[], object], migrated_db: str, s3: Double, room: Disk
) -> None:
    """Ten gigabytes are enough, a byte less is not; neither for a place nor for a file
    that has one. Everything else works, and it goes on when there is room again."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            room.there = 10 * GB
            first = await ask(page, path, mp3("1"))
            assert word(first) == "taken"
            place = address(path, first.json()["id"])
            room.there = 10 * GB - 1
            assert word(await ask(page, path, mp3("2"))) == "no_disk"
            assert word(await page.put(place, content=mp3("1"))) == "no_disk"
            assert await value(migrated_db, TRACKS) == 1
            assert (await page.get(f"{path}/tracks")).status_code == 200
            health = (await page.get("/health")).json()
            assert health["status"] == "ok"
            (line,) = health["warnings"]
            assert line.startswith("Under 10 GB of the disk is free (10.0 GB)")
            room.there = 10 * GB
            assert word(await page.put(place, content=mp3("1"))) == "taken"
            assert word(await ask(page, path, mp3("2"))) == "taken"
            assert "warnings" not in (await page.get("/health")).json()

    asyncio.run(run())


def test_what_is_on_its_way_has_its_room_already(
    app: Callable[[], object], migrated_db: str, s3: Double, room: Disk
) -> None:
    """A file that comes counts as come: by what was said of it. One that ended counts
    no more, however it ended."""
    body = mp3("slow")

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            go = asyncio.Event()

            async def pieces() -> AsyncIterator[bytes]:
                yield body[:1000]
                await go.wait()

            where = address(path, (await ask(page, path, body)).json()["id"])
            slow = asyncio.create_task(page.put(where, content=pieces()))
            await until(migrated_db, "SELECT count(*) FROM tracks WHERE claimed", 1, 5)
            await asyncio.sleep(0.1)
            room.there = 10 * GB + len(body) - 1
            assert word(await ask(page, path, mp3("2"))) == "no_disk"
            room.there = 10 * GB + len(body)
            assert word(await ask(page, path, mp3("2"))) == "taken"
            go.set()
            assert word(await slow) == "broken"
            room.there = 10 * GB
            assert word(await ask(page, path, mp3("3"))) == "taken"

    asyncio.run(run())


def test_a_body_whose_place_is_not_known_yet_is_the_largest(room: Disk) -> None:
    """Between the look at the disk and the place there is a wait for the database."""
    coming = Arriving()
    room.there = 10 * GB + 50 * 2**20
    with coming.one(uuid4()) as one:
        assert isinstance(one, Coming)
        assert coming.disk_is_low() is False
        room.there -= 1
        assert coming.disk_is_low() is True
        one.size = 1
        assert coming.disk_is_low() is False


def test_one_that_ends_is_one(room: Disk) -> None:
    """Of two alike, of one person and one size, the other is still on its way."""
    coming, person = Arriving(), uuid4()
    with coming.one(person):
        with coming.one(person):
            pass
        room.there = 10 * GB
        assert coming.disk_is_low() is True
    assert coming.disk_is_low() is False


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EDQUOT])
def test_a_disk_that_ends_in_the_middle_of_a_file(
    code: int,
    app: Callable[[], object],
    migrated_db: str,
    s3: Double,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same word, and the place is free; another error of the system is ours."""
    errors = iter([code, errno.EIO])

    class Full:
        def __enter__(self) -> "Full":
            return self

        def __exit__(self, *error: object) -> None:
            return None

        def write(self, data: bytes) -> None:
            raise OSError(next(errors), "x")

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            monkeypatch.setattr(uploads, "TemporaryFile", Full)
            body = mp3("1")
            where = address(path, (await ask(page, path, body)).json()["id"])
            assert word(await page.put(where, content=body)) == "no_disk"
            assert await value(migrated_db, TRACKS) == 0
            where = address(path, (await ask(page, path, body)).json()["id"])
            assert (await page.put(where, content=body)).status_code == 500

    asyncio.run(run())
    assert known(migrated_db, s3) == (0, 0, 0)


def test_a_disk_nothing_is_known_of_is_no_refusal(
    app: Callable[[], object], room: Disk
) -> None:
    room.there = None

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            where = address(path, (await ask(page, path, mp3())).json()["id"])
            assert (await page.put(where, content=mp3())).status_code == 200
            (line,) = (await page.get("/health")).json()["warnings"]
            assert line.startswith("How much of the disk is free is not known")

    asyncio.run(run())


def test_what_is_said_of_the_disk_hides_nothing_else(
    app: Callable[[], object], migrated_db: str, room: Disk
) -> None:
    """``/health`` takes ten lines, and of eleven shows none: the disk is the first, and
    what a worker of before said of the set is cut."""
    room.there = 0
    lines = ", ".join(f"'{number}'" for number in range(10))
    execute(migrated_db, f"UPDATE starter SET said = ARRAY[{lines}]")  # noqa: S608

    async def run() -> list[str]:
        async with pages(app(), 1) as (page,):
            return list((await page.get("/health")).json()["warnings"])

    said_ = asyncio.run(run())
    assert (len(said_), said_[1:]) == (10, [str(number) for number in range(9)])
    assert keeping.SAID_MOST + 2 + 2 == 10


def test_the_disk_is_that_of_the_temporary_files(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Asked of the system itself, by the function every other test has another for."""
    monkeypatch.undo()
    asked = []

    def usage(path: str) -> object:
        asked.append(path)
        return SimpleNamespace(free=1)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(shutil, "disk_usage", usage)
        assert disk.free() == 1
        assert asked == [tempfile.gettempdir()]

        def fail(path: str) -> object:
            raise OSError

        patch.setattr(shutil, "disk_usage", fail)
        assert disk.free() is None
        assert disk.is_low() is False
    assert [each.__dict__.get("event") for each in caplog.records] == [
        "disk.unknown"
    ] * 2
    there = disk.free()
    assert there is not None
    assert there > 0


def test_the_starter_set_is_not_laid_on_a_full_disk(
    migrated_db: str, s3: Double, tmp_path: Path, room: Disk
) -> None:
    """The set before stays and is looked at as ever; the administrator is told; once
    there is room the new one is laid."""
    s3.looks = True
    old = package(tmp_path / "old", "a")
    keep(migrated_db, s3.url, old)
    room.there = 10 * GB - 1
    assert keep(migrated_db, s3.url, old) == 300  # nothing to write
    new = package(tmp_path / "new", "b")
    puts = [method for method, _ in s3.asked].count("PUT")
    with pytest.raises(StorageError, match="disk"):
        keep(migrated_db, s3.url, new)
    assert [method for method, _ in s3.asked].count("PUT") == puts
    assert query_scalar(migrated_db, CURRENT) == "a"
    assert query_scalar(migrated_db, SAID) == f"{keeping.WAITS}DiskLowError"
    room.there = 10 * GB
    keep(migrated_db, s3.url, new)
    assert query_scalar(migrated_db, CURRENT) == "b"


def test_the_limits_are_those_of_the_card() -> None:
    assert (places.AWAITED_MOST, disk.LEAST) == (8, 10 * GB)
    began = time.monotonic()
    assert disk.is_low() is False
    assert time.monotonic() - began < 0.1
