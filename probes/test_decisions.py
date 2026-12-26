"""Probes of MX-16 on a server: the host decides on the track of a guest, in the chat
with the bot. comms itself, the real storage, the screen in Chrome, and a stand-in of
Telegram behind them (``probes/comms.py``)."""

import json
import time
from collections.abc import Iterator

import pytest

from probes.brand import word
from probes.chain import Chain
from probes.comms import Bot, Shown
from probes.laptop import Chrome, Laptop, chrome
from probes.test_guests import ask, letter, until
from probes.test_music import PARTIES
from probes.test_remote import at
from probes.test_screen import PAGE, Queue, begins, link, music, new_party
from probes.test_signin import Browser
from probes.test_worker import measured, send

GUEST, OTHER, HOST = 7000000161, 7000000162, 7000000163
YES, NO = letter("ask.new", "buttons.yes"), letter("ask.new", "buttons.no")


@pytest.fixture(scope="module")
def running(chain: Chain) -> Iterator[Chrome]:
    with chrome(chain) as found:
        yield found


@pytest.fixture
def owner(chain: Chain, bot: Bot) -> Iterator[Browser]:
    browser = Browser(chain)
    browser.sign_in(f"{HOST}.Invented-Host")
    bot.says(HOST, text="/start")
    yield browser
    bot.refuse()


def comes(chain: Chain, bot: Bot, party: str, who: int, name: str) -> None:
    code = ask(chain, "guest_code", "parties", f"id = '{party}'")
    before = len(bot.chat(who))
    bot.says(who, name=name, text=f"/start {code}")
    until(lambda: len(bot.chat(who)) > before)


def shown(bot: Bot, track: str, name: str) -> Shown:
    """The message to the host about the track, once it says what ``name`` does."""
    begins_so = letter(name, "title", track=track, length="0:06", most="200").strip()

    def there() -> Shown | None:
        found = [each for each in bot.chat(HOST) if track in each.text]
        good = [each for each in found if each.text.startswith(begins_so)]
        return good[-1] if good else None

    found = until(there)
    assert found is not None
    return found


def test_probe_MX_16_whole_way(
    chain: Chain, bot: Bot, running: Chrome, owner: Browser
) -> None:
    """A guest sends a track, the host listens and presses once, the track sounds within
    three with the name on the screen and in the words of the fly; the guest knows."""
    party = new_party(owner)
    its = f"party_id = '{party}'"
    for each in range(70, 76):
        send(chain, owner, party, music(each, 20))
    assert set(measured(owner, party).values()) == {"ok"}
    screen = Laptop(running, "of a guest", None)
    screen.go(link(owner, party))
    begins(screen, Queue(chain, party))
    comes(chain, bot, party, GUEST, "Анна")
    about_it = {"file_name": "Band - Whole.wav", "mime_type": "audio/wav"}
    bot.sends(GUEST, "whole", music(77, 25), **about_it)
    chat = shown(bot, "Band — Whole", "ask.new")
    assert chat.file == "whole"  # the very file, to listen to
    assert "Анна" in chat.text
    assert list(chat.buttons) == [YES, NO]
    bot.press(HOST, chat, YES)
    until(lambda: ask(chain, "count(*)", "turns", f"{its} AND asked = 1") == "1")
    query = (
        "SELECT count(*) FROM turns AS t, turns AS g WHERE g.asked = 1 "  # noqa: S608
        f"AND g.{its} AND t.{its} AND t.place < g.place"
    )
    assert int(chain.sql(query)) <= 2
    taken = shown(bot, "Band — Whole", "ask.taken")
    assert (taken.id, taken.buttons, len(taken.was)) == (chat.id, {}, 2)
    playing = letter("offer.playing", "title", track="Band — Whole")
    until(lambda: bot.heard(GUEST)[-1].startswith(playing))

    order = word("screen_order").replace("{guest}", "Анна")
    until(lambda: "Band — Whole" in screen.text(".screen-current"), 120)
    assert screen.text(".screen-order") == order
    until(lambda: "Анна" in screen.text(".screen-words"), 30)
    until(lambda: "Band — Whole" not in screen.text(".screen-current"), 60)
    assert screen.text(".screen-order") == ""
    assert "uncaught" not in screen.said()
    screen.ask("close")
    log = chain.log("worker") + chain.log("app")
    for secret in ("Анна", "Whole", str(GUEST), str(HOST)):
        assert secret not in log


def test_probe_MX_16_the_chat_and_the_cabinet(
    chain: Chain, bot: Bot, running: Chrome, owner: Browser
) -> None:
    """No, in the chat; and in the cabinet, in Chrome with the policy of the page, where
    the buttons of the chat go. A stranger presses, and presses twice; hostile words are
    words; a file Telegram does not take comes with none; a host who blocked the bot is
    told of it on the page."""
    party = new_party(owner)
    comes(chain, bot, party, OTHER, "<b>Боря</b>")
    path = f"{PARTIES}/{party}/offers"

    def offers() -> dict[str, object]:
        found = json.loads(owner.ask("GET", path).body)
        assert isinstance(found, dict)
        return found

    bot.sends(OTHER, "no", music(78, 9), title="<i>&amp;{track}", performer="")
    chat = shown(bot, "&lt;i&gt;&amp;amp;{track}", "ask.new")
    assert "&lt;b&gt;Боря&lt;/b&gt;" in chat.text
    bot.press(OTHER, chat, YES)
    until(lambda: any(each.was and each.buttons for each in bot.chat(HOST)))
    bot.press(HOST, chat, NO)
    bot.press(HOST, chat, YES)
    shown(bot, "&lt;i&gt;&amp;amp;{track}", "ask.declined")
    declined = letter("offer.declined", "body")
    until(lambda: bot.heard(OTHER)[-1].endswith(declined))

    bot.refuse(files=["two"])
    bot.sends(OTHER, "two", music(79, 9), title="Two", performer="")
    chat = shown(bot, "Two", "ask.new")
    assert (chat.file, list(chat.buttons)) == (None, [YES, NO])
    page = Laptop(running, "a host", owner)
    page.go(f"{PAGE}/parties/{party}")
    until(lambda: page.ask("sees", selector=at("no")) is True)
    assert "Two" in page.text(at("offer"))
    page.press(at("no"))
    until(lambda: page.text(at("offer-said")) == word("offer_declined"))
    assert shown(bot, "Two", "ask.declined").buttons == {}

    bot.refuse(blocked=[str(HOST)])
    bot.sends(OTHER, "three", music(80, 9), title="Three", performer="")
    until(lambda: offers()["bot"] == "lost")
    until(lambda: word("bot_failed") in page.text(at("bot")))
    assert running.broken() == []
    bot.refuse()
    bot.says(HOST, text="/start host")
    shown(bot, "Three", "ask.new")
    assert offers()["bot"] == "on"
    assert owner.ask("DELETE", f"{PARTIES}/{party}").status == 204
    assert shown(bot, "Three", "ask.deleted").buttons == {}
    until(lambda: ask(chain, "count(*)", "asks", f"party_id = '{party}'") == "0")


def test_probe_MX_16_a_crowd_holds_back_no_answer(
    chain: Chain, bot: Bot, owner: Browser
) -> None:
    """Thirty tracks at once: whoever comes after them is welcomed at once, and the
    host has every one."""
    party = new_party(owner)
    guests = range(7000001600, 7000001610)
    for each in guests:
        comes(chain, bot, party, each, "Guest")
    body = music(81, 6)
    for turn in range(3):
        for each in guests:
            name = f"crowd-{each}-{turn}"
            bot.sends(each, name, body, title=name, performer="")
    began = time.monotonic()
    comes(chain, bot, party, GUEST, "Late")
    assert time.monotonic() - began < 15
    until(
        lambda: sum("crowd-" in each.text for each in bot.chat(HOST)) == 30,
        120,
    )
