"""The probes of MX-20 on a server: the brand is gone and back under a cabinet and a
screen that are open, and a word is changed by a release of the brand alone."""

import json
import shutil
import subprocess
from pathlib import Path

from ci.clone_packages import clone

from probes.brand import brand, word
from probes.chain import Chain
from probes.laptop import Chrome, Laptop
from probes.test_remote import SEEN_S, at, evening
from probes.test_screen import PAGE, begins, link, owner, running
from probes.test_signin import Browser
from probes.test_worker import until

__all__ = ["owner", "running"]

UNREAD = at("unread")


def test_probe_MX_20_the_brand_is_gone_and_back_under_an_open_page(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    party, queue = evening(chain, owner, range(40, 43))
    cabinet = Laptop(running, "cabinet", owner)
    cabinet.go(f"{PAGE}/parties/{party}")
    until(lambda: cabinet.text("h1") == word("title"))
    hall = Laptop(running, "hall", None)
    hall.go(link(owner, party))
    begins(hall, queue)
    try:
        chain.mount_brand(None)
        since = hall.second()
        # what is open has its words, and the music goes on
        until(lambda: hall.second() > since + 3, SEEN_S)
        assert cabinet.text("h1") == word("title")
        cabinet.ask("reload")
        until(lambda: cabinet.ask("sees", selector=UNREAD) is True, SEEN_S)
        assert cabinet.text("body").strip() == cabinet.text(UNREAD)
    finally:
        chain.mount_brand(brand())
    until(lambda: cabinet.text("h1") == word("title"), 70)  # by itself
    assert cabinet.ask("sees", selector=UNREAD) is False
    assert queue.playing() != ""
    for each in (cabinet, hall):
        assert "uncaught" not in each.said()
        each.ask("close")


def _git(at_: Path, *args: str) -> str:
    who = ("-c", "user.name=probe", "-c", "user.email=probe@probe")
    done = subprocess.run(
        ["git", "-C", str(at_), *who, *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def test_probe_MX_20_a_new_word_needs_no_build(
    chain: Chain, running: Chrome, owner: Browser, tmp_path: Path
) -> None:
    """One word is changed in the brand, a tag is made, the server takes the tag; the
    page that is open has the old word until it is loaded again."""
    repository, tag, new = tmp_path / "brand", "v99.0.0", "A word of the probe"
    shutil.copytree(brand(), repository, ignore=shutil.ignore_patterns(".git"))
    file = repository / "texts" / "ui" / "ru.json"
    text = file.read_text(encoding="utf-8")
    line = f'"new_party": {json.dumps(word("new_party"), ensure_ascii=False)}'
    assert text.count(line) == 1
    file.write_text(text.replace(line, f'"new_party": "{new}"'), encoding="utf-8")
    _git(repository, "init", "-q")
    _git(repository, "add", ".")
    _git(repository, "commit", "-qm", "a new word")
    _git(repository, "tag", tag)
    taken = tmp_path / "taken"
    head = _git(repository, "rev-parse", "HEAD")
    assert clone(repository.as_uri(), tag, head, taken) == []

    cabinet = Laptop(running, "words", owner)
    cabinet.go(f"{PAGE}/")
    until(lambda: word("new_party") in cabinet.text("body"))
    try:
        chain.mount_brand(taken)
        assert word("new_party") in cabinet.text("body")
        cabinet.ask("reload")
        until(lambda: new in cabinet.text("body"), SEEN_S)
        assert word("new_party") not in cabinet.text("body")
    finally:
        chain.mount_brand(brand())
    cabinet.ask("close")
