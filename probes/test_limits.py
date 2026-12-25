"""Probes of MX-19 on a server: the cage of ``ffmpeg`` in the container docker makes,
with the kernel there is; and a disk that ends and is free again."""

from uuid import UUID

import pytest

from probes.chain import Chain
from probes.test_music import ask_place, new_party, said, tracks
from probes.test_signin import Browser
from probes.test_worker import measured, send, sound, verdicts
from probes.track import content

SECRET = "invented-secret-of-a-neighbour"  # noqa: S105


@pytest.fixture
def owner(chain: Chain) -> Browser:
    browser = Browser(chain)
    browser.sign_in("7000000019.Invented-Vera")
    return browser


LOOK = """
import os, sys
for pid in sys.argv[1:]:
    for name, how in (("environ", os.O_RDONLY), ("mem", os.O_RDWR)):
        try:
            file = os.open(f"/proc/{pid}/{name}", how)
            known = how == os.O_RDONLY and b"invented-secret" in os.read(file, 2**20)
            print(name, "opened", known)
        except OSError as error:
            print(name, type(error).__name__)
"""
# A process beside, as the healthcheck is: with the environment of the container.
FROM_THE_CAGE = """
import os, subprocess, sys
from app.music import cage
look = {look!r}
secret = {{"SECRET": {secret!r}, **os.environ}}
beside = subprocess.Popen(
    [sys.executable, "-c", "import time; print(flush=True); time.sleep(60)"],
    env=secret, stdout=subprocess.PIPE,
)
beside.stdout.readline()
pids = ["{pid}", str(beside.pid)]
command = [sys.executable, "-I", "-S", cage.__file__, str(os.getpid())]
print("free", flush=True)
subprocess.run([sys.executable, "-c", look, "self"], env=secret, check=True)
print("caged", flush=True)
subprocess.run([*command, sys.executable, "-I", "-S", "-c", look, *pids], check=True)
beside.kill()
"""


def test_probe_MX_19_nothing_is_read_from_the_cage(
    chain: Chain, owner: Browser
) -> None:
    """Neither the worker nor a process beside it: the environment of both has every
    secret of the service. Out of the cage a process reads itself the same way, so
    the way is good.
    The worker measures all the same, and says of no layer that it is not there."""
    assert "worker.no_cage" not in chain.log("worker"), chain.log("worker")[-2000:]
    code = FROM_THE_CAGE.format(look=LOOK, secret=SECRET, pid=chain.worker_pid)
    free, caged = chain.in_worker(code).split("caged\n")
    assert "environ opened True" in free
    assert caged.split() == ["environ", "PermissionError", "mem", "PermissionError"] * 2
    party = new_party(owner)
    track = send(chain, owner, party, sound(8))
    assert measured(owner, party) == {track: "ok"}


def test_probe_MX_19_the_disk_is_full(chain: Chain, owner: Browser) -> None:
    """Under ten gigabytes no file is taken and the administrator is told; the rest of
    it works, what is there is measured. There is room again, and files are taken."""
    party = new_party(owner)
    before = send(chain, owner, party, sound(8))
    chain.fill_disk()
    try:
        body = content(UUID(int=19), 5000)
        asked = ask_place(owner, party, body)
        assert asked.status == 422, asked.body
        error = said(asked)["error"]
        assert isinstance(error, dict)
        assert error["fields"] == {"file": "no_disk"}
        health = chain.health()
        assert health["status"] == "ok"
        warnings = health["warnings"]
        assert isinstance(warnings, list)
        assert warnings[0].startswith("Under 10 GB of the disk is free")
        assert measured(owner, party) == {before: "ok"}
        assert len(tracks(owner, party)) == 1
    finally:
        chain.free_disk()
    after = send(chain, owner, party, sound(9))
    assert set(verdicts(owner, party)) == {before, after}
