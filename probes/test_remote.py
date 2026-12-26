"""The probes of MX-12 on a server: the owner with a telephone, and the screen the show
goes on, both in Chrome. What is pressed on the one is seen on the other."""

import time
from collections import deque
from collections.abc import Callable
from statistics import median

from probes.brand import word
from probes.chain import Chain
from probes.laptop import Chrome, Laptop
from probes.test_music import PARTIES
from probes.test_screen import (
    PAGE,
    START,
    Queue,
    begins,
    link,
    music,
    new_party,
    owner,
    running,
)
from probes.test_signin import Browser
from probes.test_worker import measured, send, until

__all__ = ["owner", "running"]

SEEN_S = 10
"""The three seconds of the card are held in ``backend/tests/test_remote_screen.py``;
this machine draws a picture without a graphics card meanwhile."""
DRAWN_S = 40
"""The same for a picture without a graphics card, some frames a second."""
DIMMER = 10
"""With the light of the club off the golden hall loses fourteen at the least of the sum
of its three colours; by itself that sum goes up and down by nine."""

SKIP = """fetch('{url}', {{
    method: 'POST',
    credentials: 'include',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ play: '{play}' }}),
}}).then(async (answer) => (await answer.json()).word)"""


def at(name: str) -> str:
    return f'[data-test="{name}"]'


def choice(group: str, name: str) -> str:
    return f"{at(group)} button:text-is('{name}')"


def is_chosen(phone: Laptop, group: str, name: str) -> bool:
    """As the server has it: a press that did not come there is not shown."""
    chosen = f'{choice(group, name)}[aria-pressed="true"]'
    return phone.ask("sees", selector=chosen) is True


def evening(chain: Chain, owner: Browser, tracks: range) -> tuple[str, Queue]:
    """A party with tracks of a minute, each with a name of its own."""
    party = new_party(owner)
    for each in tracks:
        track = send(chain, owner, party, music(each, 60))
        chain.sql(f"UPDATE tracks SET title = 'Probe {each}' WHERE id = '{track}'")  # noqa: S608
    assert set(measured(owner, party).values()) == {"ok"}
    return party, Queue(chain, party)


def telephone(running: Chrome, name: str, owner: Browser, party: str) -> Laptop:
    phone = Laptop(running, name, owner)
    phone.go(f"{PAGE}/parties/{party}")
    until(lambda: phone.text(at("remote-screen")) != "")
    return phone


def words(screen: Laptop, selector: str) -> str:
    """Of a screen that is busy with its picture, and answers now and then."""
    deadline = time.monotonic() + 30
    while not (found := screen.text(selector)):
        assert time.monotonic() < deadline, selector
        time.sleep(0.2)
    return found


def off(phone: Laptop, name: str) -> bool:
    return phone.ask("run", code=f"document.querySelector('{at(name)}').disabled") is (
        True
    )


def colours(screen: Laptop) -> tuple[int, int, int]:
    found = screen.ask("colour")
    assert isinstance(found, list)
    red, green, blue = found
    return red, green, blue


def warmth(screen: Laptop) -> int:
    """The golden hall has some sixty, the winter some fifteen below nothing."""
    red, _, blue = colours(screen)
    return red - blue


def is_golden(screen: Laptop) -> bool:
    return warmth(screen) > 30


def level(screen: Laptop, name: str, true: Callable[[float], bool]) -> float:
    """How light the screen is, the sum of its three colours, when it is ``true`` of it:
    the middle one of the last five pictures, so that no flash and no dark moment
    decides. A picture with the words of the fly is not counted: her white bubble adds
    some forty for seven seconds. All that was seen is printed."""
    begun = time.monotonic()
    last: deque[int] = deque(maxlen=5)

    def there() -> bool:
        speaks = screen.ask("sees", selector=".screen-bubble")
        seen = sum(colours(screen))
        speaks = speaks or screen.ask("sees", selector=".screen-bubble")
        if not speaks:
            last.append(seen)
        said = ", the fly speaks" if speaks else ""
        print(f"{name}, {time.monotonic() - begun:.1f} s: {seen}{said}")
        return len(last) == 5 and true(median(last))

    until(there, 2 * DRAWN_S)
    print(f"{name}: {median(last)}")
    return median(last)


def test_probe_MX_12_every_button_is_seen_on_the_screen(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    """And that no press is made for nobody: the remote knows if there is a screen, and
    if the show is begun. The look outlives ``app`` and the page of the screen."""
    party, queue = evening(chain, owner, range(20, 26))
    phone = telephone(running, "phone", owner, party)
    assert phone.text(at("remote-screen")) == word("remote_none")
    assert off(phone, "rehearse")
    hall = Laptop(running, "stage", None, picture=True)
    hall.go(link(owner, party))
    until(lambda: hall.ask("sees", selector=START) is True, 120)
    until(lambda: phone.text(at("remote-screen")) == word("remote_open"), 10)
    assert off(phone, "rehearse")
    begins(hall, queue)
    until(lambda: phone.text(at("remote-screen")) == word("remote_on"), 10)
    until(lambda: phone.text(at("now-title")) == words(hall, ".screen-current"), 10)
    until(lambda: phone.text(at("now-time")) not in ("", "0:00"), 15)

    # skip
    first = queue.playing()
    phone.press(at("skip"))
    until(lambda: queue.playing() not in ("", first), SEEN_S)
    assert queue.heard() == 2
    until(lambda: phone.text(at("now-title")) == words(hall, ".screen-current"), 10)
    # shuffle: an order may come out the same, so until it does not
    was = words(hall, ".screen-next")
    for _ in range(12):
        phone.press(at("shuffle"))
        pressed = time.monotonic()
        while (
            words(hall, ".screen-next") == was and time.monotonic() - pressed < SEEN_S
        ):
            time.sleep(0.2)
        if words(hall, ".screen-next") != was:
            break
    assert words(hall, ".screen-next") != was
    coming = words(phone, f"{at('next')} .title")
    assert words(hall, ".screen-next") == f"{word('screen_next')}: {coming}"

    # the look and the light
    assert warmth(hall) < 15
    phone.press(choice("looks", word("look_golden")))
    until(lambda: is_chosen(phone, "looks", word("look_golden")), SEEN_S)
    until(lambda: is_golden(hall), DRAWN_S)
    time.sleep(3)  # one look goes over into the other
    lit = level(hall, "the club", lambda _: True)
    phone.press(choice("lights", word("light_off")))
    until(lambda: is_chosen(phone, "lights", word("light_off")), SEEN_S)
    level(hall, "no club", lambda now: now < lit - DIMMER)

    # the rehearsal: asked about once more, and one for however many presses
    phone.press(at("rehearse"))
    phone.press(at("rehearse-yes"))
    until(lambda: phone.text(at("rehearse-said")) == word("rehearse_on"), SEEN_S)
    assert off(phone, "rehearse")
    # and on the screen it is the scene itself: the count, the year, and the music again
    until(lambda: hall.ask("sees", selector=".mn-digit") is True, 30)
    until(lambda: hall.ask("sees", selector=".mn-greet") is True, 30)
    assert phone.text(at("remote-screen")) == word("remote_on")
    until(lambda: hall.ask("sees", selector=".mn") is False, 60)
    stood = words(hall, ".screen-clock")
    until(lambda: words(hall, ".screen-clock") != stood, 20)
    assert phone.text(at("rehearse-said")) == word("rehearse_on")

    # everything begins anew, and looks as it did
    chain.restart_app()
    hall.ask("reload")
    until(lambda: hall.ask("sees", selector=START) is True, 120)
    hall.press(START)
    until(lambda: words(hall, ".screen-clock")[:4] not in ("0:00", ""), 60)
    until(lambda: is_golden(hall), DRAWN_S)
    # an old scene does not begin after a restart: the remote knows of none
    until(lambda: phone.text(at("rehearse-said")) == word("rehearse_hint"), 15)
    for each in (phone, hall):
        assert "uncaught" not in each.said()
        each.ask("close")


def test_probe_MX_12_a_command_to_a_screen_with_no_network(
    chain: Chain, running: Chrome, owner: Browser
) -> None:
    """From two tabs, twice from each. The network comes back, and it is done once."""
    party, queue = evening(chain, owner, range(30, 34))
    hall = Laptop(running, "offline", None)
    hall.go(link(owner, party))
    begins(hall, queue)
    tabs = [telephone(running, f"tab {each}", owner, party) for each in (1, 2)]
    for tab in tabs:
        until(lambda tab=tab: not off(tab, "skip"), 10)  # type: ignore[misc]
    first = queue.playing()
    hall.ask("offline", yes=True)
    tabs[0].press(at("skip"))
    until(lambda: tabs[0].text(at("skip")).strip() == word("remote_skipping"), 10)
    # what the button sends, as a network that repeats and as a tab that is old
    code = SKIP.format(url=f"{PARTIES}/{party}/remote/skip", play=first)
    said = [tab.ask("run", code=code) for tab in tabs for _ in range(2)]
    assert said == ["passed"] * 4
    time.sleep(5)
    assert (queue.playing(), queue.heard()) == (first, 1)
    hall.ask("offline", yes=False)
    until(lambda: queue.playing() not in ("", first), 30)
    second = queue.playing()
    assert tabs[1].ask("run", code=code) == "passed"  # late
    _stays(lambda: (queue.playing(), queue.heard()) == (second, 2), 6)
    for each in (hall, *tabs):
        assert "uncaught" not in each.said()
        each.ask("close")


def _stays(true: Callable[[], bool], seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        assert true()
        time.sleep(0.5)
