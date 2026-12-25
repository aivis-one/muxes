"""The probes of MX-15 that need no server: the way of a guest with everything that may
happen to it. The whole of it, with comms itself, is ``probes/test_guests.py``; the code
on the screen is ``frontend/probes/code.probe.ts``."""

import asyncio
import random
import time
from collections.abc import Iterator
from uuid import UUID

import pytest

from app.guests.comms import InboundError
from app.guests.feed import WAITING_MOST
from app.music.places import RESERVED
from tests.conftest import execute, query_scalar
from tests.hall import Hall, code_of, going, in_hall, letters, read, there, told
from tests.inbound_double import Bot, inbound_double
from tests.music import known
from tests.s3_double import Double, s3_double
from tests.sounds import mp3

ANNA, BORIS = 7000000001, 7000000002


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


async def _all_taken(hall: Hall) -> None:
    for each in await hall.offers():
        if each.status == "waiting":
            await hall.yes(each.id)
    await hall.go()


def test_probe_MX_15_twice_and_late(migrated_db: str, bot: Bot, s3: Double) -> None:
    """An hour of the evening comes at once, each event twice, by pages that are read
    twice, and the starts in a wrong order: it is as if it came once and in time."""
    one, two = going(migrated_db), going(migrated_db)
    bot.start(ANNA, code_of(migrated_db, two), second=20)
    bot.start(ANNA, code_of(migrated_db, one), second=10)
    bot.start(BORIS, code_of(migrated_db, one), second=10)
    for each in range(80):
        bot.file(ANNA if each % 2 else BORIS, mp3(str(each)), second=30 + each)
    bot.events[:] = [each for each in bot.events for _ in range(2)]
    read(migrated_db, bot)
    execute(migrated_db, "UPDATE feed SET cursor = NULL")
    bot.events += random.Random(15).sample(bot.events, 100)  # noqa: S311
    read(migrated_db, bot)
    assert sorted(there(migrated_db).split()) == sorted(
        [f"{ANNA}:{two}:waiting"] * 3 + [f"{BORIS}:{one}:waiting"] * 3
    )
    # an event that came again is not answered as a track sent again would be
    assert set(told(migrated_db)) == {"guest.welcome", "offer.taken", "offer.too_many"}

    async def run(hall: Hall) -> None:
        await _all_taken(hall)
        # the ends of the copies come again as well
        bot.events += bot.events[-6:] * 2
        await asyncio.to_thread(execute, migrated_db, "UPDATE feed SET cursor = NULL")
        await hall.go()

    in_hall(migrated_db, bot, run, s3)
    assert there(migrated_db).count("taken") == 6
    assert known(migrated_db, s3) == (6, 6, 12)


def test_probe_MX_15_two_parties(migrated_db: str, bot: Bot, s3: Double) -> None:
    """One guest goes between them; each offer, and each track, stays with the party
    they were at. An offer of one is not taken by the host at the other."""
    one, two = going(migrated_db), going(migrated_db)
    for second, party in enumerate((one, two, one, two)):
        bot.start(ANNA, code_of(migrated_db, party), second=second)
        bot.file(ANNA, mp3(str(second)), title=f"{party} {second}")
    same = mp3("same")
    for second, party in ((10, one), (11, two)):
        bot.start(ANNA, code_of(migrated_db, party), second=second)
        bot.file(ANNA, same, title=f"{party} same", file_unique="same")

    async def run(hall: Hall) -> list[object]:
        await hall.read()
        found = await hall.offers()
        strange: list[object] = [
            await hall.yes(
                each.id, party_id=UUID(two if str(each.party_id) == one else one)
            )
            for each in found
        ]
        await _all_taken(hall)
        return strange

    assert in_hall(migrated_db, bot, run, s3) == [None] * 6
    astray = "SELECT count(*) FROM tracks WHERE title NOT LIKE party_id || ' %'"
    assert query_scalar(migrated_db, astray) == 0
    count = (
        "SELECT string_agg(n::text, ' ') FROM "
        "(SELECT count(*) AS n FROM tracks GROUP BY party_id) AS x"
    )
    assert query_scalar(migrated_db, count) == "3 3"


def test_probe_MX_15_what_is_refused(migrated_db: str, bot: Bot) -> None:
    """Each with a word of its own, and none of them is an offer."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.start(BORIS, code_of(migrated_db, going(migrated_db)))
    read(migrated_db, bot)
    told(migrated_db)

    def sent(who: int, **event: object) -> list[str]:
        bot.file(who, **event)
        read(migrated_db, bot)
        return told(migrated_db)

    assert sent(ANNA, file_unique="a", caption="play now") == ["offer.taken"]
    assert sent(ANNA, file_unique="a") == ["offer.same"]
    execute(
        migrated_db,
        "UPDATE guests SET party_id = (SELECT party_id FROM guests AS g "  # noqa: S608
        f"WHERE g.telegram_id = {ANNA}), code = (SELECT code FROM guests AS g "
        f"WHERE g.telegram_id = {ANNA})",
    )
    assert sent(BORIS, file_unique="a") == ["offer.same"]
    assert sent(ANNA, size=RESERVED + 1) == ["offer.too_large"]
    assert sent(
        ANNA, **{"as": "document", "mime_type": "image/jpeg", "file_name": "a.jpg"}
    ) == ["offer.not_music"]
    for kind, more in (("other", {}), ("text", {"text": "/play now"})):
        bot.came(kind, ANNA, **more)
        read(migrated_db, bot)
        assert told(migrated_db) == ["offer.not_music"]
    assert [sent(ANNA) for _ in range(3)] == [
        ["offer.taken"],
        ["offer.taken"],
        ["offer.too_many"],
    ]
    assert there(migrated_db).count("waiting") == WAITING_MOST
    # nothing of what was written is kept
    kept = (
        "SELECT (SELECT string_agg(to_jsonb(g)::text, ' ') FROM guests AS g) || "
        "(SELECT string_agg(to_jsonb(o)::text, ' ') FROM offers AS o)"
    )
    assert "play now" not in str(query_scalar(migrated_db, kept))


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Анна Петрова", "Анна"),
        ("Хyй", None),  # noqa: RUF001
        ("п и з д е ц", "п"),  # noqa: RUF001
        ("t.me/casino", None),
        ("", None),
        ("🎅🎄", None),
        ("Я" * 200, "Я" * 20),
        ("<img src=x onerror=alert(1)>", "<img"),
        ("{party} {0.__class__}", "{party}"),
    ],
)
def test_probe_MX_15_names(
    migrated_db: str, bot: Bot, given: str, shown: str | None
) -> None:
    """What all would see on the screen is kept clean, and is what the guest is told."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)), name=given)
    read(migrated_db, bot)
    letter = letters(migrated_db)[1]
    about = letter["action_data"]
    assert isinstance(about, dict)
    assert about.get("name") == shown
    assert letter["type"] == ("guest.welcome" if shown else "guest.welcome_nameless")
    assert query_scalar(migrated_db, "SELECT name FROM guests") == (shown or "")


def test_probe_MX_15_falls_on_every_step(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Every call of the way fails once, each in its turn, before it did anything and
    after it did all: the track is there, once, and its offer is taken."""
    down = '{"error": {"class": "unavailable"}}'
    calls = 0
    fails: tuple[int, bool] = (-1, False)
    answer = bot.answer

    def comms(method: str, path: str, body: bytes) -> tuple[int, str]:
        nonlocal calls
        calls += 1
        if calls != fails[0]:
            return answer(method, path, body)
        if fails[1]:
            answer(method, path, body)
        return 503, down

    bot.answer = comms  # type: ignore[method-assign]
    turn = s3.turn

    def storage(method: str = "", path: str = "") -> tuple[int, str]:
        nonlocal calls
        calls += 1
        return (503, "SlowDown") if calls == fails[0] else turn(method, path)

    s3.turn = storage  # type: ignore[method-assign]

    async def run(hall: Hall) -> None:
        for _ in range(60):
            try:
                await hall.go()
                await _all_taken(hall)
            except InboundError:
                continue
            now = await asyncio.to_thread(there, migrated_db)
            if now.split()[-1].endswith("taken"):
                return
            await asyncio.to_thread(
                execute, migrated_db, "UPDATE offers SET again_at = NULL"
            )
        raise AssertionError(await asyncio.to_thread(there, migrated_db))

    made = 0
    for after in (False, True):
        at = 1
        while True:
            calls, fails = 0, (at, after)
            made += 1
            bot.start(ANNA, code_of(migrated_db, going(migrated_db)), second=made)
            bot.file(ANNA, mp3(str(made)))
            in_hall(migrated_db, bot, run, s3)
            tracks, _, _ = known(migrated_db, s3)
            assert tracks == made
            if calls < at:
                break
            at += 1
        assert at > 6  # the feed, the request, the storage three times, the end
    assert there(migrated_db).count("taken") == made
    waiting = "SELECT count(*) FROM tracks WHERE until IS NOT NULL"
    assert query_scalar(migrated_db, waiting) == 0


def test_probe_MX_15_a_crowd(migrated_db: str, bot: Bot) -> None:
    """A thousand press "Start" in a minute, and one of them sends a hundred tracks."""
    code = code_of(migrated_db, going(migrated_db))
    for each in range(1000):
        bot.start(ANNA + each, code, second=each * 0.06)
    for _ in range(100):
        bot.file(ANNA)
    began = time.monotonic()
    read(migrated_db, bot)
    took = time.monotonic() - began
    print(f"1100 events in {took:.1f} s")
    assert took < 60
    assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 1000
    assert told(migrated_db).count("guest.welcome") == 1000
    assert there(migrated_db).count("waiting") == WAITING_MOST
