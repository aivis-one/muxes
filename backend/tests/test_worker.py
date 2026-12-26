"""The process beside ``app``: it starts, works, and stops however it is stopped."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from app.core.storage import StorageError
from app.music import places
from app.worker import pulse, work
from app.worker.pulse import STALE_S, STUCK, Loop, Pulse, is_alive
from tests.conftest import (
    BACKEND,
    COMMIT,
    COMMS_TOKEN,
    RELEASE,
    STORAGE_ENV,
    UNREACHABLE_PORT,
    execute,
    query_scalar,
)
from tests.heard import heard
from tests.music import known
from tests.s3_double import Double, s3_double
from tests.working import by_worker, of, party, track

GOOD = heard("flac", 6)
# Something to do before the process: what it is started with is not of the product.
PLANT = "from app.worker import __main__ as m\n{}\nraise SystemExit(m.main())"


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@pytest.fixture(autouse=True)
def alone() -> Iterator[None]:
    """The file of the pulse is the container's own, and here every test's."""
    pulse.ALIVE.unlink(missing_ok=True)
    yield
    pulse.ALIVE.unlink(missing_ok=True)


@contextmanager
def worker(
    log: Path, database: str, storage: str, plant: str | None = None
) -> Iterator[subprocess.Popen[bytes]]:
    """The command of compose with the environment of compose, or the same with
    ``plant`` done before it."""
    env = {
        **STORAGE_ENV,
        "STORAGE_ENDPOINT": storage,
        "DATABASE_URL": database,
        "COMMS_API_URL": f"http://127.0.0.1:{UNREACHABLE_PORT}",
        "COMMS_SERVICE_TOKEN": COMMS_TOKEN,
        "LLM_ENABLED": "false",
        "COMMS_EVENTS_URL": f"redis://127.0.0.1:{UNREACHABLE_PORT}/0",
        "PRIMER_RELEASE": RELEASE,
        "PRIMER_COMMIT": COMMIT,
        "PATH": "",
    }
    what = ["-m", "app.worker"] if plant is None else ["-c", PLANT.format(plant)]
    with log.open("ab") as out:
        running = subprocess.Popen(
            [sys.executable, *what], cwd=BACKEND, env=env, stdout=out, stderr=out
        )
        try:
            yield running
        finally:
            running.kill()
            running.wait()


def until(true: Callable[[], bool], seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def events(log: Path) -> list[str]:
    """Every line is JSON, whatever happened; the events of them."""
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    return [line["event"] for line in lines if "event" in line]


def test_it_measures_tidies_and_stops(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Asked to stop with nothing to do it ends at once, by its own will."""
    log = tmp_path / "log"
    mine = party(migrated_db)
    made = [track(migrated_db, s3, mine, GOOD) for _ in range(3)]
    track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"), b"old")
    with worker(log, migrated_db, s3.url) as running:
        until(lambda: all(of(migrated_db, each) == "ok" for each in made))
        until(lambda: known(migrated_db, s3) == (3, 0, 3))
        assert is_alive()
        later = track(migrated_db, s3, mine, GOOD)  # it looks for more by itself
        until(lambda: of(migrated_db, later) == "ok")
        running.send_signal(signal.SIGTERM)
        assert running.wait(5) == 0
    told = events(log)
    assert told[0] == "worker.started"
    assert told[-1] == "worker.stopped"
    assert told.count("music.measured") == 4


HANG = """
import asyncio
from app.worker import work
async def hang(*args): await asyncio.sleep(1000)
work.measure = hang
"""


def test_asked_to_stop_it_gives_the_tracks_back(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """In the middle of two: they are free at once, their tries uncounted."""
    log = tmp_path / "log"
    mine = party(migrated_db)
    made = [track(migrated_db, s3, mine, GOOD) for _ in range(2)]
    taken = "SELECT count(*) FROM tracks WHERE again_at IS NOT NULL"
    with worker(log, migrated_db, s3.url, HANG) as running:
        until(lambda: query_scalar(migrated_db, taken) == 2)
        running.send_signal(signal.SIGTERM)
        assert running.wait(10) == 0
    assert query_scalar(migrated_db, taken) == 0
    assert query_scalar(migrated_db, "SELECT sum(tries) FROM tracks") == 0
    with worker(log, migrated_db, s3.url):
        until(lambda: all(of(migrated_db, each) == "ok" for each in made))


def test_killed_it_leaves_them_to_the_next(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Once the lease is out, and not before; each is measured, once."""
    log = tmp_path / "log"
    mine = party(migrated_db)
    made = [track(migrated_db, s3, mine, GOOD) for _ in range(3)]
    taken = "SELECT count(*) FROM tracks WHERE again_at IS NOT NULL"
    with worker(log, migrated_db, s3.url, HANG):
        until(lambda: query_scalar(migrated_db, taken) == 2)
    with worker(log, migrated_db, s3.url):
        until(lambda: of(migrated_db, made[2]) == "ok")
        time.sleep(2 * work.IDLE_S)
        assert [of(migrated_db, each) for each in made] == [None, None, "ok"]
        execute(migrated_db, "UPDATE tracks SET again_at = now() WHERE verdict IS NULL")
        until(lambda: all(of(migrated_db, each) == "ok" for each in made))
    assert events(log).count("music.measured") == 3
    assert [of(migrated_db, each, "tries") for each in made] == [2, 2, 1]


def test_a_schema_of_another_code_is_not_touched(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    log = tmp_path / "log"
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    execute(migrated_db, "UPDATE alembic_version SET version_num = '0004'")
    with worker(log, migrated_db, s3.url) as running:
        assert running.wait(20) == 1
    assert events(log) == ["worker.failed"]
    assert of(migrated_db, mine, "tries") == 0


def test_without_the_cage_it_says_so_and_does_the_rest(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Nothing is measured, nothing is blamed on a file, and old music still goes."""
    log = tmp_path / "log"
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"), b"old")
    broken = tmp_path / "cage.py"
    broken.write_text("raise SystemExit(97)")
    plant = f"from app.music import cage; cage.__file__ = {str(broken)!r}"
    with worker(log, migrated_db, s3.url, plant) as running:
        until(lambda: known(migrated_db, s3) == (1, 0, 1))
        time.sleep(2 * work.IDLE_S)
        assert is_alive()
        assert running.poll() is None
    told = events(log)
    assert told[:2] == ["worker.no_cage", "worker.started"]
    assert "music.measured" not in told
    assert of(migrated_db, mine, "tries || coalesce(verdict, '-')") == "0-"


def test_a_stuck_one_ends_itself(migrated_db: str, s3: Double, tmp_path: Path) -> None:
    """A loop that holds the whole process: nothing in it can tell of that but a
    thread. The process ends, and not well, so that it is started again."""
    log = tmp_path / "log"
    track(migrated_db, s3, party(migrated_db), GOOD)
    plant = (
        "import time\n"
        "from app.worker import work, pulse\n"
        "async def stuck(*args): time.sleep(1000)\n"
        "work.measure = stuck\n"
        "m.MEASURE_BOUND_S = 3\n"
        "pulse.TICK_S = 0.2"
    )
    with worker(log, migrated_db, s3.url, plant) as running:
        assert running.wait(20) == STUCK
    assert events(log)[-1] == "worker.stuck"


def test_what_nobody_expected_ends_it(
    migrated_db: str, s3: Double, tmp_path: Path
) -> None:
    """Not a loop of three quietly gone: the process, and the try is counted."""
    log = tmp_path / "log"
    mine = track(migrated_db, s3, party(migrated_db), GOOD)
    plant = (
        "from app.worker import work\n"
        "async def fail(*args): raise ValueError('Zyx')\n"
        "work.measure = fail"
    )
    with worker(log, migrated_db, s3.url, plant) as running:
        assert running.wait(20) == 1
    assert events(log)[-1] == "worker.failed"
    assert "Zyx" not in log.read_text()
    assert of(migrated_db, mine, "tries || (again_at IS NULL)::text") == "1true"


# -- the loops ---------------------------------------------------------------------


def test_a_loop_waits_longer_and_longer_and_starts_afresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Five seconds, twice as long each time, five minutes at most; once it went
    well, five seconds again."""
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)
        if len(waited) == 11:
            raise EOFError

    async def act() -> float:
        if len(waited) == 9:
            return 2.0
        raise StorageError("down")

    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(EOFError):
        asyncio.run(work.turn(Loop("x", 1), act))
    assert waited == [5, 10, 20, 40, 80, 160, 300, 300, 300, 2, 5]


def test_a_silent_storage_is_a_pause(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A minute of rest after a pass, though a file of it did not go; a failure after
    one that was cut short."""
    mine = party(migrated_db, "-31 days", "-30 days")
    s3.bad.add(f"/music/{mine}/{track(migrated_db, s3, mine, b'old')}")
    assert by_worker(migrated_db, s3.url, lambda own: work.tidying(own)()) == 60
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    monkeypatch.setattr(places, "FAILURES_S", 0.0001)
    with pytest.raises(StorageError):
        by_worker(migrated_db, s3.url, lambda own: work.tidying(own)())


def test_a_loop_is_late_only_past_its_word(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    loop = Loop("x", 10)
    now[0] = 110
    assert not loop.is_late()
    now[0] = 111
    assert loop.is_late()
    loop.rest(300)  # it sleeps by its own will, however long
    now[0] = 111 + 310
    assert not loop.is_late()
    loop.step()
    now[0] += 11
    assert loop.is_late()


def test_the_healthcheck(tmp_path: Path) -> None:
    """No file -- not started; an old one -- nobody touches it; the process of a
    container before leaves none behind."""
    alive = tmp_path / "alive"
    assert not is_alive(alive)
    alive.touch()
    assert is_alive(alive)
    old = time.time() - STALE_S - 1
    os.utime(alive, (old, old))
    assert not is_alive(alive)
    beats = Pulse([Loop("x", 60)], alive)
    beats.start()
    until(lambda: is_alive(alive))
    beats.stop()

    for touch, code in ((False, 1), (True, 0)):
        if touch:
            pulse.ALIVE.touch()
        command = [sys.executable, "-m", "app.worker.pulse"]
        done = subprocess.run(command, cwd=BACKEND, env={}, check=False)
        assert done.returncode == code
