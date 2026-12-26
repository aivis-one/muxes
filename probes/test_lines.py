"""The probe of MX-17 on a server: a line of a language model from its question to the
screen of the party and into the journal, by comms itself, with a stand-in of the model
behind it (``probes/telegram.py``)."""

from collections.abc import Iterator

import pytest

from probes.chain import Chain
from probes.comms import Bot
from probes.laptop import Chrome, Laptop
from probes.test_mc import WORDS, speaks
from probes.test_music import PARTIES
from probes.test_remote import evening
from probes.test_screen import begins, link, running
from probes.test_signin import Browser
from probes.test_worker import until

__all__ = ["running"]


@pytest.fixture
def owner(chain: Chain) -> Iterator[Browser]:
    """After the probe the party goes, and its files with it. Only its own are waited
    for: those a guest was promised a place for (``probes/test_guests.py``) lie an hour
    and more."""
    browser = Browser(chain)
    browser.sign_in("7000000017.Invented-Lika")
    yield browser
    of_owner = (
        "FROM parties WHERE owner_id = (SELECT id FROM users WHERE telegram_id = "
    )
    found = chain.sql(f"SELECT string_agg(id::text, ' ') {of_owner}7000000017)")
    for party in found.split():
        assert browser.ask("DELETE", f"{PARTIES}/{party}").status == 204
        left = f"SELECT count(*) FROM leftovers WHERE party_id = '{party}'"  # noqa: S608
        until(lambda left=left: chain.sql(left) == "0", 90)  # type: ignore[misc]


def test_probe_MX_17_the_whole_way(
    chain: Chain, bot: Bot, running: Chrome, owner: Browser
) -> None:
    party, queue = evening(chain, owner, range(60, 64))
    mine = f"party_id = '{party}'"
    chain.sql(
        "UPDATE parties SET starts_at = now() - interval '1 hour', "  # noqa: S608
        f"ends_at = now() + interval '5 hours' WHERE id = '{party}'"
    )
    screen = Laptop(running, "of the model", None)
    screen.go(link(owner, party))
    begins(screen, queue)
    seen: list[str] = []

    def says(*, model: bool) -> bool:
        """There is a bubble, and the words in it are the model's, or are a phrase."""
        text = screen.text(WORDS) if speaks(screen) else ""
        if text and text not in seen:
            seen.append(text)
        return text != "" and (text in {said for _, said in bot.written()}) is model

    until(lambda: says(model=False), 30)  # the first track is announced by a phrase
    until(lambda: says(model=True), 90)
    journal = f"SELECT count(*) FROM interactives WHERE {mine}"  # noqa: S608
    until(lambda: chain.sql(journal) != "0", 10)
    # comms and the model are one for all the probes: letters of other parties are there
    assert any("Probe 6" in told for told, _ in bot.written())
    for request in bot.requests():
        assert request["reasoning"] == {"effort": "low"}
        assert request["max_tokens"] == 1024
    row = (
        "SELECT concat_ws(' ', price, model, tokens_in, tokens_cached, tokens_out, "  # noqa: S608
        f"cost) FROM interactives WHERE {mine} LIMIT 1"
    )
    assert chain.sql(row) == "1 invented/model-1 4000 3900 30 0.0004"

    # comms is down, and the show goes on: she has what is ready, and then her phrases
    bot.stop()
    until(lambda: says(model=False), 120)
    bot.start()
    until(lambda: says(model=True), 180)
    said = {said for _, said in bot.written()}
    until(lambda: int(chain.sql(journal)) == len(said & set(seen)), 10)
    log = chain.log("worker") + chain.log("app") + bot.log()
    assert not [each for each in said if each in log]
    assert "Probe 6" not in chain.log("worker")
    assert "uncaught" not in screen.said()
    screen.ask("close")
