"""The probes of MX-10 on a server: a party that plays, from the button of the cabinet
to the sound of the next track, in Chrome, through both proxies and the real storage."""

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from probes.brand import word
from probes.chain import FRONTEND, Chain
from probes.laptop import Chrome, Laptop, chrome
from probes.test_music import PARTIES, said
from probes.test_signin import Browser
from probes.test_starter import SET, clear, package
from probes.test_worker import SECOND, measured, send, sound, until

PAGE = f"https://{FRONTEND}"
START, STATUS = ".screen-start", ".screen-page p"


@pytest.fixture(scope="module")
def running(chain: Chain) -> Iterator[Chrome]:
    with chrome(chain) as found:
        yield found


@pytest.fixture
def owner(chain: Chain) -> Iterator[Browser]:
    browser = Browser(chain)
    browser.sign_in("7000000010.Invented-Yana")
    yield browser
    clear(chain)


def music(number: int, seconds: int) -> bytes:
    """A sound of so many seconds, no two alike."""
    return sound(seconds, bytes([number, *SECOND[1:]]))


def new_party(owner: Browser) -> str:
    """One that goes on now."""
    now = datetime.now(UTC)
    starts, ends = (
        (now + timedelta(hours=ahead)).strftime("%Y-%m-%dT%H:%M") for ahead in (-1, 5)
    )
    form = {"name": "x", "zone": "UTC", "starts": starts, "ends": ends}
    body = json.dumps({**form, "attempt": str(uuid4())}).encode()
    made = owner.ask("POST", PARTIES, body)
    assert made.status == 201, made.body
    return str(said(made)["id"])


def link(owner: Browser, party: str) -> str:
    """What the button that copies the link gives."""
    given = owner.ask("POST", f"{PARTIES}/{party}/screens")
    assert given.status == 201
    return f"{PAGE}/screen#{said(given)['token']}"


class Queue:
    """What the server takes for playing."""

    def __init__(self, chain: Chain, party: str) -> None:
        self._chain, self._of = chain, f"party_id = '{party}'"
        self._party = party

    def playing(self) -> str:
        """The number of the playing; empty -- none."""
        return self._chain.sql(f"SELECT play FROM playing WHERE {self._of}")  # noqa: S608

    def track(self) -> str:
        return self._chain.sql(f"SELECT track_id FROM playing WHERE {self._of}")  # noqa: S608

    def second(self) -> float:
        found = self._chain.sql(f"SELECT second FROM playing WHERE {self._of}")  # noqa: S608
        return float(found or 0)

    def heard(self) -> int:
        heard = f"SELECT count(*) FROM turns WHERE heard AND {self._of}"  # noqa: S608
        return int(self._chain.sql(heard))

    def skip(self) -> None:
        """What the press of the remote does (``probes/test_remote.py`` presses it)."""
        self._chain.sql(
            f"UPDATE playing SET skip = true WHERE {self._of}; "  # noqa: S608
            f"UPDATE parties SET version = version + 1 WHERE id = '{self._party}'"
        )


def begins(laptop: Laptop, queue: Queue) -> None:
    """The one press, and the sound: the clock of the screen goes."""
    was = queue.playing()
    until(lambda: laptop.ask("sees", selector=START) is True)
    until(lambda: laptop.text(".screen-next") not in ("", f"{word('screen_next')}: —"))
    laptop.press(START)
    until(lambda: laptop.second() >= 1, 60)
    assert was or queue.playing()


def test_probe_MX_10_the_whole_way(
    chain: Chain, running: Chrome, owner: Browser, tmp_path: Path
) -> None:
    """The owner's cabinet, the button, the screen; every track sounds, one of the
    starter set among them, whose file is the set's; "skip"; another laptop by the
    link; the page loaded again; and the links taken back."""
    party = new_party(owner)
    queue = Queue(chain, party)
    own = {send(chain, owner, party, music(each, 24)) for each in (1, 2)}
    chain.mount_starter(package(tmp_path / "set", [music(3, 24)]))
    count = "SELECT count(*) FROM starter_files WHERE place IS NOT NULL"
    until(lambda: chain.sql(count) == "1")
    assert owner.ask("POST", f"{PARTIES}/{party}/starter").status in (200, 201)
    verdicts = measured(owner, party)
    assert set(verdicts.values()) == {"ok"}
    (of_the_set,) = set(verdicts) - own

    cabinet = Laptop(running, "cabinet", owner)
    cabinet.go(f"{PAGE}/parties/{party}")
    cabinet.press('[data-test="screen-open"]', tab=True)
    until(lambda: cabinet.address() == f"{PAGE}/screen/{party}")
    assert cabinet.ask("run", code="document.cookie") == ""
    begins(cabinet, queue)
    # each of the three: by itself, and then by the command
    sounded = {queue.track()}
    first = queue.playing()
    until(lambda: queue.playing() != first, 40)
    sounded.add(queue.track())
    second = queue.playing()
    queue.skip()
    until(lambda: queue.playing() != second, 15)
    sounded.add(queue.track())
    assert sounded == set(verdicts)
    assert of_the_set in sounded
    assert f"/music/{SET}/" in chain.log("frontend")

    # another laptop, which nobody is signed in to
    hall = Laptop(running, "hall", None)
    hall.go(link(owner, party))
    until(lambda: hall.address() == f"{PAGE}/screen/{party}")
    begins(hall, queue)
    until(lambda: word("screen_elsewhere") in cabinet.text(STATUS), 5)
    assert cabinet.ask("sees", selector=".screen") is False
    until(lambda: queue.second() >= 5, 20)
    # loaded again: one press, and it goes on from where it was
    playing, at = queue.playing(), queue.second()
    hall.ask("reload")
    until(lambda: hall.ask("sees", selector=START) is True)
    hall.press(START)
    until(lambda: hall.second() >= at, 5)
    assert queue.playing() == playing

    assert owner.ask("DELETE", f"{PARTIES}/{party}/screens").status == 204
    until(lambda: word("screen_revoked") in hall.text(STATUS), 5)
    for laptop in (cabinet, hall):
        assert "uncaught" not in laptop.said()
        laptop.ask("close")


def test_probe_MX_10_the_app_restarts_under_a_track(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    """The sound goes on, its clock never back; the next track comes and the server
    knows. Then the same with no network at all, for longer than a track."""
    party = new_party(owner)
    queue = Queue(chain, party)
    for each in (4, 5, 6, 7):
        send(chain, owner, party, music(each, 30))
    measured(owner, party)
    laptop = Laptop(running, "restart", None)
    laptop.go(link(owner, party))
    begins(laptop, queue)
    playing, title = queue.playing(), laptop.text(".screen-current")
    before = laptop.second()
    begun = time.monotonic()
    chain.restart_app()
    took = time.monotonic() - begun
    if laptop.text(".screen-current") == title:
        assert laptop.second() >= before + int(took) - 2
    else:
        assert laptop.second() >= 0
    until(lambda: queue.playing() != playing, 60)
    log = chain.log("app")
    assert "Cancel" not in log
    assert '"event": "request.failed"' not in log.rpartition("Shutting down")[2]

    until(lambda: queue.second() >= 5, 30)
    laptop.ask("offline", yes=True)
    playing, heard = queue.playing(), queue.heard()
    time.sleep(35)
    assert laptop.second() >= 0
    assert queue.playing() == playing
    laptop.ask("offline", yes=False)
    until(lambda: queue.playing() != playing, 20)
    assert queue.heard() > heard
    laptop.ask("close")


def test_probe_MX_10_no_secret_in_the_logs(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    """Neither the pass, nor its cookie, nor the signature of a link; the pass is not in
    the log of the machine's nginx either. The pair: the requests are there."""
    party = new_party(owner)
    queue = Queue(chain, party)
    send(chain, owner, party, music(8, 20))
    measured(owner, party)
    where = link(owner, party)
    token = where.partition("#")[2]
    laptop = Laptop(running, "logs", None)
    laptop.go(where)
    begins(laptop, queue)
    until(lambda: queue.second() >= 5, 20)
    logs = {name: chain.log(name) for name in ("app", "frontend", "edge")}
    for name, log in logs.items():
        assert token not in log, name
    for name in ("app", "frontend"):
        assert "Signature" not in logs[name], name
        assert "X-Amz" not in logs[name], name
    assert f"/api/v1/screens/{party}/events" in logs["app"]
    assert f"/music/{party}/" in logs["frontend"]
    console = laptop.said()
    assert token not in console
    assert "Signature" not in console
    laptop.ask("close")
