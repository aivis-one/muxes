"""Probes of MX-15 on a server: a guest, comms itself, the real storage, and a stand-in
of Telegram behind them (``probes/comms.py``)."""

import re
import time
from collections.abc import Callable
from uuid import UUID

import pytest

from probes.brand import brand
from probes.chain import Chain
from probes.comms import Bot
from probes.test_music import new_party
from probes.test_signin import Browser
from probes.test_worker import sound

ANNA, HOST = 7000000015, 7000000016
SECRET = "Invented-Secret-Words"  # noqa: S105 -- what a guest wrote


@pytest.fixture
def owner(chain: Chain) -> Browser:
    browser = Browser(chain)
    browser.sign_in(f"{HOST}.Invented-Host")
    return browser


def until[T](true: Callable[[], T], seconds: float = 60) -> T:
    deadline = time.monotonic() + seconds
    while not (found := true()):
        assert time.monotonic() < deadline
        time.sleep(0.25)
    return found


def letter(name: str, part: str, **about: str) -> str:
    """The words of the brand, with ``about`` in their braces."""
    text = (brand() / "texts" / "comms" / "ru.yaml").read_text(encoding="utf-8")
    block = text.partition(f"\n{name}:\n")[2].partition("\n\n")[0]
    found = re.search(rf'(?m)^    {part}: "(.*)"$', block)
    assert found is not None, name
    return found[1].replace("\\n", "\n").format(**about)


def ask(at: Chain | Bot, what: str, table: str, where: str) -> str:
    """One value of the database of the product, or of that of comms."""
    query = f"SELECT {what} FROM {table} WHERE {where}"  # noqa: S608 -- our own
    return at.sql(query).strip()


def test_probe_MX_15_whole_way(chain: Chain, bot: Bot, owner: Browser) -> None:
    """The code, "Start", a track, the word of the host, the file in the storage, the
    track in the queue of the party. Then comms is down while the guest goes on.

    Changed by MX-16: the host presses the button; the probe took the offer before."""
    party = new_party(owner)
    mine, its = f"id = '{party}'", f"party_id = '{party}'"
    code = ask(chain, "guest_code", "parties", mine)
    name = ask(chain, "name", "parties", mine)
    bot.says(ANNA, name="Анна", text=f"/start {code}")
    (welcome,) = until(lambda: bot.heard(ANNA))
    assert welcome.startswith(letter("guest.welcome", "title", party=name))
    assert welcome.endswith("Анна.")
    bot.sends(ANNA, "one", sound(8), file_name="Band - Song.wav", mime_type="text/html")
    until(lambda: len(bot.heard(ANNA)) == 2)
    assert "Band — Song" in bot.heard(ANNA)[1]
    chat = until(lambda: bot.chat(HOST))[0]
    bot.press(HOST, chat, letter("ask.new", "buttons.yes"))
    assert until(lambda: ask(chain, "verdict", "tracks", its)) == "ok"
    assert until(lambda: ask(chain, "count(*)", "turns", its)) == "1"
    track = ask(chain, "coalesce(file_id, id)", "tracks", its)
    got = chain.ask("GET", chain.link(UUID(party), UUID(track)))
    assert got.status == 200
    assert got.all("content-type") == ["audio/wav"]

    until(lambda: len(bot.heard(ANNA)) == 3)
    bot.stop()
    bot.sends(ANNA, "two", sound(9), file_name="Late.wav")
    bot.says(ANNA, text=SECRET)
    time.sleep(3)
    bot.start()
    until(lambda: len(bot.heard(ANNA)) == 5)
    assert ask(chain, "title", "offers", f"{its} AND status = 'waiting'") == "Late"

    # nothing of what a guest wrote, nor who they are, nor a link, is in a log
    log = chain.log("worker") + chain.log("app")
    for each in (SECRET, "Анна", str(ANNA), "X-Amz-Signature", "Late"):
        assert each not in log
    assert until(lambda: ask(chain, "count(*)", "letters", "true") == "0")


def test_probe_MX_15_a_host_who_is_a_guest(
    chain: Chain, bot: Bot, owner: Browser
) -> None:
    """The host scans the code of their own party. The guest is forgotten when the party
    is; the host is signed in as before, and comms has what they sent the bot, and the
    host: they are two for it.

    Changed by MX-16: the product tells comms of the host itself, at the sign-in; before
    it the probe did."""
    party = new_party(owner)
    mine, person = f"id = '{party}'", f"telegram_id = {HOST}"
    code = ask(chain, "guest_code", "parties", mine)
    bot.says(HOST, text=f"/start {code}")
    until(lambda: bot.heard(HOST))
    host = ask(chain, "id", "users", person)
    until(lambda: ask(bot, "count(*)", "recipients", person) == "2")
    chain.sql(
        "UPDATE parties SET starts_at = now() - interval '9 days', "  # noqa: S608
        f"ends_at = now() - interval '8 days' WHERE {mine}"
    )
    chain.sql("UPDATE guests SET seen_at = now() - interval '2 days'")
    # it tidies once a minute
    until(lambda: ask(chain, "count(*)", "guests", person) == "0", 90)
    until(lambda: ask(bot, "count(*)", "recipients", person) == "1")
    assert ask(bot, "id", "recipients", person) == host
    assert int(ask(bot, "count(*)", "inbound_events", person)) > 0
    assert owner.me()[0] == 200
