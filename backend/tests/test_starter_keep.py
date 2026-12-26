"""``worker`` and the starter set: it is laid once, comes back by itself, gives way to
the next one, and stops nothing beside it."""

import asyncio
import signal
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.database import make_engine
from app.core.storage import StorageError
from app.music.measure import NoCageError
from app.music.places import WRITE
from app.parties.locks import SET_LOCK, SET_WAIT_S
from app.starter import keep as keeping
from app.starter import package as form
from app.worker.pulse import Loop, is_alive
from app.worker.tidy import tidy
from app.worker.work import MEASURE_AT_ONCE, STARTER_BOUND_S
from tests.conftest import execute, query_scalar
from tests.disks import PLANT
from tests.music import LEFT, TRACKS
from tests.s3_double import Double, s3_double
from tests.sounds import NOISE
from tests.starters import (
    CURRENT,
    SAID,
    entry,
    keep,
    laid,
    names_of,
    package,
    sound,
    write,
)
from tests.test_worker import GOOD, alone, events, until, worker
from tests.working import by_worker, of, party, track

__all__ = ["alone"]

TAKE = (
    "INSERT INTO tracks (id, party_id, starter_id, sha256, size, title, artist, "
    "claimed, verdict, seconds, loudness, sound_from, sound_to) "
    "SELECT gen_random_uuid(), '{}', id, sha256, size, title, artist, true, 'ok', "
    "seconds, loudness, sound_from, sound_to FROM starter_files "
    "WHERE place IS NOT NULL"
)


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        double.looks = True
        yield double


def asked(s3: Double, what: str) -> int:
    return sum(method == what for method, _ in s3.asked)


def test_the_set_is_laid_once(migrated_db: str, s3: Double, tmp_path: Path) -> None:
    """Two passes and a new process put nothing more and measure nothing more."""
    at = package(tmp_path / "set", "a", "b")
    assert keep(migrated_db, s3.url, at, passes=2) == 300
    assert laid(migrated_db, s3) == "a,b"
    assert sorted(s3.there.values()) == sorted([sound("a"), sound("b")])
    assert set(s3.there) == names_of(migrated_db)
    assert {each for each in s3.types if each} == {"audio/flac"}
    assert query_scalar(migrated_db, SAID) == ""
    assert query_scalar(
        migrated_db, "SELECT count(*) FROM starter_files WHERE loudness < 0 "
        "AND round(seconds) = 6 AND source LIKE 'https://music.example.test/%'"
    ) == 2  # fmt: skip
    puts = asked(s3, "PUT")
    before = names_of(migrated_db)

    async def never(*args: object) -> object:
        raise AssertionError("measured before")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(keeping, "listen", never)
        keep(migrated_db, s3.url, at)
    assert (asked(s3, "PUT"), names_of(migrated_db)) == (puts, before)


def test_a_wiped_storage_is_filled_again(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """The same names: whoever took the set has it back. One file or all of them, in a
    process that goes on or in a new one."""
    at = package(tmp_path / "set", "a", "b")
    keep(migrated_db, s3.url, at)
    whole = dict(s3.there)
    s3.there.popitem()
    keep(migrated_db, s3.url, at)
    assert s3.there == whole
    s3.there.clear()
    keep(migrated_db, s3.url, at, passes=2)
    assert s3.there == whole


def test_a_wiped_storage_is_seen_by_a_process_that_goes_on(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    at = package(tmp_path / "set", "a")

    async def run(own: object) -> None:
        keeper = keeping.Keeper(own, Loop("x", 60), at)  # type: ignore[arg-type]
        await keeper.act()
        s3.there.clear()
        await keeper.act()

    by_worker(migrated_db, s3.url, run)
    assert laid(migrated_db, s3) == "a"
    assert len(s3.there) == 1


BAD: dict[str, tuple[dict[str, object], bytes, str]] = {
    "no license": ({"license": ...}, sound("c"), "01.flac: no license"),
    "a file of another kind": ({}, b"text" * 99, "01.flac: it is not music"),
    "twins": ({}, sound("b"), "02.flac: it is the same file as 01.flac"),
    "a broken file": ({}, NOISE, f"01.flac: {form.UNPLAYABLE}"),
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_probe_MX_18_a_bad_set_is_refused(
    name: str, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """With the name of the file; the set before it is whole, in the storage and in the
    database, and nothing of the new one is anywhere."""
    keep(migrated_db, s3.url, package(tmp_path / "old", "a", "b"))
    before = dict(s3.there), names_of(migrated_db)
    changed, body, words = BAD[name]
    listed = [entry(1, "c", **changed), entry(2, "b")]
    files = {"01.flac": body, "02.flac": sound("b")}
    new = write(tmp_path / "new", listed, files)
    keep(migrated_db, s3.url, new, passes=2)
    said = str(query_scalar(migrated_db, SAID)).split("|")
    assert said[0] == keeping.REFUSED
    assert said[1].startswith(words)
    assert len(said) == 2
    assert laid(migrated_db, s3) == "a,b"
    assert (dict(s3.there), names_of(migrated_db)) == before


def test_a_bad_first_set_is_no_set(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    listed = [entry(at, "x", license=...) for at in range(1, 21)]
    keep(migrated_db, s3.url, write(tmp_path / "set", listed, {}))
    said = str(query_scalar(migrated_db, SAID)).split("|")
    assert len(said) == 8  # of ten: one is for the disk, one for ``grid``
    assert said[-1] == "and 34 more"
    assert s3.there == {}
    assert query_scalar(migrated_db, "SELECT count(*) FROM starter_files") == 0


def test_no_package_is_a_calm_word(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """One line, not that of a refusal; a set that was there is there no more, and its
    tracks stay with those who took them."""
    none = tmp_path / "none"
    keep(migrated_db, s3.url, none)
    assert query_scalar(migrated_db, SAID) == keeping.NONE
    mine = party(migrated_db)
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    assert query_scalar(migrated_db, SAID) == ""
    execute(migrated_db, TAKE.format(mine))
    keep(migrated_db, s3.url, none)
    assert query_scalar(migrated_db, SAID) == keeping.NONE
    assert query_scalar(migrated_db, CURRENT) is None
    assert (len(s3.there), query_scalar(migrated_db, TRACKS)) == (1, 1)


def test_the_next_set_and_the_one_before_it_again(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """What a party has stays; what nobody has goes, once no writing can be on its way.
    A file that comes again has another name: a deletion that is late misses it."""
    one = package(tmp_path / "one", "a", "b", "c")
    keep(migrated_db, s3.url, one)
    mine = party(migrated_db)
    execute(
        migrated_db,
        TAKE.format(mine),
        "DELETE FROM tracks WHERE title = 'c'",
    )
    old = names_of(migrated_db)
    two = write(
        tmp_path / "two",
        [entry(1, "d"), entry(2, "a", title="a, mended")],
        {"01.flac": sound("d"), "02.flac": sound("a")},
    )
    keep(migrated_db, s3.url, two)
    assert laid(migrated_db, s3) == "d,a, mended"
    assert query_scalar(migrated_db, LEFT) == 1  # c alone: b is in the party
    assert len(names_of(migrated_db) & old) == 2
    later = "SELECT not_before - now() > interval '3 minutes' FROM leftovers"
    assert query_scalar(migrated_db, later) is True
    keep(migrated_db, s3.url, one)
    assert laid(migrated_db, s3) == "a,b,c"
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert query_scalar(migrated_db, LEFT) == 0
    assert laid(migrated_db, s3) == "a,b,c"
    assert set(s3.there) == names_of(migrated_db)
    assert WRITE.total_seconds() == 240


def test_the_last_party_that_has_it_lets_it_go(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    keep(migrated_db, s3.url, package(tmp_path / "one", "a"))
    both = [party(migrated_db, "-31 days", "-30 days"), party(migrated_db)]
    execute(migrated_db, *(TAKE.format(each) for each in both))
    two = package(tmp_path / "two", "b")
    keep(migrated_db, s3.url, two)
    by_worker(migrated_db, s3.url, tidy)
    keep(migrated_db, s3.url, two)
    assert (query_scalar(migrated_db, TRACKS), len(s3.there)) == (1, 2)
    execute(migrated_db, "DELETE FROM tracks")
    keep(migrated_db, s3.url, two)
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    by_worker(migrated_db, s3.url, tidy)
    assert laid(migrated_db, s3) == "b"
    assert len(s3.there) == 1


@pytest.mark.parametrize("code", ["SlowDown", "XMinioStorageFull"])
def test_a_storage_that_does_not_take_it(
    code: str, migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Down or full: the set before is the set, the administrator is told, and the loop
    is told to come again. Then it goes to its end, with what was put already."""
    keep(migrated_db, s3.url, package(tmp_path / "old", "a"))
    new = package(tmp_path / "new", "b", "c")
    s3.puts = [(200, ""), (503, code)]  # b is put, c is not
    before = asked(s3, "PUT")
    with pytest.raises(StorageError):
        keep(migrated_db, s3.url, new)
    # it is the writing that was refused, twice asked for, once done
    assert (asked(s3, "PUT") - before, len(s3.there)) == (2, 2)
    assert query_scalar(migrated_db, CURRENT) == "a"
    said = str(query_scalar(migrated_db, SAID))
    assert said.startswith(keeping.WAITS)
    s3.puts = []
    puts = asked(s3, "PUT")
    keep(migrated_db, s3.url, new)
    assert (laid(migrated_db, s3), query_scalar(migrated_db, SAID)) == ("b,c", "")
    assert asked(s3, "PUT") - puts == 1


def test_a_storage_that_hangs_is_left(
    migrated_db: str, s3: Double, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keeping, "WRITE", WRITE / 1000)
    s3.writes.clear()
    began = time.monotonic()
    with pytest.raises(StorageError):
        keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    s3.writes.set()
    assert time.monotonic() - began < 10


def test_what_nobody_expected_is_a_pause(
    migrated_db: str, s3: Double, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not the end of the process, as in the loops beside it: they go on."""

    def fail(directory: Path) -> object:
        raise ValueError("Zyx")

    monkeypatch.setattr(keeping, "read", fail)
    assert keep(migrated_db, s3.url, package(tmp_path / "set", "a")) == 300
    assert query_scalar(migrated_db, SAID) == keeping.FAILED


def test_with_no_cage_the_set_measured_before_goes_on(
    migrated_db: str, s3: Double, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def none(*args: object) -> object:
        raise NoCageError("x")

    old = package(tmp_path / "old", "a")
    keep(migrated_db, s3.url, old)
    monkeypatch.setattr(form, "measure", none)
    keep(migrated_db, s3.url, old)
    assert query_scalar(migrated_db, SAID) == ""
    keep(migrated_db, s3.url, package(tmp_path / "new", "b"))
    assert query_scalar(migrated_db, SAID) == f"{keeping.REFUSED}|{keeping.NO_CAGE}"
    assert laid(migrated_db, s3) == "a"


# -- in the process ----------------------------------------------------------------


def _mounted(at: Path, more: str = "") -> str:
    return f"{PLANT}\nfrom pathlib import Path\nm.DIRECTORY = Path({str(at)!r})\n{more}"


def test_killed_in_the_middle_it_goes_on(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Killed outright while it writes: the set before is the set. The next one ends
    it, and nothing is in the storage that the database does not know."""
    log = tmp_path / "log"
    keep(migrated_db, s3.url, package(tmp_path / "old", "a"))
    at = package(tmp_path / "new", "b", "c")
    s3.writes.clear()
    puts = asked(s3, "PUT")
    with worker(log, migrated_db, s3.url, _mounted(at)):
        until(lambda: asked(s3, "PUT") > puts)
    assert query_scalar(migrated_db, CURRENT) == "a"
    s3.writes.set()
    with worker(log, migrated_db, s3.url, _mounted(at)) as running:
        # The last word of a pass, after the set is the set.
        until(lambda: "starter.laid" in events(log))
        assert query_scalar(migrated_db, CURRENT) == "b,c"
        running.send_signal(signal.SIGTERM)
        assert running.wait(10) == 0
    assert laid(migrated_db, s3) == "b,c"
    known = "SELECT string_agg('/music/' || party_id || '/' || track_id, ' ') FROM {}"
    left = str(query_scalar(migrated_db, known.format("leftovers")) or "").split()
    assert set(s3.there) == names_of(migrated_db) | set(left)


def test_a_set_that_waits_for_its_lock_stops_no_measuring(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Somebody has the lock of the set and does not let go: the tracks of parties are
    measured, the pulse beats, the loop of the set comes back again and again; and
    once the lock is free the set is laid."""
    log = tmp_path / "log"
    at = package(tmp_path / "set", "a")
    short = "from app.parties import locks\nlocks.SET_WAIT_S = 1\nm.STARTER_BOUND_S = 9"

    async def run() -> None:
        engine = make_engine(migrated_db)
        async with engine.connect() as holder:
            await holder.exec_driver_sql(
                f"SELECT pg_advisory_xact_lock_shared({SET_LOCK})"
            )
            await asyncio.to_thread(meanwhile)
        await engine.dispose()

    def meanwhile() -> None:
        until(lambda: log.exists() and events(log).count("worker.waits") >= 2, 30)
        mine = track(migrated_db, s3, party(migrated_db), GOOD)
        until(lambda: of(migrated_db, mine) == "ok")
        assert is_alive()
        assert running.poll() is None

    with worker(log, migrated_db, s3.url, _mounted(at, short)) as running:
        asyncio.run(run())
        until(lambda: query_scalar(migrated_db, CURRENT) == "a", 40)
    assert "worker.stuck" not in events(log)


def test_every_wait_is_shorter_than_the_word_of_the_loop() -> None:
    """The pulse ends the whole process when a loop is late: so none may be."""
    for longest in (form.TRIES * form.MEASURE_S, WRITE.total_seconds(), SET_WAIT_S):
        assert longest < STARTER_BOUND_S
    assert MEASURE_AT_ONCE == 2  # the set takes no loop of theirs
