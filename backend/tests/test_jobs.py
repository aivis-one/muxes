"""The tracks that wait: who is next, who holds it and for how long, and what is
written of it."""

import asyncio
import logging
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.storage import StorageError
from app.music import jobs, measure
from app.music.measure import NoCageError, Sound, Verdict
from app.music.models import Track
from app.parties.locks import hold_party
from app.worker import work
from app.worker.__main__ import Own
from app.worker.work import measure_next
from tests.conftest import execute, query_scalar
from tests.heard import heard
from tests.s3_double import Double, s3_double
from tests.sounds import NOISE
from tests.working import by_worker, of, party, stores, track

GOOD = heard("flac", 6)
MEASURED = "verdict || ' ' || seconds || ' ' || loudness"


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


def all_of(database: str, s3: Double, most: int = 20) -> int:
    """Measure while there is what to measure; how many tries it took."""

    async def run(own: Own) -> int:
        for count in range(most):
            if not await measure_next(own):
                return count
        raise AssertionError("it never ends")

    return by_worker(database, s3.url, run)


def one(own: Own) -> object:
    return measure_next(own)


# -- what is written ---------------------------------------------------------------


def test_tracks_are_measured_each_by_itself(migrated_db: str, s3: Double) -> None:
    """A good one, a silent, a short, a broken and one with no file: each gets its
    own word, and none is in the way of the next."""
    mine = party(migrated_db)
    made = {
        name: track(migrated_db, s3, mine, body)
        for name, body in {
            "lost": None,
            "unplayable": NOISE,
            "silent": heard("wav", 8, volume="-90dB"),
            "short": heard("wav", 2),
            "ok": GOOD,
        }.items()
    }
    assert all_of(migrated_db, s3) == 6  # what does not play is tried twice
    assert {name: of(migrated_db, each) for name, each in made.items()} == {
        name: name for name in made
    }
    good = made["ok"]
    assert of(migrated_db, good, "seconds") == 6
    assert of(migrated_db, good, "loudness") == pytest.approx(-21.8, abs=0.2)
    assert of(migrated_db, good, "sound_from || '-' || sound_to") == "0-6"
    again = "SELECT count(*) FROM tracks WHERE again_at IS NOT NULL"
    assert query_scalar(migrated_db, again) == 0


def test_a_track_not_there_yet_is_not_taken(migrated_db: str, s3: Double) -> None:
    """And is not in the way of the one after it."""
    mine = party(migrated_db)
    awaited = track(migrated_db, s3, mine, GOOD, until="now() + interval '1 hour'")
    there = track(migrated_db, s3, mine, heard("flac", 6, lead=1, tail=2))
    assert all_of(migrated_db, s3) == 1
    assert of(migrated_db, awaited, "tries") == 0
    assert of(migrated_db, there, "seconds") == 9
    assert of(migrated_db, there, "sound_from") == pytest.approx(1, abs=0.05)
    assert of(migrated_db, there, "sound_to") == pytest.approx(7, abs=0.05)


def test_a_party_closed_meanwhile_is_not_measured(migrated_db: str, s3: Double) -> None:
    """It was found, and its term ran out before its lock was had."""
    mine = party(migrated_db, "-8 days", "-7 days")
    old = track(migrated_db, s3, mine, GOOD)

    async def run(own: Own) -> object:
        async with own.sessions.begin() as session:
            held = await hold_party(session, UUID(mine), owner_id=None)
            assert held is not None
            return await jobs.take(held, UUID(old))

    assert by_worker(migrated_db, s3.url, run) is None
    assert of(migrated_db, old, "tries") == 0


def test_the_log_has_nothing_of_a_file(
    migrated_db: str,
    s3: Double,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    """Its title, its text, its address: whether it plays or not."""
    caplog.set_level(logging.DEBUG)
    mine = party(migrated_db)
    body = heard("mp3", 6, tags=("title=Zyx-Qwerty", "artist=Zyx-Qwerty"))
    track(migrated_db, s3, mine, body)
    track(migrated_db, s3, mine, body[:300] + b"Zyx-Qwerty" * 100)
    execute(migrated_db, "UPDATE tracks SET title = 'Zyx-Qwerty'")
    all_of(migrated_db, s3)
    shown = "\n".join(
        f"{each.getMessage()} {each.__dict__} {each.exc_text}"
        for each in caplog.records
        if each.name.startswith("app")
    )
    assert "music.measured" in shown
    for secret in ("Zyx", s3.url, "/music/", "Signature"):
        assert secret not in shown


# -- the order ---------------------------------------------------------------------


def test_the_party_that_begins_first_goes_first(migrated_db: str, s3: Double) -> None:
    """One that goes on, then those to come, then those that are over; in a party, as
    they were uploaded. What is out of its term is not measured."""
    spans = {
        "over, long ago": ("-60 hours", "-50 hours"),
        "over": ("-3 hours", "-1 hour"),
        "far": ("9 days", "10 days"),
        "near": ("1 hour", "3 hours"),
        "goes on": ("-1 hour", "1 hour"),
        "closed": ("-8 days", "-7 days"),
    }
    named = {}
    for name, span in spans.items():
        mine = party(migrated_db, *span)
        for number in (1, 2):
            named[track(migrated_db, s3, mine)] = f"{name} {number}"
    order: list[str] = []

    async def run(own: Own) -> None:
        while (job := await work._take(own)) is not None:
            order.append(named[str(job.track_id)])

    by_worker(migrated_db, s3.url, run)
    assert order == [
        f"{name} {number}"
        for name in ("goes on", "near", "far", "over, long ago", "over")
        for number in (1, 2)
    ]


# -- the lease ---------------------------------------------------------------------


def test_a_living_measure_does_not_outlive_its_lease() -> None:
    """Both of its parts have an end, and what is left is for the database."""
    parts = jobs.DOWNLOAD + jobs.MEASURE
    assert parts + timedelta(seconds=work.MARGIN_S) <= jobs.LEASE
    # a loop that is stuck ends its process by then too
    assert jobs.LEASE.total_seconds() >= work.MEASURE_BOUND_S


@pytest.mark.parametrize("part", ["DOWNLOAD", "MEASURE"])
def test_either_part_of_it_is_stopped_in_time(
    part: str,
    migrated_db: str,
    s3: Double,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The terms are the limits of the work itself, not only numbers beside it."""
    monkeypatch.setattr(jobs, part, timedelta(seconds=0.5))
    mine = track(migrated_db, s3, party(migrated_db), GOOD)

    async def run(own: Own) -> float:
        async def hang(*args: object) -> None:
            await asyncio.sleep(30)

        if part == "DOWNLOAD":
            monkeypatch.setattr(own.storage, "get", hang)
        else:
            program = tmp_path / "ffmpeg"
            program.write_text("#!/bin/sh\nexec /bin/sleep 30\n")
            program.chmod(0o755)
            monkeypatch.setattr(measure, "ffmpeg", lambda: str(program))
        began = asyncio.get_running_loop().time()
        if part == "DOWNLOAD":
            with pytest.raises(StorageError):
                await measure_next(own)
        else:
            await measure_next(own)
        return asyncio.get_running_loop().time() - began

    assert by_worker(migrated_db, s3.url, run) < 5
    # the storage is not the file's fault; an endless file is
    left = "coalesce(verdict, '-') || tries || (again_at IS NULL)"
    assert of(migrated_db, mine, left) == ("-0true" if part == "DOWNLOAD" else "-1true")


def test_what_is_taken_is_taken_by_nobody_else(migrated_db: str, s3: Double) -> None:
    """Until the lease is out: then whoever had it is dead."""
    mine = track(migrated_db, s3, party(migrated_db), GOOD)

    async def run(own: Own) -> None:
        first = await work._take(own)
        assert first is not None
        assert first.tries == 1
        assert await work._take(own) is None
        async with own.sessions.begin() as session:
            held = await hold_party(session, first.party_id, owner_id=None)
            assert held is not None
            assert await jobs.take(held, first.track_id) is None

    by_worker(migrated_db, s3.url, run)
    lease = of(migrated_db, mine, "again_at - now()")
    assert isinstance(lease, timedelta)
    assert jobs.LEASE - timedelta(seconds=20) < lease <= jobs.LEASE
    execute(migrated_db, "UPDATE tracks SET again_at = now()")
    assert all_of(migrated_db, s3) == 1
    assert of(migrated_db, mine, "verdict || tries") == "ok2"


def test_who_lost_the_lease_writes_nothing(migrated_db: str, s3: Double) -> None:
    """The first came to its end after the second had taken the track: only the
    second is heard, whoever is the last."""
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    sound = Sound(seconds=6, loudness=-10, starts=0, ends=6)

    async def run(own: Own) -> None:
        first = await work._take(own)
        async with own.sessions.begin() as session:
            row = await session.get(Track, first and first.track_id)
            assert row is not None
            row.again_at = None
        second = await work._take(own)
        assert first is not None
        assert second is not None
        await work._settle(own, first, Verdict.SILENT)
        await work._give_back(own, first, counted=False)
        await work._settle(own, second, sound)
        await work._settle(own, first, Verdict.SILENT)
        await work._settle(own, second, Verdict.SILENT)

    by_worker(migrated_db, s3.url, run)
    assert of(migrated_db, mine, MEASURED) == "ok 6 -10"
    assert of(migrated_db, mine, "tries") == 2


def test_two_workers_measure_every_track_once(migrated_db: str, s3: Double) -> None:
    mine = party(migrated_db)
    made = [track(migrated_db, s3, mine, heard("wav", 6)) for _ in range(12)]

    async def run() -> None:
        both = [stores(migrated_db, s3.url) for _ in range(2)]
        async with both[0] as one, both[1] as two:

            async def loop(own: Own) -> None:
                idle = 0
                while idle < 3:
                    idle = 0 if await measure_next(own) else idle + 1

            await asyncio.gather(*(loop(own) for own in (one, two) for _ in range(2)))

    asyncio.run(run())
    assert [of(migrated_db, each, "verdict || tries") for each in made] == ["ok1"] * 12
    assert len([each for each in s3.asked if each[0] == "GET"]) == 12


# -- what goes wrong ---------------------------------------------------------------


def test_a_track_that_kills_is_given_up(migrated_db: str, s3: Double) -> None:
    """Five tries nobody came back from; the next track is not held up by them."""
    mine = party(migrated_db)
    deadly, next_one = (track(migrated_db, s3, mine, GOOD) for _ in range(2))

    async def run(own: Own) -> list[str]:
        took = []
        for _ in range(7):
            job = await work._take(own)
            if job is None:
                continue
            took.append(str(job.track_id))
            async with own.sessions.begin() as session:
                row = await session.get(Track, deadly)
                assert row is not None
                row.again_at = None
        return took

    assert by_worker(migrated_db, s3.url, run) == [deadly] * jobs.TRIES_MOST + [
        next_one
    ]
    assert jobs.TRIES_MOST == 5
    assert of(migrated_db, deadly) == "unplayable"


@pytest.mark.parametrize("what", ["storage", "cage", "stop"])
def test_a_failure_that_is_not_of_the_file_is_not_counted(
    what: str, migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """However many times: the track is there for the next one at once."""
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    errors = {
        "storage": StorageError("down"),
        "cage": NoCageError("no"),
        "stop": asyncio.CancelledError(),
    }

    async def run(own: Own) -> None:
        async def fail(*args: object) -> None:
            raise errors[what]

        with monkeypatch.context() as patch:
            patch.setattr(work, "measure", fail)
            for _ in range(2 * jobs.TRIES_MOST):
                with pytest.raises(type(errors[what])):
                    await measure_next(own)

    by_worker(migrated_db, s3.url, run)
    assert of(migrated_db, mine, "tries || (again_at IS NULL)::text") == "0true"
    assert all_of(migrated_db, s3) == 1
    assert of(migrated_db, mine) == "ok"


def test_a_failure_nobody_expected_is_counted(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It may be of the file: then it ends the worker five times and no more."""
    mine = track(migrated_db, s3, party(migrated_db), GOOD)

    async def run(own: Own) -> None:
        async def fail(*args: object) -> None:
            raise ValueError

        monkeypatch.setattr(work, "measure", fail)
        for _ in range(jobs.TRIES_MOST):
            with pytest.raises(ValueError, match=r"^$"):
                await measure_next(own)
        assert await measure_next(own) is False

    by_worker(migrated_db, s3.url, run)
    assert of(migrated_db, mine) == "unplayable"


@pytest.mark.parametrize("answer", [(503, "SlowDown"), (404, "NoSuchBucket")])
def test_a_storage_that_is_down_loses_no_track(
    answer: tuple[int, str], migrated_db: str, s3: Double
) -> None:
    """Nor one that has lost its bucket: only a file it says is not there is lost."""
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    s3.answers = [answer]
    for _ in range(jobs.TRIES_MOST + 1):
        with pytest.raises(StorageError):
            all_of(migrated_db, s3)
    assert of(migrated_db, mine, "coalesce(verdict, '-') || tries") == "-0"
    s3.answers = [(200, "")]
    assert all_of(migrated_db, s3) == 1
    assert of(migrated_db, mine) == "ok"


def test_a_track_removed_meanwhile_stays_removed(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The verdict comes to a row that is gone, and to a party that is."""
    mine = party(migrated_db)
    first, _second = (track(migrated_db, s3, mine, GOOD) for _ in range(2))
    removals = iter(
        (
            (f"DELETE FROM tracks WHERE id = '{first}'",),  # noqa: S608
            ("DELETE FROM tracks", "DELETE FROM parties"),
        )
    )

    async def run(own: Own) -> None:
        true = measure.measure

        async def slow(*args: object) -> Sound | Verdict:
            await asyncio.to_thread(execute, migrated_db, *next(removals))
            return await true(*args)  # type: ignore[arg-type]

        monkeypatch.setattr(work, "measure", slow)
        for expected in (True, True, False):
            assert await measure_next(own) is expected

    by_worker(migrated_db, s3.url, run)
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 0


def test_a_database_that_is_down_is_a_pause(unreachable_url: str) -> None:
    with pytest.raises(work.DOWN) as told:
        by_worker(unreachable_url, None, measure_next)
    assert isinstance(told.value, (SQLAlchemyError, OSError))
