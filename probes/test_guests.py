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

TAKE = """
import asyncio
from uuid import UUID
from sqlalchemy import select
from app.config import WorkerSettings
from app.core.database import make_engine, make_sessions
from app.guests import offers
from app.guests.models import Offer
from app.parties.locks import hold_party, hold_person
from app.parties.models import Party

async def run():
    settings = WorkerSettings()
    engine = make_engine(settings.database_url.get_secret_value())
    async with make_sessions(engine).begin() as session:
        party = await session.get_one(Party, UUID("{party}"))
        waits = select(Offer.id).where(Offer.party_id == party.id)
        waits = waits.where(Offer.status == "waiting")
        found = list(await session.scalars(waits))
        await hold_person(session, party.owner_id)
        held = await hold_party(session, party.id, owner_id=party.owner_id)
        for each in found:
            print((await offers.take(held, each, disk_is_low=False)).status)
    await engine.dispose()

asyncio.run(run())
"""
"""The host takes all that waits: the button is of another card."""


KNOWN = """
import asyncio, json
from app.config import WorkerSettings
from app.core.redis import make_redis

async def run():
    redis = make_redis(WorkerSettings().comms_events_url.get_secret_value())
    data = dict(v=1, recipient_id="HOST", version=1, telegram_id=NUMBER, email=None,
                locale=None, timezone=None, active=True)
    await redis.xadd("comms:events", dict(event="user_upserted", data=json.dumps(data)))
    await redis.aclose()

asyncio.run(run())
"""
"""Somebody comms is told of, as it is of a guest."""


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
    track in the queue of the party. Then comms is down while the guest goes on."""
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
    assert chain.in_worker(TAKE.format(party=party)) == "asking"
    assert until(lambda: ask(chain, "verdict", "tracks", its)) == "ok"
    assert until(lambda: ask(chain, "count(*)", "turns", its)) == "1"
    track = ask(chain, "coalesce(file_id, id)", "tracks", its)
    got = chain.ask("GET", chain.link(UUID(party), UUID(track)))
    assert got.status == 200
    assert got.all("content-type") == ["audio/wav"]

    bot.stop()
    bot.sends(ANNA, "two", sound(9), file_name="Late.wav")
    bot.says(ANNA, text=SECRET)
    time.sleep(3)
    bot.start()
    until(lambda: len(bot.heard(ANNA)) == 4)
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
    host, were they known to it."""
    party = new_party(owner)
    mine, person = f"id = '{party}'", f"telegram_id = {HOST}"
    code = ask(chain, "guest_code", "parties", mine)
    bot.says(HOST, text=f"/start {code}")
    until(lambda: bot.heard(HOST))
    host = ask(chain, "id", "users", person)
    # as a card that writes to hosts will: comms takes two of one number of Telegram
    chain.in_worker(KNOWN.replace("HOST", host).replace("NUMBER", str(HOST)))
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
