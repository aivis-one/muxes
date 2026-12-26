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
    and the one that was in its hands too, when its lease is out."""
    party = new_party(owner)
    chain.kill_worker()
    made = [send(chain, owner, party, sound(LONG_S - number)) for number in range(3)]
    mine = f"party_id = '{party}'"
    taken = f"SELECT count(*) FROM tracks WHERE {mine} AND again_at IS NOT NULL"  # noqa: S608
    chain.start_worker()
    until(lambda: chain.sql(taken) != "0")
    chain.kill_worker()
    held = int(chain.sql(taken))
    assert held in (1, 2)
    chain.start_worker()
    until(lambda: list(verdicts(owner, party).values()).count("ok") == 3 - held)
    chain.sql(f"UPDATE tracks SET again_at = now() WHERE {mine}")  # noqa: S608
    assert measured(owner, party) == dict.fromkeys(made, "ok")
    tries = chain.sql(f"SELECT sum(tries) FROM tracks WHERE {mine}")  # noqa: S608
    assert int(tries) == 3 + held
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
    long = send(chain, owner, party, sound(LONG_S))
    taken = f"SELECT count(*) FROM tracks WHERE id = '{long}' AND tries > 0"  # noqa: S608
    until(lambda: chain.sql(taken) == "1")
    assert owner.ask("DELETE", f"{PARTIES}/{party}/tracks/{long}").status == 204
    after = send(chain, owner, party, sound(8))
    assert measured(owner, party) == {after: "ok"}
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
