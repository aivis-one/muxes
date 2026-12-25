"""Probes of MX-21 on a server: the image with the model measures the tunes of the
backend's tests beside ``app``, ``worker`` and the database, and puts a file Chrome can
seek in into the place of one it cannot.

One evening is measured once, and all of them look at it: a track is half a minute."""

import json
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest
from tests import tunes
from tests.near import near

from app.grid.beats import Singles
from probes.chain import Chain
from probes.docker import ROOT
from probes.test_limits import FROM_THE_CAGE, LOOK, SECRET
from probes.test_music import PARTIES, new_party
from probes.test_signin import Browser
from probes.test_worker import measured, send, sound, until

SHOW = json.loads((ROOT / "backend" / "tests" / "grids.json").read_text())
HISS = "mp3 with a hiss"
"""Loud and quiet by turns: its bitrate varies, and its every moment is its own."""


@pytest.fixture(scope="module")
def chain(
    backend_runtime: str,
    backend_grid: str,
    frontend_runtime: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Chain]:
    """The server, with ``grid`` on it."""
    at = tmp_path_factory.mktemp("grid")
    made = Chain(at, backend_runtime, frontend_runtime, backend_grid)
    try:
        made.up()
        yield made
    finally:
        made.down()


@pytest.fixture(scope="module")
def owner(chain: Chain) -> Browser:
    browser = Browser(chain)
    browser.sign_in("7000000021.Invented-Rita")
    return browser


def hissing() -> bytes:
    made = tunes.every()["steady"].at(tunes.RATE)
    at = np.arange(len(made)) / tunes.RATE
    noise = np.random.default_rng(7).standard_normal(len(made))
    loud = np.where(at % 16 < 8, 0.05, 0.005)
    whole = (made * 0.6 + noise * loud).astype(np.float32)
    return tunes.encoded(whole, "mp3, variable")


@dataclass
class Evening:
    party: str
    tracks: dict[str, str] = field(default_factory=dict)
    answers: list[float] = field(default_factory=list)
    """Seconds ``app`` took, the database asked, while the model worked."""
    memory: list[int] = field(default_factory=list)
    new_plays: float = 0
    """Seconds from the upload of one more track till it is good to play."""


def _waits(chain: Chain, party: str) -> int:
    waits = f"party_id = '{party}' AND verdict = 'ok' AND exact IS NULL"
    return int(chain.sql(f"SELECT count(*) FROM tracks WHERE {waits}"))  # noqa: S608


@pytest.fixture(scope="module")
def evening(chain: Chain, owner: Browser) -> Evening:
    here = Evening(new_party(owner))
    for name, tune in tunes.every().items():
        body = tunes.encoded(tune.at(tunes.RATE), "flac")
        here.tracks[name] = send(chain, owner, here.party, body)
    here.tracks[HISS] = send(chain, owner, here.party, hissing())
    until(lambda: _busy(chain), 120)
    began = time.monotonic()
    new = send(chain, owner, here.party, sound(8))
    until(lambda: measured(owner, here.party)[new] == "ok", 60)
    here.new_plays = time.monotonic() - began
    over = threading.Event()

    def watch() -> None:
        while not over.wait(1):
            with suppress(RuntimeError):
                here.memory.append(chain.memory("grid"))

    watching = threading.Thread(target=watch)
    watching.start()
    try:
        deadline = time.monotonic() + 1500
        while _waits(chain, here.party):
            assert time.monotonic() < deadline, chain.log("grid")[-3000:]
            asked = time.monotonic()
            assert owner.ask("GET", f"{PARTIES}/{here.party}").status == 200
            here.answers.append(time.monotonic() - asked)
            time.sleep(0.5)
    finally:
        over.set()
        watching.join()
    return here


def _busy(chain: Chain) -> bool:
    """The model is at work this moment."""
    code = (
        "from pathlib import Path\n"
        "found = 0\n"
        "for each in Path('/proc').glob('[0-9]*/cmdline'):\n"
        "    try:\n"
        "        found += b'app.grid.child' in each.read_bytes().split(bytes(1))\n"
        "    except OSError:\n"
        "        pass\n"
        "print(found)"
    )
    return chain.in_grid(code) != "0"


def _grid(chain: Chain, track: str) -> object:
    row = chain.sql(f"SELECT grid FROM tracks WHERE id = '{track}'")  # noqa: S608
    return json.loads(row) if row else None


def test_probe_MX_21_as_the_show_measures(chain: Chain, evening: Evening) -> None:
    """Every number is the one the code of the show gives for the same sound, with the
    authors' own model in its own library (``ci/beat_model.py``)."""
    log = chain.log("grid")
    assert "grid.off" not in log, log[-3000:]
    for name, show in SHOW["by the model"].items():
        near(show, _grid(chain, evening.tracks[name]), name)


def test_probe_MX_21_the_server_answers(chain: Chain, evening: Evening) -> None:
    """While the model works ``app`` answers as ever, a new track is measured by
    ``worker`` and plays, and the memory has its end."""
    answers = sorted(evening.answers)
    assert len(answers) > 50
    assert answers[len(answers) * 95 // 100] < 0.5, answers[-10:]
    assert evening.new_plays < 20
    assert max(evening.memory) < 2.5 * 2**30
    until(lambda: not _busy(chain), 60)
    until(lambda: chain.memory("grid") < 0.5 * 2**30, 60)


SEEKS = (7.3, 31.9, 48.05, 63.8, 77.7, 90.2, 101.2, 130.5, 150.4, 171.0)


def _off(samples: list[float], whole: Singles, near_s: float) -> tuple[float, float]:
    """The second of ``whole`` the samples are of, and how like them it is there."""
    mine = np.array(samples)
    start = max(0, int((near_s - 3) * tunes.RATE))
    part = whole[start : int((near_s + 6) * tunes.RATE)].astype(np.float64)
    size = 1 << int(np.ceil(np.log2(len(part) + len(mine))))
    spectra = np.fft.rfft(part, size) * np.conj(np.fft.rfft(mine, size))
    alike = np.fft.irfft(spectra, size)[: len(part) - len(mine)]
    power = np.concatenate([[0], np.cumsum(part**2)])
    power = power[len(mine) :][: len(alike)] - power[: len(alike)]
    alike /= np.sqrt(power * (mine**2).sum()) + 1e-9
    best = int(np.argmax(alike))
    return (start + best) / tunes.RATE, float(alike[best])


def _errors(found: list[list[object]], whole: Singles) -> list[float]:
    """Milliseconds between ``currentTime`` and what sounds; a thousand -- not there."""
    errors = []
    for place, frame, samples, clocks in found:
        at, alike = _off(samples, whole, float(str(place)))  # type: ignore[arg-type]
        heard = [
            at + clock - float(str(frame)) / tunes.RATE - current
            for current, clock in clocks  # type: ignore[attr-defined]
        ]
        errors.append(float(np.median(heard)) * 1000 if alike > 0.6 else 1000.0)
    return errors


def test_probe_MX_21_a_seek_is_exact(
    chain: Chain, evening: Evening, tmp_path: Path
) -> None:
    """Ten places in the file as it was uploaded and in the one that took its place, in
    Chrome, against what ``ffmpeg`` decodes of the first, which the grid is of."""
    track = evening.tracks[HISS]
    row = f"FROM tracks WHERE id = '{track}'"
    assert chain.sql(f"SELECT exact {row}") == "t"
    name = chain.sql(f"SELECT file_id {row}")
    bodies = {}
    for file, number in (("was.mp3", track), ("is.mp4", name)):
        got = chain.ask("GET", chain.link(UUID(evening.party), UUID(number)))
        assert got.status == 200
        bodies[file] = got.body
        (tmp_path / file).write_bytes(got.body)
    assert bodies["was.mp3"] == hissing()  # it lies there for who holds its link
    whole = tunes.decoded(bodies["was.mp3"])
    script, places = ROOT / "probes" / "seek.mjs", ",".join(map(str, SEEKS))
    done = subprocess.run(
        ["node", script, tmp_path, ROOT / "frontend", places, *bodies],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout)
    was, now = (_errors(found[each], whole) for each in bodies)
    assert max(map(abs, was)) > 50, was
    assert max(map(abs, now)) < 5, (was, now)


def test_probe_MX_21_nothing_is_read_from_the_cage(
    chain: Chain, evening: Evening
) -> None:
    """The cage of ``ffmpeg`` in the container of ``grid``, whose environment has the
    same secrets; the process of the model is given none of them."""
    del evening
    code = FROM_THE_CAGE.format(look=LOOK, secret=SECRET, pid=chain.grid_pid)
    free, caged = chain.in_grid(code).split("caged\n")
    assert "environ opened True" in free
    assert caged.split() == ["environ", "PermissionError", "mem", "PermissionError"] * 2
    given = (
        "import asyncio, os; from pathlib import Path; from app.grid import listen\n"
        "from app.grid.model import MODEL\n"
        "async def run():\n"
        "    r, w = os.pipe(); p = await listen._child(MODEL, stdin=r)\n"
        "    await asyncio.sleep(0.5)\n"
        "    print(sorted(e.split('=')[0] for e in\n"
        "        Path(f'/proc/{p.pid}/environ').read_text().split(chr(0)) if e))\n"
        "    await listen._over(p)\n"
        "asyncio.run(run())"
    )
    names = chain.in_grid(given)
    assert names == "['OPENBLAS_NUM_THREADS', 'PYTHONDONTWRITEBYTECODE']"
