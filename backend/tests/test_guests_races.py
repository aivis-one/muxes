"""The guests against everybody else who writes their party, at once: nobody waits for
ever, and whatever the order is, it is one of the two."""

import asyncio
from collections.abc import Awaitable, Iterator
from uuid import UUID

import pytest

from app.guests import asks, offers
from app.guests.feed import Reader
from app.guests.models import Offer
from app.guests.offers import Refusal
from app.music import places
from app.music.places import TRACKS_MOST, Place
from app.parties.locks import hold_party, hold_person
from app.parties.models import Party
from app.queue import store
from app.queue.order import Change, Shuffle, Skip, Started
from app.worker.tidy import tidy
from tests.conftest import execute, query_scalar
from tests.hall import Hall, code_of, going, in_hall, there, told
from tests.inbound_double import Bot, inbound_double
from tests.music import known, rows
from tests.s3_double import Double, s3_double
from tests.sounds import mp3

ANNA = 7000000001
TIMES = 12
LONGEST_S = 30


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


async def at_once(*acts: Awaitable[object]) -> list[object]:
    async with asyncio.timeout(LONGEST_S):
        return list(await asyncio.gather(*acts))


async def delete_party(hall: Hall, party: str) -> None:
    """As the route does."""
    async with hall.own.sessions.begin() as session:
        held = await hold_party(session, UUID(party), owner_id=None)
        if held is not None:
            await offers.drop(held)
            await places.forget(held)
            await session.delete(held.party)


async def upload_place(hall: Hall, party: str, salt: str) -> object:
    async with hall.own.sessions.begin() as session:
        owner = (await session.get_one(Party, UUID(party))).owner_id
        await hold_person(session, owner)
        held = await hold_party(session, UUID(party), owner_id=owner)
        assert held is not None
        sha256 = salt.rjust(64, "0")
        return await places.take(
            held, name="x.mp3", size=1, sha256=sha256, disk_is_low=False
        )


def test_the_host_takes_an_offer_as_the_party_is_deleted(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Whoever is first: nothing of the party is left, and every file is named."""

    async def run(hall: Hall) -> None:
        for turn in range(TIMES):
            mine = await asyncio.to_thread(going, migrated_db)
            bot.start(
                ANNA, await asyncio.to_thread(code_of, migrated_db, mine), second=turn
            )
            bot.file(ANNA, mp3(str(turn)))
            await hall.read()
            offer = (await hall.offers())[-1].id
            await hall.yes(offer)
            await at_once(hall.go(), delete_party(hall, mine), tidy(hall.own))
            await hall.go()

    in_hall(migrated_db, bot, run, s3)
    assert there(migrated_db) == ""
    assert known(migrated_db, s3)[0] == 0


def test_an_offer_and_an_upload_have_one_place(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    mine = going(migrated_db)
    execute(migrated_db, rows(mine, TRACKS_MOST - 1))
    bot.start(ANNA, code_of(migrated_db, mine))
    won = set()

    async def run(hall: Hall) -> None:
        for turn in range(TIMES):
            bot.file(ANNA, mp3(str(turn)))
            await hall.read()
            offer = (await hall.offers())[-1].id
            acts = [hall.yes(offer), upload_place(hall, mine, f"{turn:x}")]
            said = await at_once(*(acts if turn % 2 else acts[::-1]))
            good = [each for each in said if isinstance(each, (Offer, Place))]
            assert len(good) == 1, said
            won.add(type(good[0]))
            await asyncio.to_thread(
                execute,
                migrated_db,
                "DELETE FROM offers",
                "DELETE FROM tracks WHERE until IS NOT NULL",
            )

    in_hall(migrated_db, bot, run, s3)
    assert won


def test_two_readers_of_one_feed(migrated_db: str, bot: Bot) -> None:
    """A rollout may have two for a moment: each event is acted on once."""
    code = code_of(migrated_db, going(migrated_db))
    for each in range(60):
        bot.start(ANNA + each, code)
        bot.file(ANNA + each)

    async def run(hall: Hall) -> None:
        other = Reader(hall.own, hall.comms)
        await at_once(hall.read(), _to_the_end(other), _to_the_end(other))

    in_hall(migrated_db, bot, run)
    assert there(migrated_db).count("waiting") == 60
    assert len(told(migrated_db)) == 120


async def _to_the_end(reader: Reader) -> None:
    while await reader.read():
        pass


def test_the_code_changes_as_a_guest_comes(migrated_db: str, bot: Bot) -> None:
    """The guest is welcomed and has a party, or neither."""
    mine = going(migrated_db)

    async def change(hall: Hall, to: str) -> None:
        async with hall.own.sessions.begin() as session:
            held = await hold_party(session, UUID(mine), owner_id=None)
            assert held is not None
            held.party.guest_code = to

    async def run(hall: Hall) -> None:
        for turn in range(TIMES):
            bot.start(ANNA + turn, await asyncio.to_thread(code_of, migrated_db, mine))
            await at_once(hall.read(), change(hall, f"CODE{turn:08}"))

    in_hall(migrated_db, bot, run)
    astray = (
        "SELECT count(*) FROM guests AS g JOIN letters AS l "
        "ON l.data->>'target_value' = g.id::text "
        "WHERE (g.party_id IS NOT NULL) <> (l.data->>'type' = 'guest.welcome')"
    )
    assert query_scalar(migrated_db, astray) == 0
    assert len(told(migrated_db)) == TIMES


async def command(hall: Hall, party: str, *ways: type[Change]) -> None:
    """What the screen and the remote do meanwhile."""
    for way in ways * 3:
        async with hall.own.sessions.begin() as session:
            held = await hold_party(session, UUID(party), owner_id=None)
            if held is None:
                return
            view = await store.look(session, held.party.id, owner_id=None)
            assert view is not None
            if way is Started and view.next:
                await store.act(held, Started(view.next[0].play))
            elif way is Skip and view.playing is not None:
                await store.act(held, Skip(view.playing.play))
            elif way is Shuffle:
                await store.act(held, Shuffle(view.mix))


async def _told(hall: Hall) -> None:
    while await asks.go_on(hall.own, hall.comms) or await hall.deliver():
        pass


def test_probe_MX_16_a_press_among_everything_else(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Yes in the chat, no in the cabinet, another guest's track measured, the screen
    going on, a shuffle, the tidying, and at last the party deleted: nobody waits for
    ever, each offer has one end, and its message says it."""
    ends = set()

    async def run(hall: Hall) -> None:
        for turn in range(TIMES):
            mine = await asyncio.to_thread(going, migrated_db)
            code = await asyncio.to_thread(code_of, migrated_db, mine)
            bot.start(7, None)
            bot.start(ANNA, code, second=turn)
            for each in range(3):
                bot.file(ANNA, mp3(f"{turn} {each}"))
            await hall.settle()
            chats, offers_now = bot.asks()[-3:], (await hall.offers())[-3:]
            await hall.decide(offers_now[0].id)
            bot.press(7, chats[1], "yes" if turn % 2 else "no")
            await at_once(
                hall.go(),
                hall.decide(offers_now[1].id, yes=turn % 3 == 0),
                command(hall, mine, Started, Skip, Shuffle),
                hall.measure(),
                tidy(hall.own),
                _told(hall),
            )
            await hall.settle()
            await hall.measure()
            await hall.settle()
            one, two, three = (await hall.offers())[-3:]
            said = {"queued": "ask.taken", "declined": "ask.declined"}
            assert one.status == "queued"
            assert chats[0].types[-1] == "ask.taken"
            assert chats[1].types[-1] == said[two.status]
            ends.add(two.status)
            assert three.status == "waiting"
            bot.press(7, chats[2], "yes")
            await at_once(hall.go(), delete_party(hall, mine), _told(hall))
            await hall.settle()
            assert chats[2].types[-1] == "ask.deleted"
            assert chats[2].buttons == {}

    in_hall(migrated_db, bot, run, s3)
    assert ends == {"queued", "declined"}
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0


def test_a_press_waits_for_whoever_counts_the_room_of_the_host(
    migrated_db: str, bot: Bot
) -> None:
    """The room is over all the parties of a person: while something else is counted
    into it, at another party, the yes is not decided."""
    mine = going(migrated_db)
    bot.start(7, None)
    bot.start(ANNA, code_of(migrated_db, mine))
    bot.file(ANNA)

    async def run(hall: Hall) -> None:
        await hall.settle()
        bot.press(7, bot.asks()[0], "yes")
        async with hall.own.sessions.begin() as session:
            owner = (await session.get_one(Party, UUID(mine))).owner_id
            await hold_person(session, owner)
            pressed = asyncio.create_task(hall.read())
            await asyncio.sleep(0.5)
            assert [each.status for each in await hall.offers()] == ["waiting"]
        await pressed
        assert [each.status for each in await hall.offers()] == ["asking"]

    in_hall(migrated_db, bot, run)


def test_an_offer_and_its_end_wait_for_nobody_for_ever(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """The feed has its lock and wants the party's; the host has the person's and the
    party's; the file that has come wants both of these."""
    mine = going(migrated_db)
    bot.start(ANNA, code_of(migrated_db, mine))

    async def run(hall: Hall) -> list[object]:
        said: list[object] = []
        for turn in range(TIMES):
            bot.file(ANNA, mp3(str(turn)))
            await hall.read()
            offer = (await hall.offers())[-1].id
            said += await at_once(
                hall.yes(offer), hall.yes(offer), upload_place(hall, mine, f"{turn:x}")
            )
            await at_once(hall.go(), hall.go(), hall.read(), tidy(hall.own))
        await hall.go()
        return said

    said = in_hall(migrated_db, bot, run, s3)
    assert not [each for each in said if isinstance(each, Refusal)]
    assert there(migrated_db).count("taken") == TIMES
