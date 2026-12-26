"""The beat grid: how it is measured, whose turn it is, and the file that takes the
place of another. The model is ``tiny.onnx`` (``tests/tunes.py``); the real one is asked
in ``probes/test_grid.py``, in the image."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from functools import cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.grid import beats, child, judge, listen
from app.grid.__main__ import WORDS, say, why_not
from app.grid.beats import RATE, NoModelError
from app.grid.model import check
from app.grid.work import measure_next
from app.music import places
from app.music.measure import caged, measure
from app.parties.locks import hold_party
from app.worker.__main__ import Own
from app.worker.work import measure_next as measure_loudness
from tests import tunes
from tests.conftest import BACKEND, execute, query_scalar
from tests.near import near
from tests.s3_double import Double, s3_double
from tests.test_cage import neighbour, state
from tests.tunes import TINY, encoded, evenly, tune
from tests.working import by_worker, of, party, track

__all__ = ["neighbour"]

GB = 2**30
SHOW = json.loads((BACKEND / "tests" / "grids.json").read_text(encoding="utf-8"))
LEFT = "SELECT count(*) FROM leftovers"
GRIDS = (
    "SELECT count(*) FROM tracks WHERE grid_version = 1 AND exact IS NOT NULL "
    "AND grid_again_at IS NULL AND grid_tries = 0"
)


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@cache
def song(kind: str = "mp3, variable", bpm: float = 124, seconds: float = 45) -> bytes:
    return encoded(tune(evenly(bpm, seconds), seconds), kind)


@cache
def noise(kind: str = "mp3") -> bytes:
    """With no beat."""
    return encoded(tune([], 20), kind)


GOOD = (
    "UPDATE tracks SET verdict = 'ok', loudness = -14, seconds = {1}, sound_from = 0, "
    "sound_to = {1}, size = {2}, sha256 = '{3}' WHERE id = '{0}'"
)


def good(
    database: str,
    s3: Double | None,
    mine: str,
    body: bytes | None = None,
    seconds: float = 45,
) -> str:
    """A track that ``worker`` has found good; its number."""
    number = track(database, s3, mine, body)
    mark = sha256((body or b"") + number.encode()).hexdigest()
    execute(database, GOOD.format(number, seconds, len(body or b"x"), mark))
    return number


async def _all(own: Own) -> int:
    taken = 0
    while await measure_next(own, TINY):
        taken += 1
    return taken


def grid(database: str, s3: Double) -> int:
    """What ``grid`` does till there is nothing to take; how many it took."""
    return by_worker(database, s3.url, _all)


def once(database: str, s3: Double) -> bool:
    return by_worker(database, s3.url, lambda own: measure_next(own, TINY))


def files(s3: Double, mine: str) -> dict[str, bytes]:
    where = f"/music/{mine}/"
    return {k.removeprefix(where): v for k, v in s3.there.items() if where in k}


# -- the numbers of the show -------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SHOW["by hand"]))
def test_the_formulas_are_those_of_the_show(name: str) -> None:
    """The beats are given, those of the tune to a fiftieth of a second, and the show's
    own code gave ``grids.json`` of the same (``ci/beat_model.py`` says how)."""
    beats_, downs, sound = tunes.by_hand(name)
    found = judge.judge(sound, beats_, downs)
    near(SHOW["by hand"][name], json.loads(json.dumps(found)))


def test_the_beats_are_those_of_the_tune() -> None:
    at = evenly(126, 70)
    sound = tune(at, 70, rate=RATE)
    found, downs = beats.beats_of(beats.load(TINY), sound)
    assert len(found) == len(at)
    assert np.abs(found - np.array(at)).max() < 0.03
    assert np.abs(downs - np.array(at[::4])).max() < 0.03


@pytest.mark.parametrize("frames", [40, 1487, 1488, 1489, 1501, 2990, 4000])
def test_a_long_sound_is_heard_by_pieces_as_one(frames: int) -> None:
    """Every frame is answered once, by a piece of it that is no edge."""
    heard = np.random.default_rng(1).random((frames, 128), dtype=np.float32)
    lengths = []

    def model(piece: beats.Singles) -> tuple[beats.Singles, beats.Singles]:
        lengths.append(len(piece))
        edges = np.full(len(piece), 99, dtype=np.float32)
        edges[6:-6] = piece[6:-6, 0]
        return edges, -edges

    beat, downbeat = beats._by_pieces(model, heard)
    assert (beat == heard[:, 0]).all()
    assert (downbeat == -beat).all()
    assert max(lengths) <= beats.PIECE


def test_a_beat_is_a_peak_and_neighbours_are_one() -> None:
    sure = np.full(60, -5, dtype=np.float32)
    sure[[5, 9, 20, 21, 40]] = [1, 2, 3, 3, -1]
    assert beats._peaks(sure).tolist() == [5 / 50, 9 / 50, 20.5 / 50]
    sure[[5, 8]] = [1, 2]  # three frames apart the surer is the beat
    assert 5 / 50 not in beats._peaks(sure).tolist()


def test_nothing_is_no_beat() -> None:
    for many in (0, 1, 512, 513, 5000):
        found = beats.beats_of(beats.load(TINY), np.zeros(many, dtype=np.float32))
        assert [len(each) for each in found] == [0, 0]
    assert judge.judge(np.zeros(9, dtype=np.float32), *found) == {
        "confidence": 0.0,
        "reasons": ["only 0 beats found"],
        "measures": {},
    }


# -- the model ---------------------------------------------------------------------


def test_a_model_is_the_one_or_there_is_none(tmp_path: Path) -> None:
    body = TINY.read_bytes()
    mine = sha256(body).hexdigest()
    check(TINY, mine)
    for spoiled in (body[:-1], b"", None):
        path = tmp_path / "model"
        path.unlink(missing_ok=True)
        if spoiled is not None:
            path.write_bytes(spoiled)
        with pytest.raises(NoModelError):
            check(path, mine)


def _says(tmp_path: Path, bias: float) -> Path:
    """The tiny model with another bias of its answers."""
    old, new = (np.array([x, x], dtype="<f4").tobytes() for x in (-0.6, bias))
    body = TINY.read_bytes()
    assert body.count(old) == 1
    path = tmp_path / "other.onnx"
    path.write_bytes(body.replace(old, new))
    return path


@pytest.mark.parametrize(
    ("bias", "why"), [(-1e6, "hears no beat"), (float("nan"), "does not answer")]
)
def test_a_model_that_answers_nothing_is_found_at_the_start(
    tmp_path: Path, bias: float, why: str
) -> None:
    path = _says(tmp_path, bias)
    mark = sha256(path.read_bytes()).hexdigest()
    assert why in str(asyncio.run(why_not(path, mark)))
    assert asyncio.run(why_not(TINY, sha256(TINY.read_bytes()).hexdigest())) is None


def test_a_file_that_is_no_model(tmp_path: Path) -> None:
    path = tmp_path / "noise.onnx"
    path.write_bytes(os.urandom(5000))
    mark = sha256(path.read_bytes()).hexdigest()
    assert "does not load" in str(asyncio.run(why_not(path, mark)))


def test_the_administrator_is_told(
    client_at_head: TestClient, migrated_db: str
) -> None:
    """Before what is said of the set; and nothing, when all is well."""
    execute(migrated_db, "UPDATE starter SET said = ARRAY['of the set']")

    def told() -> list[str]:
        found = client_at_head.get("/health").json()
        assert found["status"] == "ok"
        return list(found["warnings"])

    assert told() == ["of the set"]
    by_worker(migrated_db, None, lambda own: say(own, "the model is not read"))
    assert told() == [f"{WORDS}the model is not read", "of the set"]
    by_worker(migrated_db, None, lambda own: say(own, None))
    assert told() == ["of the set"]


def test_the_reason_is_found_among_what_the_library_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It writes to the same errors, before our word and after it."""
    noisy = (
        "import sys; print('[W:onnxruntime] a warning', file=sys.stderr); "
        "print('no model: it is another', file=sys.stderr); "
        "print('and more', file=sys.stderr); sys.exit(3)"
    )

    async def begun(*args: object, stdin: int, says: str = noisy) -> object:
        pipe = asyncio.subprocess.PIPE
        return await asyncio.create_subprocess_exec(
            *(sys.executable, "-c", says), stdin=stdin, stdout=pipe, stderr=pipe
        )

    monkeypatch.setattr(listen, "_child", begun)
    with pytest.raises(NoModelError, match=r"^it is another$"):
        asyncio.run(listen.try_out(TINY, 20))


def test_the_library_tells_nobody_of_itself(tmp_path: Path) -> None:
    """It keeps no number of the machine, which it does before it sends anything; left
    to itself it does, so there is what to forbid."""
    home = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache")}
    code = "from pathlib import Path; import sys; path = sys.argv[1]\n{}"
    ours = "from app.grid.beats import load; load(Path(path))"
    theirs = (
        "import onnxruntime; onnxruntime.InferenceSession("
        "path, providers=['CPUExecutionProvider'])"
    )
    kept = []
    for each in (ours, theirs):
        # With no network either: the second is not to tell anybody from a test.
        shut = f"from app.music import cage; cage.refuse(); {each}"
        subprocess.run(
            [sys.executable, "-c", code.format(shut), str(TINY)],
            cwd=BACKEND,
            env=home,
            check=True,
            capture_output=True,
        )
        kept.append([path for path in tmp_path.rglob("*") if path.is_file()])
    assert kept[0] == []
    assert kept[1] != []


def test_probe_MX_26_the_model_holds_nobody_back() -> None:
    """The same filter as of ``ffmpeg``, and its own limits: of the parent it changes
    nothing, of itself it may."""
    code = (
        "import os, resource as r\nfrom app.grid import child\n"
        "child._limits(os.getppid())\n"
        "os.sched_setaffinity(0, os.sched_getaffinity(0))\n"
        "r.setrlimit(r.RLIMIT_CORE, (0, 0))\n"
        "for do in (\n"
        "    lambda: r.prlimit(os.getppid(), r.RLIMIT_CPU, (7, 7)),\n"
        "    lambda: os.sched_setaffinity(os.getppid(), {0}),\n"
        "    lambda: os.setpriority(os.PRIO_PROCESS, os.getppid(), 19),\n"
        "    lambda: os.setpriority(os.PRIO_USER, 0, 19),\n"
        "):\n"
        "    try:\n        do()\n"
        "    except PermissionError:\n        print('no')"
    )
    before = state(os.getpid())
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True
    )
    assert done.stdout.split() == ["no"] * 4, done.stderr
    assert state(os.getpid()) == before


def test_probe_MX_26_a_model_with_no_choice_of_processors_finds_the_same() -> None:
    """The library gives its threads to processors, by 0 or by their own number, as it
    is built. Refused, it goes on: with as many threads, and to the same numbers."""
    code = (
        "import hashlib, sys\nfrom pathlib import Path\n"
        "import numpy as np\nfrom app.music import cage\n"
        "{}\n"
        "import onnxruntime\n"
        "options = onnxruntime.SessionOptions()\n"
        "options.intra_op_num_threads = 4\n"
        "model = onnxruntime.InferenceSession(\n"
        "    sys.argv[1], options, providers=['CPUExecutionProvider'])\n"
        "sound = np.random.default_rng(1).random((1, 1500, 128), dtype=np.float32)\n"
        "for found in model.run(None, {{'spect': sound}}):\n"
        "    print(hashlib.sha256(found.tobytes()).hexdigest())\n"
        "print(len(list(Path('/proc/self/task').iterdir())))"
    )
    said = [
        subprocess.run(
            [sys.executable, "-c", code.format(first), str(TINY)],
            cwd=BACKEND,
            env={"ORT_DISABLE_TELEMETRY": "1"},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        for first in (
            "",
            "cage.refuse()",
            "cage.REFUSED['sched_setaffinity'] = 203; cage.refuse()",
        )
    ]
    assert len(said[0]) == 3
    assert int(said[0][-1]) >= 4
    assert said[0] == said[1] == said[2]


def test_the_process_of_the_model_has_no_network() -> None:
    code = (
        "import os, socket\nfrom app.grid import child\n"
        "socket.socket().close()\nprint('before')\n"
        "child._limits(os.getppid())\n"
        "for kind in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):\n"
        "    try:\n        socket.socket(kind)\n"
        "    except PermissionError:\n        print('no')"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True
    )
    assert done.stdout.split() == ["before", "no", "no", "no"], done.stderr


# -- the process of the model ------------------------------------------------------


def test_the_process_has_no_secret_and_has_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "invented-secret")
    seen: dict[str, str] = {}

    async def run() -> None:
        reads, writes = os.pipe()
        process = await listen._child(TINY, stdin=reads)
        where = Path(f"/proc/{process.pid}")
        for _ in range(200):
            seen["limits"] = (where / "limits").read_text()
            if f"{child.MEMORY}" in seen["limits"]:
                break
            await asyncio.sleep(0.02)
        seen["environ"] = (where / "environ").read_text()
        seen["score"] = (where / "oom_score_adj").read_text().strip()
        seen["nice"] = (where / "stat").read_text().rsplit(")", 1)[1].split()[16]
        os.close(reads)
        os.close(writes)
        await listen._over(process)

    asyncio.run(run())
    assert "invented-secret" not in seen["environ"]
    assert "OPENBLAS_NUM_THREADS=1" in seen["environ"]
    assert (seen["score"], seen["nice"]) == ("1000", "19")
    size = [line for line in seen["limits"].splitlines() if "address space" in line]
    assert str(child.MEMORY) in size[0]


def test_the_process_dies_with_whoever_began_it(tmp_path: Path) -> None:
    code = (
        "import asyncio, os\nfrom app.grid import listen\n"
        "from tests.tunes import TINY\n"
        "async def run():\n    r, w = os.pipe()\n"
        "    p = await listen._child(TINY, stdin=r)\n    print(p.pid, flush=True)\n"
        "    await asyncio.sleep(60)\nasyncio.run(run())"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", code], cwd=BACKEND, stdout=subprocess.PIPE
    )
    assert parent.stdout is not None
    pid = int(parent.stdout.readline())
    limits = Path(f"/proc/{pid}/limits")
    for _ in range(200):
        if str(child.MEMORY) in limits.read_text():
            break
        subprocess.run(["sleep", "0.02"], check=True)
    parent.kill()
    parent.wait()
    for _ in range(100):
        state = Path(f"/proc/{pid}/stat")
        if not state.exists() or ") Z" in state.read_text():
            return
        subprocess.run(["sleep", "0.05"], check=True)
    raise AssertionError("it lives")


def test_of_a_long_track_the_beginning_is_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An hour is ten minutes of samples, and no more is even decoded."""
    said = []

    def told(*command: str) -> tuple[str, ...]:
        said.append(command)
        return caged(*command)

    monkeypatch.setattr(listen, "caged", told)
    with TemporaryFile() as file:
        file.write(song("flac"))
        asyncio.run(listen.listen(file, TINY, 60))
    (command,) = said
    assert command[command.index("-t") + 1] == "600"
    assert child.SECONDS_MOST == 600


# -- the way of a track ------------------------------------------------------------


def test_a_track_has_its_grid(migrated_db: str, s3: Double) -> None:
    mine = party(migrated_db)
    sure = good(migrated_db, s3, mine, song("flac"))
    none = good(migrated_db, s3, mine, noise("flac"), 20)
    assert grid(migrated_db, s3) == 2
    found = of(migrated_db, sure, "grid")
    assert isinstance(found, dict)
    assert found["bpm"] == pytest.approx(124, abs=0.02)
    assert found["inBorders"]
    assert found["outBorders"]
    assert found["reasons"] == []
    unsure = of(migrated_db, none, "grid")
    assert isinstance(unsure, dict)
    assert "bpm" not in unsure
    assert unsure["reasons"]
    assert query_scalar(migrated_db, GRIDS) == 2
    assert of(migrated_db, sure, "file_id") is None
    assert not grid(migrated_db, s3)


EXACT = {
    "m4a": True,
    "flac": True,
    "opus": True,
    "ogg": False,
}


@pytest.mark.parametrize("kind", sorted(EXACT))
def test_what_chrome_seeks_in_is_left_as_it_is(
    migrated_db: str, s3: Double, kind: str
) -> None:
    mine = party(migrated_db)
    number = good(migrated_db, s3, mine, song(kind))
    grid(migrated_db, s3)
    assert of(migrated_db, number, "exact") is EXACT[kind]
    assert files(s3, mine) == {number: song(kind)}
    assert query_scalar(migrated_db, LEFT) == 0


@pytest.mark.parametrize("kind", ["mp3", "mp3, variable", "mp3, no header", "aac"])
def test_another_file_takes_its_place(migrated_db: str, s3: Double, kind: str) -> None:
    """The track has the new one; the first is let lie an hour and goes; the loudness
    and the ends of the sound are the same; the same upload is known as before."""
    body = song(kind)
    mine = party(migrated_db)
    number = track(migrated_db, s3, mine, body)
    execute(
        migrated_db,
        f"UPDATE tracks SET sha256 = '{sha256(body).hexdigest()}' "  # noqa: S608
        f"WHERE id = '{number}'",
    )
    by_worker(migrated_db, s3.url, measure_loudness)
    assert grid(migrated_db, s3) == 1
    name = str(of(migrated_db, number, "file_id"))
    assert set(files(s3, mine)) == {number, name}
    made = files(s3, mine)[name]
    assert of(migrated_db, number, "exact") is True
    assert of(migrated_db, number, "size") == len(made)
    assert s3.types[-2:] == ["audio/mp4", None]  # written, then read back
    assert query_scalar(migrated_db, LEFT) == 1
    row = (
        "SELECT track_id::text = was::text AND extract(epoch FROM not_before - now()) "
        "BETWEEN 3600 AND 3900 FROM leftovers"
    )
    assert query_scalar(migrated_db, row) is True

    async def again(own: Own) -> object:
        async with own.sessions.begin() as session:
            held = await hold_party(session, UUID(mine), owner_id=None)
            assert held is not None
            mark = sha256(body).hexdigest()
            asked = {"name": "x", "size": len(body), "sha256": mark}
            return await places.take(held, **asked, disk_is_low=False)  # type: ignore[arg-type]

    assert by_worker(migrated_db, s3.url, again) is places.Refusal.TWICE
    heard = [
        round(float(str(of(migrated_db, number, each))), 3)
        for each in ("seconds", "loudness", "sound_from", "sound_to")
    ]
    with TemporaryFile() as file:
        file.write(made)
        sound = asyncio.run(measure(file, 60))
    assert not isinstance(sound, str)
    after = [sound.seconds, sound.loudness, sound.starts, sound.ends]
    assert after == pytest.approx(heard, abs=0.025)
