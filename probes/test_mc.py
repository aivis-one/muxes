"""The probe of MX-14 on a server: the fly speaks of the track that sounds, on the one
screen that has the show, and is silent while the owner rehearses midnight."""

import time

from probes.chain import Chain
from probes.laptop import Chrome, Laptop
from probes.test_remote import at, evening, off, telephone
from probes.test_screen import begins, link, owner, running
from probes.test_signin import Browser
from probes.test_worker import until

__all__ = ["owner", "running"]

BUBBLE, WORDS = ".screen-bubble", ".screen-words"


def speaks(screen: Laptop) -> bool:
    return screen.ask("sees", selector=BUBBLE) is True


def test_probe_MX_14_one_speaks_and_not_at_the_rehearsal(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    party, queue = evening(chain, owner, range(40, 43))
    chain.sql("UPDATE tracks SET title = title || ' www.example.com'")
    phone = telephone(running, "phone of the fly", owner, party)
    first = Laptop(running, "first", None)
    first.go(link(owner, party))
    begins(first, queue)
    until(lambda: speaks(first), 5)
    words = first.text(WORDS)
    assert "Probe 4" in words
    assert "www" not in words
    assert "www" in first.text(".screen-current")

    # another laptop takes the show, and the word with it
    second = Laptop(running, "second", None)
    second.go(link(owner, party))
    begins(second, queue)
    until(lambda: first.ask("sees", selector=".screen") is False, 5)
    assert not speaks(first)

    # pressed on the telephone while there is a bubble
    phone.press(at("skip"))
    until(lambda: speaks(second), 40)
    until(lambda: not off(phone, "rehearse"), 10)
    phone.press(at("rehearse"))
    phone.press(at("rehearse-yes"))
    until(lambda: second.ask("sees", selector=".mn") is True, 30)
    began = time.monotonic()
    while second.ask("sees", selector=".mn") is True:
        assert not speaks(second)
        assert time.monotonic() - began < 90
        time.sleep(0.2)
    until(lambda: speaks(second), 90)
    for each in (first, second, phone):
        assert "uncaught" not in each.said()
        each.ask("close")
