"""Whose turn it is to be measured, what stops nobody, and how no music is lost when a
file takes the place of another."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from sqlalchemy import text

from app.core.storage import Storage, StorageError
from app.grid import exact, jobs, judge, listen, work
from app.grid.beats import NoModelError
from app.grid.jobs import Job
from app.grid.listen import NotMeasuredError
from app.grid.work import measure_next
from app.music import places
from app.music.measure import NoCageError, RefusedError, Sound
from app.music.models import Track
from app.parties.locks import hold_leftovers, hold_party
from app.worker import pulse
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from app.worker.work import measure_next as measure_loudness
from tests.conftest import (
    BACKEND,
    COMMIT,
    RELEASE,
    STORAGE_ENV,
    alembic_config,
    execute,
    query_scalar,
)
from tests.disks import Disk
from tests.heard import heard
from tests.s3_double import Double
from tests.starters import keep, package
from tests.test_grid import GRIDS, LEFT, files, good, grid, noise, once, s3, song
from tests.test_worker import alone, events, until
from tests.tunes import TINY
from tests.working import by_worker, of, party, track

__all__ = ["alone", "s3"]

GB = 2**30
SOUND = Sound(seconds=45, loudness=-14, starts=0, ends=45)
HOLDS = "SELECT extract(epoch FROM grid_again_at - now()) FROM tracks WHERE id = '{}'"


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """No sound is listened to: every track is of one tempo; how long each file was."""
    taken: list[int] = []

    async def told(file: object, model: Path, within: float) -> dict[str, object]:
        taken.append(os.fstat(file.fileno()).st_size)  # type: ignore[attr-defined]
        return {"bpm": 120.0, "reasons": []}

    monkeypatch.setattr(work, "listen", told)
    return taken


async def _next(own: Own) -> str:
    async with own.sessions() as session:
        found = await jobs.find(session)
    assert found is not None
    assert await jobs.take(own, *found) is not None
    return str(found[1])


def turns(database: str, many: int) -> list[str]:
    """The rows in the order ``grid`` takes them."""

    async def run(own: Own) -> list[str]:
        return [await _next(own) for _ in range(many)]

    return by_worker(database, None, run)


def queued(database: str, mine: str, tracks: list[str]) -> None:
    execute(
        database,
        *(
            "INSERT INTO turns (track_id, party_id, play, place, heard) VALUES "  # noqa: S608
            f"('{each}', '{mine}', gen_random_uuid(), {at}, false)"
            for at, each in enumerate(tracks, 1)
        ),
    )


# -- whose turn it is --------------------------------------------------------------


def test_the_order(migrated_db: str, s3: Double, tmp_path: Path) -> None:
    """What was tried and rested waits for all the others; then a party that goes on, by
    its queue; the set; the nearest to come; what is over. One that is closed never."""
    over = good(migrated_db, None, party(migrated_db, "-9 hours", "-7 hours"))
    later = good(migrated_db, None, party(migrated_db, "9 hours", "10 hours"))
    soon = good(migrated_db, None, party(migrated_db, "1 hour", "3 hours"))
    on = party(migrated_db, "-1 hour", "3 hours")
    second, first, rested = (good(migrated_db, None, on) for _ in range(3))
    queued(migrated_db, on, [first, second, rested])
    good(migrated_db, None, party(migrated_db, "-31 days", "-30 days"))
    execute(
        migrated_db,
        f"UPDATE tracks SET grid_again_at = now() WHERE id = '{rested}'",  # noqa: S608
    )
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    a = str(query_scalar(migrated_db, "SELECT id FROM starter_files"))
    assert turns(migrated_db, 7) == [first, second, a, soon, later, over, rested]
    with pytest.raises(AssertionError):
        turns(migrated_db, 1)


def test_what_does_not_wait(migrated_db: str, s3: Double, tmp_path: Path) -> None:
    """A track with no verdict or a bad one, one on its way, one of the set, one that is
    held; and one another took a moment before."""
    mine = party(migrated_db)
    track(migrated_db, None, mine)
    bad, held = good(migrated_db, None, mine), good(migrated_db, None, mine)
    execute(
        migrated_db,
        f"UPDATE tracks SET verdict = 'unplayable' WHERE id = '{bad}'",  # noqa: S608
        "UPDATE tracks SET grid_again_at = now() + interval '1 minute' "  # noqa: S608
        f"WHERE id = '{held}'",
    )

    async def run(own: Own) -> object:
        async with own.sessions() as session:
            nobody = await jobs.find(session)
        return nobody, await jobs.take(own, UUID(mine), UUID(held))

    assert by_worker(migrated_db, None, run) == (None, None)


def test_another_version_measures_all_anew(
    migrated_db: str, s3: Double, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """And a file that is exact is not made so once more."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    assert grid(migrated_db, s3) == 1
    name = of(migrated_db, number, "file_id")
    assert name is not None
    assert grid(migrated_db, s3) == 0
    monkeypatch.setattr(jobs, "VERSION", judge.VERSION + 1)
    assert grid(migrated_db, s3) == 1
    assert len(quick) == 2
    assert of(migrated_db, number, "grid_version") == judge.VERSION + 1
    assert of(migrated_db, number, "file_id") == name


def test_a_track_measured_before_there_was_a_grid(
    clean_db: str, s3: Double, quick: list[int]
) -> None:
    """The database of the version before: nothing is asked of anybody."""

    command.upgrade(alembic_config(), "0009")
    mine = party(clean_db)
    number = good(clean_db, s3, mine, song("flac"))
    command.upgrade(alembic_config(), "head")
    assert grid(clean_db, s3) == 1
    assert of(clean_db, number, "exact") is True


def test_a_file_of_the_set_is_measured_once_for_all(
    migrated_db: str, s3: Double, quick: list[int], tmp_path: Path
) -> None:
    s3.looks = True
    keep(migrated_db, s3.url, package(tmp_path / "set", "a", "b"))
    for _ in range(3):
        mine = party(migrated_db)
        execute(
            migrated_db,
            "INSERT INTO tracks (id, party_id, starter_id, sha256, size, title, "  # noqa: S608
            "artist, claimed, verdict, seconds, loudness, sound_from, sound_to) SELECT "
            f"gen_random_uuid(), '{mine}', id, sha256, 1, 't', '', true, 'ok', 9, -9, "
            "0, 9 FROM starter_files",
        )
    assert grid(migrated_db, s3) == 2
    assert len(quick) == 2
    assert query_scalar(migrated_db, "SELECT count(grid) FROM starter_files") == 2
    assert query_scalar(migrated_db, "SELECT count(grid) FROM tracks") == 0


def test_probe_MX_21_a_hundred_and_a_new_one(
    migrated_db: str, s3: Double, quick: list[int]
) -> None:
    """A hundred wait for a grid, and a new track is uploaded in the middle: it plays as
    soon as if there were no ``grid``, for that is not asked, and as it sounds next, its
    grid is the next too."""
    on = party(migrated_db, "-1 hour", "3 hours")
    body = song("flac")
    old = [good(migrated_db, s3, on, body) for _ in range(100)]
    queued(migrated_db, on, old)
    order = []
    for _ in range(50):
        once(migrated_db, s3)
    new = track(migrated_db, s3, on, heard("flac", 6))

    async def both(own: Own) -> None:
        """``grid`` holds a track, and its party is locked by nobody."""
        async with own.sessions() as session:
            found = await jobs.find(session)
        assert found is not None
        assert await jobs.take(own, *found) is not None
        order.append(str(found[1]))
        assert await measure_loudness(own)

    began = time.monotonic()
    by_worker(migrated_db, s3.url, both)
    assert time.monotonic() - began < 5
    assert of(migrated_db, new) == "ok"
    assert order == [old[50]]
    execute(migrated_db, f"UPDATE turns SET place = 0 WHERE track_id = '{new}'")  # noqa: S608
    assert turns(migrated_db, 1) == [new]


# -- what stops nobody -------------------------------------------------------------


def test_probe_MX_21_one_bad_stops_nobody(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One is not given, one is lost, one is no music, of one the model's process is
    killed each time: the others have their grids, and all of them play."""
    mine = party(migrated_db)
    whole = song("flac")
    killed, given, lost, none, last = (
        good(migrated_db, s3, mine, body)
        for body in (noise("flac"), whole, None, b"no music at all" * 100, whole)
    )
    s3.bad = {f"/music/{mine}/{given}"}
    fatal = len(noise("flac"))
    real = listen.listen

    async def told(file: object, model: Path, within: float) -> dict[str, object]:
        if os.fstat(file.fileno()).st_size != fatal:  # type: ignore[attr-defined]
            return await real(file, model, within)  # type: ignore[arg-type]
        began = listen._child

        async def shot(*args: object, **how: object) -> object:
            process = await began(*args, **how)  # type: ignore[arg-type]
            os.kill(process.pid, signal.SIGKILL)
            return process

        with monkeypatch.context() as patch:
            patch.setattr(listen, "_child", shot)
            return await real(file, model, within)  # type: ignore[arg-type]

    monkeypatch.setattr(work, "listen", told)
    for _ in range(5):
        grid(migrated_db, s3)
        execute(
            migrated_db,
            "UPDATE tracks SET grid_again_at = now() WHERE grid_again_at IS NOT NULL",
        )
    assert (
        query_scalar(migrated_db, "SELECT count(*) FROM tracks WHERE verdict='ok'") == 5
    )
    assert of(migrated_db, last, "grid->>'bpm'") is not None
    for number, why in ((killed, "no try"), (none, "no try"), (lost, "is lost")):
        assert why in str(of(migrated_db, number, "grid->'reasons'->>0"))
        assert of(migrated_db, number, "exact") is False
    # no fault of it: it is tried for ever, and not counted
    assert of(migrated_db, given, "grid") is None
    assert of(migrated_db, given, "grid_tries") == 0
    s3.bad.clear()
    grid(migrated_db, s3)
    assert of(migrated_db, given, "grid->>'bpm'") is not None


def test_what_it_waits_for_after_a_failure(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A minute; the cage and the model are no fault of a track, nor is a stop, and it
    is given back at once."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song("flac"))
    cases = (
        (NotMeasuredError("x"), 1, 60),
        (NoModelError("x"), 0, None),
        (NoCageError("x"), 0, None),
        (asyncio.CancelledError(), 0, None),
        (KeyError("x"), 1, None),
        (StorageError("x"), 0, 60),
    )
    for error, tries, rest in cases:

        async def fails(*args: object, error: BaseException = error) -> object:
            raise error

        monkeypatch.setattr(work, "listen", fails)
        execute(migrated_db, "UPDATE tracks SET grid_tries = 0, grid_again_at = NULL")
        if rest is None:
            with pytest.raises(type(error)):
                once(migrated_db, s3)
        else:
            assert once(migrated_db, s3) is True
        assert of(migrated_db, number, "grid_tries") == tries, error
        held = query_scalar(migrated_db, HOLDS.format(number))
        assert (held is None) == (rest is None)
        if rest is not None:
            assert rest - 5 < float(str(held)) <= rest


def test_the_model_is_not_there_and_everything_else_is(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """The process of the image, whose model is another: it stays up and says so, and
    stops when it is asked."""
    log = tmp_path / "log"
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song("flac"))
    plant = (
        "from app.grid.__main__ import main; from pathlib import Path; raise SystemExit"
    )
    env = {
        **STORAGE_ENV,
        "STORAGE_ENDPOINT": s3.url,
        "DATABASE_URL": migrated_db,
        "PRIMER_RELEASE": RELEASE,
        "PRIMER_COMMIT": COMMIT,
        "PATH": "",
    }
    said = "SELECT array_to_string(said, '|') FROM grid_words"

    def begun(path: str, mark: str) -> subprocess.Popen[bytes]:
        code = f"{plant}(main(Path({path!r}), {mark!r}))"
        with log.open("ab") as out:
            return subprocess.Popen(
                [sys.executable, "-c", code],
                cwd=BACKEND,
                env=env,
                stdout=out,
                stderr=out,
            )

    def ended(running: subprocess.Popen[bytes]) -> int:
        running.terminate()
        return running.wait(15)

    running = begun("/no/such", "")
    try:
        until(lambda: "grid.started" in events(log), 30)
        assert "the model is not read" in str(query_scalar(migrated_db, said))
        assert pulse.is_alive()
        assert of(migrated_db, number, "grid_version") is None
        assert ended(running) == 0
    finally:
        running.kill()
    assert events(log)[-1] == "grid.stopped"

    running = begun(str(TINY), sha256(TINY.read_bytes()).hexdigest())
    try:
        until(lambda: query_scalar(migrated_db, GRIDS) == 1, 40)
        assert query_scalar(migrated_db, said) == ""
        assert ended(running) == 0
    finally:
        running.kill()
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    (told,) = [line for line in lines if line.get("event") == "grid.measured"]
    assert told["ctx"] == {"track": number, "sure": True, "reasons": []}


# -- no music is lost --------------------------------------------------------------


def _spoiled(how: str, body: bytes) -> bytes:
    if how == "shorter":
        return body[: len(body) // 2]
    if how == "another":
        return body[:-1] + bytes([body[-1] ^ 1])
    return b""


@pytest.mark.parametrize("how", ["shorter", "another", "empty"])
def test_a_file_that_is_not_what_was_put_replaces_nothing(
    migrated_db: str, s3: Double, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The storage took it and gives another back: the first stays, and plays."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    put = jobs.promise
    names: list[str] = []

    async def promise(stores: Own, job: Job) -> UUID | None:
        name = await put(stores, job)
        names.append(str(name))
        return name

    monkeypatch.setattr(jobs, "promise", promise)

    gets = Storage.get

    async def get(self: Storage, where: UUID, name: UUID, file: object) -> None:
        path = f"/music/{where}/{name}"
        if str(name) in names:
            s3.there[path] = _spoiled(how, s3.there[path])
        await gets(self, where, name, file)  # type: ignore[arg-type]

    monkeypatch.setattr(Storage, "get", get)
    assert grid(migrated_db, s3) == 1
    _stays(migrated_db, s3, mine, number)


def _stays(database: str, s3: Double, mine: str, number: str) -> None:
    """The first file is the track's, whole; the grid is kept; what was made goes."""
    assert of(database, number, "file_id") is None
    assert of(database, number, "exact") is False
    assert of(database, number, "grid->>'bpm'") is not None
    assert files(s3, mine)[number] == song()
    assert (
        query_scalar(
            database,
            f"SELECT count(*) FROM leftovers WHERE track_id = '{number}'",  # noqa: S608
        )
        == 0
    )
    by_worker(database, s3.url, tidy)
    assert files(s3, mine) == {number: song()}
    assert query_scalar(database, LEFT) == 0


@pytest.mark.parametrize("by", [0.11, 0.2, 0.09])
def test_a_file_of_another_length_replaces_nothing(
    migrated_db: str, s3: Double, quick: list[int], by: float
) -> None:
    mine = party(migrated_db)
    number = track(migrated_db, s3, mine, song())
    by_worker(migrated_db, s3.url, measure_loudness)
    execute(migrated_db, f"UPDATE tracks SET seconds = seconds + {by}")  # noqa: S608
    grid(migrated_db, s3)
    if abs(by) < 0.1:
        assert of(migrated_db, number, "exact") is True
    else:
        _stays(migrated_db, s3, mine, number)


def test_a_file_ffmpeg_does_not_put_into_an_mp4_stays(
    migrated_db: str, s3: Double, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(*args: object) -> None:
        raise RefusedError

    monkeypatch.setattr(exact, "repack", refused)
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    grid(migrated_db, s3)
    _stays(migrated_db, s3, mine, number)


def test_a_new_file_has_an_end_of_its_size(
    migrated_db: str, s3: Double, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The kernel stops the writing, and nothing is taken for a file."""
    monkeypatch.setattr(exact, "LARGEST", 100_000)
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    grid(migrated_db, s3)
    _stays(migrated_db, s3, mine, number)


def test_with_no_tempo_nothing_is_replaced(migrated_db: str, s3: Double) -> None:
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, noise(), 20)
    grid(migrated_db, s3)
    assert of(migrated_db, number, "exact") is False
    assert files(s3, mine) == {number: noise()}


def test_no_room_takes_none_from_the_hosts(
    migrated_db: str, s3: Double, quick: list[int], room: Disk
) -> None:
    """Twenty gigabytes are left by it: ten under which hosts are refused, and ten for
    the files that lie an hour. The grid is there; the file waits an hour, uncounted."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    room.there = 20 * GB + 2 * len(song())
    assert grid(migrated_db, s3) == 1
    assert of(migrated_db, number, "grid->>'bpm'") == "120.0"
    assert of(migrated_db, number, "exact") is None
    assert of(migrated_db, number, "grid_tries") == 0
    held = float(str(query_scalar(migrated_db, HOLDS.format(number))))
    assert 3500 < held <= 3600
    assert files(s3, mine) == {number: song()}
    room.there = 20 * GB + 3 * len(song())
    execute(migrated_db, "UPDATE tracks SET grid_again_at = now()")
    assert grid(migrated_db, s3) == 1
    assert of(migrated_db, number, "exact") is True
    assert len(quick) == 1  # it is not listened to again


# -- what goes meanwhile -----------------------------------------------------------


async def _removed(own: Own, mine: str, number: str | None) -> None:
    """The track, or every one of the party."""
    async with own.sessions.begin() as session:
        held = await hold_party(session, UUID(mine), owner_id=None)
        assert held is not None

        which = [] if number is None else [Track.id == UUID(number)]
        await places.forget(held, *which)


async def _closed(own: Own, mine: str, number: str) -> None:
    del number
    async with own.sessions.begin() as session:
        await session.execute(
            text(
                "UPDATE parties SET starts_at = now() - interval '32 days', "  # noqa: S608
                f"ends_at = now() - interval '31 days' WHERE id = '{mine}'"
            )
        )
    await tidy(own)


GOES: dict[str, Callable[[Own, str, str], Awaitable[None]]] = {
    "a track": _removed,
    "a party": _closed,
}
STEPS = ("listen", "repack", "promise", "as_before", "replaced")


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("what", sorted(GOES))
def test_probe_MX_21_gone_in_the_middle(
    migrated_db: str,
    s3: Double,
    quick: list[int],
    monkeypatch: pytest.MonkeyPatch,
    what: str,
    step: str,
) -> None:
    """Whatever it is at when the track goes, neither a row nor a file is left once the
    terms are out -- and nothing before, but what is on its way."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    where = {"listen": work, "repack": exact, "promise": jobs, "as_before": exact}

    async def run(own: Own) -> None:
        if step == "replaced":
            await measure_next(own, TINY)
            await GOES[what](own, mine, number)
            return
        real = getattr(where[step], step)

        async def told(*args: object) -> object:
            found = await real(*args)
            await GOES[what](own, mine, number)
            return found

        with monkeypatch.context() as patch:
            patch.setattr(where[step], step, told)
            assert await measure_next(own, TINY)

    by_worker(migrated_db, s3.url, run)
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 0
    known = "SELECT string_agg(track_id::text, ' ') FROM leftovers"
    left = str(query_scalar(migrated_db, known) or "").split()
    assert set(files(s3, mine)) <= set(left)
    # The first file is let lie for a screen while there is a track, and no longer.
    execute(migrated_db, "UPDATE leftovers SET not_before = now() WHERE was IS NULL")
    by_worker(migrated_db, s3.url, tidy)
    assert files(s3, mine) == {}
    assert query_scalar(migrated_db, LEFT) == 0


def test_the_set_goes_in_the_middle(
    migrated_db: str,
    s3: Double,
    quick: list[int],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Another set is laid while a file of the one before is made exact; and the file of
    the one there is now is."""
    s3.looks = True
    old, new = tmp_path / "old", tmp_path / "new"
    package(old, "a")
    (old / "tracks" / "01.flac").unlink()
    (old / "tracks" / "01.mp3").write_bytes(song())
    listed = (old / "starter.yaml").read_text().replace("01.flac", "01.mp3")
    (old / "starter.yaml").write_text(listed)
    keep(migrated_db, s3.url, old)
    before = set(s3.there)
    assert len(before) == 1
    package(new, "b")

    async def told(*args: object) -> Sound:
        await asyncio.to_thread(keep, migrated_db, s3.url, new)
        return SOUND

    with monkeypatch.context() as patch:
        patch.setattr(exact, "as_before", told)
        once(migrated_db, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM starter_files") == 1
    assert query_scalar(migrated_db, "SELECT max(title) FROM starter_files") == "b"
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    by_worker(migrated_db, s3.url, tidy)
    assert len(files(s3, str(places.SET))) == 1
    assert query_scalar(migrated_db, LEFT) == 0


def test_an_exact_file_of_the_set_comes_back_after_a_reinstall(
    migrated_db: str, s3: Double, quick: list[int], tmp_path: Path
) -> None:
    """The storage is wiped, in the very hour the first file was let lie: the package's
    own file comes under another name, nobody deletes it, and it is made exact again."""
    at = package(tmp_path / "set", "a")
    (at / "tracks" / "01.flac").unlink()
    (at / "tracks" / "01.mp3").write_bytes(song())
    listed = (at / "starter.yaml").read_text().replace("01.flac", "01.mp3")
    (at / "starter.yaml").write_text(listed)
    s3.looks = True
    keep(migrated_db, s3.url, at)
    grid(migrated_db, s3)
    name = "SELECT file_id::text FROM starter_files"
    made = query_scalar(migrated_db, name)
    assert made is not None
    keep(migrated_db, s3.url, at)  # nothing to put
    assert query_scalar(migrated_db, name) == made
    s3.there.clear()
    keep(migrated_db, s3.url, at)
    back = query_scalar(migrated_db, name)
    assert back not in (None, made)
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    by_worker(migrated_db, s3.url, tidy)
    assert files(s3, str(places.SET)) == {back: song()}
    assert query_scalar(migrated_db, "SELECT exact FROM starter_files") is None
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, "SELECT exact FROM starter_files") is True
    assert len(quick) == 1


def test_a_lost_file_of_the_set_is_not_called_lost(
    migrated_db: str, s3: Double, quick: list[int], tmp_path: Path
) -> None:
    s3.looks = True
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    there = dict(s3.there)
    s3.there.clear()
    once(migrated_db, s3)
    assert query_scalar(migrated_db, "SELECT grid FROM starter_files") is None
    s3.there.update(there)
    execute(migrated_db, "UPDATE starter_files SET grid_again_at = now()")
    once(migrated_db, s3)
    assert query_scalar(migrated_db, "SELECT exact FROM starter_files") is True


def test_a_name_that_waited_too_long_is_no_track(
    migrated_db: str, s3: Double, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one who sweeps may be at it this moment: the first file stays."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())

    async def told(*args: object) -> Sound:
        await asyncio.to_thread(
            execute, migrated_db, "UPDATE leftovers SET not_before = now()"
        )
        return SOUND

    monkeypatch.setattr(exact, "as_before", told)
    once(migrated_db, s3)
    assert of(migrated_db, number, "file_id") is None
    assert files(s3, mine)[number] == song()


def test_who_took_it_again_is_not_written_over(
    migrated_db: str, s3: Double, quick: list[int]
) -> None:
    """The lease ran out, another took the track: the first writes nothing of it."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song("flac"))

    async def run(own: Own) -> list[object]:
        one = await jobs.take(own, UUID(mine), UUID(number))
        assert one is not None
        await asyncio.to_thread(
            execute, migrated_db, "UPDATE tracks SET grid_again_at = now()"
        )
        two = await jobs.take(own, UUID(mine), UUID(number))
        assert two is not None
        assert two.tries == 2
        late: list[object] = [
            await jobs.settle(own, one, {"bpm": 1.0}, exact=True),
            await jobs.promise(own, one),
            await jobs.replace(own, one, UUID(int=1), 1, SOUND, {"bpm": 1.0}),
        ]
        await jobs.give_back(own, one, counted=False)
        assert await jobs.settle(own, two, {"bpm": 2.0}, exact=True)
        return late

    assert by_worker(migrated_db, s3.url, run) == [False, None, False]
    assert of(migrated_db, number, "grid->>'bpm'") == "2.0"


VERSION = "SELECT version FROM parties"
SHOWN = (
    "SELECT concat_ws(' ', p.version, t.grid->>'bpm', t.exact, t.file_id IS NOT NULL, "
    "t.sound_from) FROM tracks AS t JOIN parties AS p ON p.id = t.party_id"
)


def test_the_screen_is_told_all_at_once(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever looks at any moment finds the track as it was, or with its grid, its new
    file and the ends of its sound together, one version later."""
    mine = party(migrated_db)
    good(migrated_db, s3, mine, song())
    execute(migrated_db, "UPDATE tracks SET sound_from = 0.5")
    seen: list[object] = []
    over = threading.Event()

    def look() -> None:
        while not over.is_set():
            found = query_scalar(migrated_db, SHOWN)
            if found not in seen:
                seen.append(found)

    looking = threading.Thread(target=look)
    looking.start()
    grid(migrated_db, s3)
    time.sleep(0.2)
    over.set()
    looking.join()
    assert len(seen) == 2, seen
    assert seen[0] == "0 f 0.5"
    assert str(seen[1]).startswith("1 12")
    assert str(seen[1]).endswith(" t t 0")


def test_the_version_is_of_what_a_screen_mixes_by(
    migrated_db: str,
    s3: Double,
    quick: list[int],
    room: Disk,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A grid that waits for its file is one, its file another; no tempo is nothing, and
    neither is the same once more, nor a file of the set."""
    mine = party(migrated_db)
    good(migrated_db, s3, mine, song())
    room.there = 20 * GB
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, SHOWN) == "1 120.0 f 0"
    room.there = 100 * GB
    execute(migrated_db, "UPDATE tracks SET grid_again_at = now()")
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, SHOWN) == "2 120.0 t t 0"
    monkeypatch.setattr(jobs, "VERSION", 2)
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, VERSION) == 2
    assert len(quick) == 2

    async def none(*args: object) -> dict[str, object]:
        return judge.unsure(["x"])

    s3.looks = True
    keep(migrated_db, s3.url, package(tmp_path / "set", "a"))
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, VERSION) == 2
    monkeypatch.setattr(work, "listen", none)
    good(migrated_db, s3, mine, song("flac"))
    grid(migrated_db, s3)
    assert query_scalar(migrated_db, VERSION) == 2
    monkeypatch.setattr(jobs, "VERSION", 3)
    grid(migrated_db, s3)  # the one that had a tempo has none
    assert query_scalar(migrated_db, VERSION) == 3


def test_a_storage_that_falls_after_the_listening(
    migrated_db: str, s3: Double, quick: list[int]
) -> None:
    """The grid is kept, and only the file is tried again."""
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song())
    s3.puts = [(503, "SlowDown")]
    assert grid(migrated_db, s3) == 1
    assert query_scalar(migrated_db, SHOWN) == "1 120.0 f 0"
    assert of(migrated_db, number, "grid_tries") == 0
    s3.puts = []
    execute(migrated_db, "UPDATE tracks SET grid_again_at = now()")
    assert grid(migrated_db, s3) == 1
    assert query_scalar(migrated_db, SHOWN) == "2 120.0 t t 0"
    assert len(quick) == 1


def test_of_another_party_nothing_is_taken(migrated_db: str, s3: Double) -> None:
    """The party is in the query that takes, as everywhere."""
    mine, other = party(migrated_db), party(migrated_db)
    number = good(migrated_db, s3, mine, song("flac"))

    async def run(own: Own) -> object:
        return await jobs.take(own, UUID(other), UUID(number))

    assert by_worker(migrated_db, s3.url, run) is None


def test_removed_and_swept_at_once(migrated_db: str) -> None:
    """Two tracks are removed whose first files still lie, while ``worker`` is half-way
    through the same two, the lower number first. The rows lie the other way round, as
    a query with no order finds them: whoever took them so would hold the second and
    wait for the first, and the database would end one of the two."""
    mine = party(migrated_db)
    low, high = sorted(good(migrated_db, None, mine) for _ in range(2))
    execute(
        migrated_db,
        "UPDATE tracks SET file_id = gen_random_uuid()",
        *(
            f"INSERT INTO leftovers VALUES ('{each}', '{mine}', now(), '{each}')"  # noqa: S608
            for each in (high, low)
        ),
    )

    async def run(own: Own) -> None:
        async with own.sessions.begin() as session:
            await hold_leftovers(session, [UUID(low)])
            gone = asyncio.create_task(_removed(own, mine, None))
            await asyncio.sleep(0.5)
            assert not gone.done()
            await hold_leftovers(session, [UUID(high)])
        await gone

    by_worker(migrated_db, None, run)
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 0


def test_the_step_goes_down_and_up(clean_db: str) -> None:
    """Down: a replaced file of a host is lost and told so, one of the set comes back by
    itself, and nothing in the storage is forgotten. Up again all wait."""

    command.upgrade(alembic_config(), "head")
    mine = party(clean_db)
    kept, replaced = good(clean_db, None, mine), good(clean_db, None, mine)
    queued(clean_db, mine, [kept, replaced])
    execute(
        clean_db,
        "UPDATE tracks SET file_id = gen_random_uuid(), size = 60000000, "  # noqa: S608
        f"grid_version = 1, exact = true WHERE id = '{replaced}'",
        "INSERT INTO starter_files (id, sha256, size, title, artist, source, license, "
        "license_url, seconds, loudness, sound_from, sound_to, file_id) VALUES "
        "(gen_random_uuid(), 'x', 1, 't', 'a', 'https://x', 'CC0', 'https://x', 9, -9, "
        "0, 9, gen_random_uuid())",
        f"INSERT INTO leftovers SELECT id, '{places.SET}', now(), id "  # noqa: S608
        "FROM starter_files",
    )
    command.downgrade(alembic_config(), "0009")
    assert of(clean_db, replaced) == "lost"
    assert of(clean_db, kept) == "ok"
    assert query_scalar(clean_db, "SELECT count(*) FROM turns") == 1
    assert query_scalar(clean_db, LEFT) == 2
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT count(*) FROM tracks") == 2
    waits = "SELECT count(*) FROM tracks WHERE grid_version IS NULL AND exact IS NULL"
    assert query_scalar(clean_db, waits) == 2
