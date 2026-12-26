"""Probes of MX-8 on a server: the worker in its container, with the ``ffmpeg`` of the
image, in the cage that docker lets it have, with the real storage and database.

Its waits are the product's own: it looks for a track every two seconds, tidies every
minute and when it starts, and after a failure waits longer and longer. A probe that
needs the term of a lease or of a party out moves the moment in the database."""

import io
import json
import math
import time
import wave
from collections.abc import Callable
from uuid import UUID

import pytest

from probes.chain import Chain
from probes.test_music import (
    FRAME,
    NAME,
    PARTIES,
    new_party,
    party_form,
    place,
    said,
    tracks,
)
from probes.test_signin import Browser
from probes.track import content

RATE = 8000
SECOND = bytes(
    128 + int(90 * math.sin(2 * math.pi * 440 * at / RATE)) for at in range(RATE)
)
QUIET = bytes([128]) * RATE
LONG_S = 6000
"""Some 48 MB: the program is busy with it for a second or more."""
NOISE = FRAME * 3 + content(UUID(int=8), 200_000)
"""It begins as an mp3, and no more of it plays."""


def sound(seconds: int, second: bytes = SECOND) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(1)
        out.setframerate(RATE)
        out.writeframes(second * seconds)
    return file.getvalue()


@pytest.fixture
def owner(chain: Chain) -> Browser:
    browser = Browser(chain)
    browser.sign_in("7000000008.Invented-Olga")
    return browser


def send(chain: Chain, owner: Browser, party: str, body: bytes) -> str:
    """A file of the page, all its way; the number of the track."""
    kind = {"Content-Type": "application/octet-stream"}
    sent = chain.ask("PUT", place(owner, party, body), owner.headers | kind, body)
    assert sent.status == 200, sent.body
    return str(said(sent)["id"])


def until(true: Callable[[], bool], seconds: float = 60) -> None:
    deadline = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < deadline
        time.sleep(0.2)


def verdicts(owner: Browser, party: str) -> dict[str, object]:
    return {str(each["id"]): each["verdict"] for each in tracks(owner, party)}


def measured(owner: Browser, party: str, seconds: float = 60) -> dict[str, object]:
    """What became of every track of the party, once all are looked at."""
    until(lambda: None not in verdicts(owner, party).values(), seconds)
    return verdicts(owner, party)


def there(chain: Chain, party: str, track: str) -> int:
    """What the storage answers for the file."""
    return chain.ask("GET", chain.link(UUID(party), UUID(track))).status


def left(chain: Chain) -> str:
    return chain.sql("SELECT count(*) FROM leftovers")


FFMPEG = """
import os, pathlib, signal, time
def running():
    found = set()
    for each in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if b"/ffmpeg-" in each.read_bytes().split(b"\\0")[0]:
                found.add(int(each.parent.name))
        except OSError:  # it is over
            pass
    return found
"""
CATCH = """
import asyncio, asyncpg
async def give():
    database = os.environ["DATABASE_URL"].replace("+asyncpg", "")
    connection = await asyncpg.connect(database)
    now = "UPDATE tracks SET again_at = NULL WHERE party_id = $1"
    await connection.execute(now, party)
    await connection.close()
asyncio.run(give())
caught, deadline = set(), time.monotonic() + 60
while len(caught) < many and time.monotonic() < deadline:
    for each in running() - caught:
        os.kill(each, signal.SIGSTOP)
        caught.add(each)
    time.sleep(0.005)
print(len(caught))
"""
"""It gives the tracks of a party, and stops each ``ffmpeg`` as soon as it is there."""
LET_GO = """
for each in running():
    os.kill(each, signal.SIGCONT)
"""


def in_the_middle(
    chain: Chain, owner: Browser, party: str, lengths: list[int], many: int
) -> list[str]:
    """Tracks of a party, ``many`` of them being measured now, for as long as a probe
    needs: ``ffmpeg`` stands still in the middle of a file.

    Whoever starts the worker hears of it some six seconds later (``--wait``), and three
    tracks may be done by then. So it is given nothing before it is up and somebody
    beside it looks for ``ffmpeg``, two hundred times a second."""
    chain.kill_worker()
    made = [send(chain, owner, party, sound(each)) for each in lengths]
    chain.sql(
        "UPDATE tracks SET again_at = now() + interval '1 hour' "  # noqa: S608
        f"WHERE party_id = '{party}'"
    )
    chain.start_worker()
    given = f"party, many = {party!r}, {many}\n"
    assert chain.in_worker(FFMPEG + given + CATCH) == str(many)
    return made


def test_probe_MX_8_a_track_is_measured(chain: Chain, owner: Browser) -> None:
    """The list says so; the database has all of it. The first word to say here is
    whether docker lets the worker shut ``ffmpeg`` in: it says so itself."""
    assert "worker.no_cage" not in chain.log("worker")
    party = new_party(owner)
    track = send(chain, owner, party, sound(8, QUIET))
    assert measured(owner, party) == {track: "silent"}
    whole = SECOND * 7 + QUIET * 2
    track = send(chain, owner, party, sound(1, QUIET + whole))
    assert measured(owner, party)[track] == "ok"
    (view,) = [each for each in tracks(owner, party) if each["id"] == track]
    assert view["seconds"] == 10
    row = chain.sql(
        "SELECT json_build_array(loudness, sound_from, sound_to) "  # noqa: S608
        f"FROM tracks WHERE id = '{track}'"
    )
    loudness, begins, ends = json.loads(row)
    assert -9 < loudness < -5
    assert begins == pytest.approx(1, abs=0.05)
    assert ends == pytest.approx(8, abs=0.05)


def test_probe_MX_8_killed_in_the_middle(chain: Chain, owner: Browser) -> None:
    """Killed outright while it measures: after the start every track is measured, once,
    and the two that were in its hands too, when their lease is out."""
    party = new_party(owner)
    lengths = [LONG_S - number for number in range(3)]
    made = in_the_middle(chain, owner, party, lengths, 2)
    chain.kill_worker()
    mine = f"party_id = '{party}'"
    taken = f"SELECT count(*) FROM tracks WHERE {mine} AND again_at IS NOT NULL"  # noqa: S608
    assert chain.sql(taken) == "2"
    assert verdicts(owner, party) == dict.fromkeys(made)
    chain.start_worker()
    until(lambda: list(verdicts(owner, party).values()).count("ok") == 1)
    chain.sql(f"UPDATE tracks SET again_at = now() WHERE {mine}")  # noqa: S608
    assert measured(owner, party) == dict.fromkeys(made, "ok")
    tries = chain.sql(f"SELECT sum(tries) FROM tracks WHERE {mine}")  # noqa: S608
    assert int(tries) == 3 + 2
    log = chain.log("worker")
    for track in made:
        told = [line for line in log.splitlines() if track in line]
        assert len(told) == 1  # nothing of it was written by whoever was killed


def test_probe_MX_8_what_is_no_sound_is_named(chain: Chain, owner: Browser) -> None:
    """Each by its own word, and the track after them is measured."""
    party = new_party(owner)
    bodies = {
        "unplayable": NOISE,
        "silent": sound(8, QUIET),
        "short": sound(2),
        "ok": sound(8),
    }
    made = {send(chain, owner, party, body): word for word, body in bodies.items()}
    assert measured(owner, party) == made
    for service in ("app", "worker"):
        log = chain.log(service)
        assert NAME not in log
        assert "X-Amz-Signature" not in log


def test_probe_MX_8_a_party_goes_on_or_its_music_goes(
    chain: Chain, owner: Browser
) -> None:
    """Two parties whose term is out: the one made longer before the worker came to
    it keeps its music; the other is closed, its files gone, and is only deleted."""
    kept, closed = new_party(owner), new_party(owner)
    made = {each: send(chain, owner, each, sound(8)) for each in (kept, closed)}
    for each in made:
        assert set(measured(owner, each).values()) == {"ok"}
    chain.kill_worker()
    for each, term in ((kept, "29 days 23 hours"), (closed, "30 days")):
        chain.sql(
            f"UPDATE parties SET ends_at = now() - interval '{term}', "  # noqa: S608
            f"starts_at = now() - interval '{term}' - interval '2 hours' "
            f"WHERE id = '{each}'"
        )
    longer = owner.ask("PUT", f"{PARTIES}/{kept}", party_form())
    assert (longer.status, said(longer)["state"]) == (200, "upcoming")
    refused = owner.ask("PUT", f"{PARTIES}/{closed}", party_form())
    assert refused.status == 409
    chain.start_worker()
    until(lambda: there(chain, closed, made[closed]) == 404)
    assert tracks(owner, closed) == []
    assert said(owner.ask("GET", f"{PARTIES}/{closed}"))["state"] == "closed"
    assert there(chain, kept, made[kept]) == 200
    assert verdicts(owner, kept) == {made[kept]: "ok"}
    until(lambda: left(chain) == "0")
    assert owner.ask("DELETE", f"{PARTIES}/{closed}").status == 204


def test_probe_MX_8_a_track_goes_while_it_is_measured(
    chain: Chain, owner: Browser
) -> None:
    """Removed by the owner in the middle: it is answered at once, stays removed,
    and the next one is measured."""
    party = new_party(owner)
    (long,) = in_the_middle(chain, owner, party, [LONG_S], 1)
    assert owner.ask("DELETE", f"{PARTIES}/{party}/tracks/{long}").status == 204
    after = send(chain, owner, party, sound(8))
    assert measured(owner, party) == {after: "ok"}
    chain.in_worker(FFMPEG + LET_GO)
    until(lambda: long in chain.log("worker"))
    (told,) = [line for line in chain.log("worker").splitlines() if long in line]
    assert "gone meanwhile" in told  # it was measured to its end, and for nothing
    until(lambda: there(chain, party, long) == 404)
    until(lambda: left(chain) == "0")


def test_probe_MX_8_the_storage_was_down(chain: Chain, owner: Browser) -> None:
    """Nothing is lost by it and nothing blamed: the track is measured and the files
    of a party removed meanwhile go, both by themselves once it is back. Changed by
    MX-19: the track rests, and the loop does not wait."""
    party, gone = new_party(owner), new_party(owner)
    chain.kill_worker()
    track = send(chain, owner, party, sound(8))
    old = send(chain, owner, gone, sound(8))
    chain.stop_storage()
    told = chain.log("worker").count("music.not_given")
    chain.start_worker()
    assert owner.ask("DELETE", f"{PARTIES}/{gone}").status == 204
    until(lambda: chain.log("worker").count("music.not_given") > told)
    assert verdicts(owner, party) == {track: None}
    assert left(chain) == "1"
    chain.start_storage()
    assert measured(owner, party, 180) == {track: "ok"}
    until(lambda: left(chain) == "0", 180)
    assert there(chain, gone, old) == 404
    tries = chain.sql(f"SELECT tries FROM tracks WHERE id = '{track}'")  # noqa: S608
    assert tries == "1"


FOR_EVER = f"""
import asyncio, os, pathlib, tempfile, time, wave
from app.music import measure
def running():
    found = []
    for each in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
        try:
            found.append(each.read_bytes())
        except OSError:
            pass
    return sum(b"/ffmpeg-" in line.split(b"\\0")[0] for line in found)
async def main():
    with tempfile.TemporaryFile() as file:
        with wave.open(file, "wb") as out:
            out.setparams((1, 1, {RATE}, 0, "NONE", ""))
            out.writeframes(bytes(range(100, 150)) * {RATE * LONG_S // 50})
        task = asyncio.create_task(measure.measure(file, 0.7))
        await asyncio.sleep(0.4)
        seen = running()
        try:
            await task
            word = "measured"
        except measure.RefusedError:
            word = "refused"
    print(word, seen, running(), os.listdir("/tmp"))
asyncio.run(main())
"""


def test_probe_MX_8_a_file_that_takes_for_ever(chain: Chain, owner: Browser) -> None:
    """Longer than it has: the program is stopped, and neither a process nor a file of
    it is left. The code is the image's, in the worker's own container; the limit
    alone is of the probe, for the product's is three minutes."""
    party = new_party(owner)
    send(chain, owner, party, sound(8))
    measured(owner, party)  # the worker itself has nothing to do now
    assert chain.in_worker(FOR_EVER) == "refused 1 0 ['muxes-worker.alive']"
