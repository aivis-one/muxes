"""The guests of the tests: the bot, the storage, the letters, and ``worker`` that goes
between them, a step at a time."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from app.core.redis import make_redis
from app.guests import offers, post
from app.guests.comms import Inbound
from app.guests.feed import Reader, tidy
from app.guests.models import Offer
from app.guests.offers import Refusal
from app.parties.locks import hold_party, hold_person
from app.parties.models import Party
from app.worker.__main__ import Own
from tests.conftest import COMMS_TOKEN, execute, query_scalar
from tests.inbound_double import Bot
from tests.s3_double import Double
from tests.working import party, stores

LETTERS = (
    "SELECT string_agg(event || ' ' || data::text, E'\\n' ORDER BY id) FROM letters"
)
BY_WHOM = (
    "SELECT string_agg(g.telegram_id || ':' || o.party_id || ':' || o.status, ' ' "
    "ORDER BY o.created_at) FROM offers AS o JOIN guests AS g ON g.id = o.guest_id"
)


@dataclass
class Hall:
    """All of it, for as long as one test's loop runs."""

    database: str
    bot: Bot
    own: Own
    comms: Inbound
    reader: Reader

    async def read(self) -> int:
        """The feed to its end; how many pages."""
        pages = 0
        while await self.reader.read():
            pages += 1
        return pages

    async def go(self) -> None:
        """Until there is nothing to do now."""
        while await offers.go_on(self.own, self.comms) or await self.reader.read():
            pass

    async def tidy(self) -> None:
        await tidy(self.own)

    async def yes(
        self, offer: UUID, low: bool = False, party_id: UUID | None = None
    ) -> Offer | Refusal | None:
        """The host takes the offer, as a route will."""
        async with self.own.sessions.begin() as session:
            row = (
                await session.execute(
                    select(Party.id, Party.owner_id)
                    .join(Offer, Offer.party_id == Party.id)
                    .where(Offer.id == offer)
                )
            ).one()
            await hold_person(session, row.owner_id)
            held = await hold_party(session, party_id or row.id, owner_id=row.owner_id)
            assert held is not None
            return await offers.take(held, offer, disk_is_low=low)

    async def offers(self) -> list[Offer]:
        async with self.own.sessions() as session:
            found = await session.scalars(select(Offer).order_by(Offer.created_at))
            return list(found)

    async def post(self, redis_url: str) -> bool:
        redis = make_redis(redis_url)
        try:
            return await post.post(self.own, redis)
        finally:
            await redis.aclose()


@asynccontextmanager
async def opened(
    database: str, bot: Bot, storage: Double | None = None
) -> AsyncIterator[Hall]:
    async with stores(database, storage.url if storage else None) as own:
        comms = Inbound(bot.url, COMMS_TOKEN)
        async with comms.opened():
            yield Hall(database, bot, own, comms, Reader(own, comms))


def in_hall[T](
    database: str,
    bot: Bot,
    act: Callable[[Hall], Awaitable[T]],
    storage: Double | None = None,
) -> T:
    async def run() -> T:
        async with opened(database, bot, storage) as hall:
            return await act(hall)

    return asyncio.run(run())


def read(database: str, bot: Bot) -> None:
    async def run(hall: Hall) -> None:
        await hall.read()

    in_hall(database, bot, run)


def code_of(database: str, number: str) -> str:
    return str(
        query_scalar(
            database,
            f"SELECT guest_code FROM parties WHERE id = '{number}'",  # noqa: S608
        )
    )


def going(database: str, starts: str = "-1 hour", ends: str = "3 hours") -> str:
    """A party that goes on; its number."""
    return party(database, starts, ends)


def letters(database: str) -> list[dict[str, object]]:
    found = query_scalar(database, LETTERS)
    lines = str(found).split("\n") if found else []
    return [json.loads(line.partition(" ")[2]) for line in lines]


def told(database: str) -> list[str]:
    """What the bot was to say since the last time, by the types; the rows are gone."""
    found = [str(each["type"]) for each in letters(database) if "type" in each]
    execute(database, "DELETE FROM letters", "UPDATE guests SET said = '[]'")
    return found


def there(database: str) -> str:
    """The offers: whose, to which party, and where they are."""
    return str(query_scalar(database, BY_WHOM) or "")
