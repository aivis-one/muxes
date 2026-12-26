"""The guests: the feed, who is where, what they offer, what the bot answers."""

import json
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from redis import Redis

from app.guests.comms import InboundError
from app.guests.feed import TRIES
from app.guests.models import Offer
from app.guests.offers import Refusal
from app.mc.titles import first_name
from app.music.places import RESERVED, ROOM, TRACKS_MOST
from tests.conftest import execute, query_scalar
from tests.hall import Hall, code_of, going, in_hall, letters, read, there, told
from tests.inbound_double import Bot, inbound_double
from tests.music import known, rows
from tests.s3_double import Double, s3_double
from tests.sounds import mp3
from tests.working import party

ANNA, BORIS = 7000000001, 7000000002
HOST = 7
"""Of ``tests/working.py``."""
ALL = ("guests", "offers", "events_seen")


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


# -- who is where ----------------------------------------------------------------------


def test_a_guest_is_welcomed_by_the_name_of_the_party(
    migrated_db: str, bot: Bot
) -> None:
    """comms is told of the guest first: it writes to nobody it does not know."""
    mine = going(migrated_db)
    event = bot.start(ANNA, code_of(migrated_db, mine), name="Анна Петрова")
    read(migrated_db, bot)
    known_as, welcome = letters(migrated_db)
    guest = query_scalar(migrated_db, "SELECT id::text FROM guests")
    assert (known_as["recipient_id"], known_as["telegram_id"]) == (guest, ANNA)
    assert known_as["active"] is True
    assert welcome.pop("expiry_at")
    assert welcome == {
        "v": 1,
        "idempotency_key": event,
        "type": "guest.welcome",
        "target_type": "user",
        "target_value": guest,
        "action_data": {"party": "x", "name": "Анна", "most": "20"},
    }


@pytest.mark.parametrize(
    ("starts", "ends", "said"),
    [
        ("1 hour", "3 hours", "guest.welcome"),
        ("-3 hours", "-1 hour", "offer.over"),
        ("-9 days", "-8 days", "offer.over"),
    ],
)
def test_a_party_in_each_of_its_times(
    migrated_db: str, bot: Bot, starts: str, ends: str, said: str
) -> None:
    bot.start(ANNA, code_of(migrated_db, party(migrated_db, starts, ends)))
    read(migrated_db, bot)
    assert told(migrated_db) == [said]


@pytest.mark.parametrize("code", [None, "", "AAAAAAAAAAAA", "x" * 64, "'; --"])
def test_no_good_code_and_no_party(
    migrated_db: str, bot: Bot, code: str | None
) -> None:
    going(migrated_db)
    bot.start(ANNA, code)
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.no_party"]
    assert query_scalar(migrated_db, "SELECT party_id FROM guests") is None


def test_a_bad_code_takes_a_guest_from_nowhere(migrated_db: str, bot: Bot) -> None:
    """Neither does the code of a party that is over, nor a start with none."""
    mine, over = going(migrated_db), party(migrated_db, "-3 hours", "-1 hour")
    bot.start(ANNA, code_of(migrated_db, mine))
    bot.start(ANNA, "AAAAAAAAAAAA", second=1)
    bot.start(ANNA, code_of(migrated_db, over), second=2)
    bot.start(ANNA, None, second=3)
    bot.file(ANNA, second=4)
    read(migrated_db, bot)
    assert there(migrated_db) == f"{ANNA}:{mine}:waiting"
    assert told(migrated_db) == [
        "guest.welcome",
        "guest.no_party",
        "offer.over",  # and the plain start is the first welcome again: not repeated
        "offer.taken",
    ]


@pytest.mark.parametrize(("first", "second", "last"), [(5, 6, 1), (6, 5, 0), (5, 5, 1)])
def test_the_last_code_wins_by_the_time_of_telegram(
    migrated_db: str, bot: Bot, first: int, second: int, last: int
) -> None:
    """Of two in one second it is the later in the feed."""
    two = [going(migrated_db), going(migrated_db)]
    for each, at in zip(two, (first, second), strict=True):
        bot.start(ANNA, code_of(migrated_db, each), second=at)
    read(migrated_db, bot)
    assert query_scalar(migrated_db, "SELECT party_id::text FROM guests") == two[last]


def test_a_code_that_was_changed_leads_nowhere(migrated_db: str, bot: Bot) -> None:
    """Whoever came by it has no party until they come by the new one, and what they
    offered waits for the host all the same."""
    mine = going(migrated_db)
    before = code_of(migrated_db, mine)
    bot.start(ANNA, before)
    bot.file(ANNA)
    read(migrated_db, bot)
    told(migrated_db)
    execute(migrated_db, "UPDATE parties SET guest_code = 'NEWNEWNEWNEW'")
    bot.file(ANNA)
    bot.start(BORIS, before)
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.no_party", "guest.no_party"]
    assert there(migrated_db) == f"{ANNA}:{mine}:waiting"
    bot.start(ANNA, "NEWNEWNEWNEW", second=1)
    bot.file(ANNA)
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.welcome", "offer.taken"]


def test_a_party_that_was_deleted(migrated_db: str, bot: Bot) -> None:
    mine = going(migrated_db)
    bot.start(ANNA, code_of(migrated_db, mine))
    read(migrated_db, bot)
    told(migrated_db)
    execute(migrated_db, "DELETE FROM parties")
    bot.file(ANNA)
    read(migrated_db, bot)
    assert told(migrated_db) == ["offer.deleted"]


# -- what they offer -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("event", "said"),
    [
        ({}, "offer.taken"),
        ({"size": None}, "offer.taken"),
        ({"size": RESERVED}, "offer.taken"),
        ({"size": RESERVED + 1}, "offer.too_large"),
        ({"as": "document"}, "offer.taken"),
        ({"as": "document", "mime_type": None}, "offer.taken"),
        ({"as": "document", "file_name": None}, "offer.taken"),
        (
            {"as": "document", "mime_type": None, "file_name": "a.JPG"},
            "offer.not_music",
        ),
        (
            {"as": "document", "mime_type": "image/png", "file_name": None},
            "offer.not_music",
        ),
    ],
)
def test_what_is_taken_for_a_track(
    migrated_db: str, bot: Bot, event: dict[str, object], said: str
) -> None:
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.file(ANNA, **event)
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.welcome", said]


def test_before_the_party_begins_it_is_taken_too(migrated_db: str, bot: Bot) -> None:
    bot.start(ANNA, code_of(migrated_db, going(migrated_db, "1 hour")))
    bot.file(ANNA)
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.welcome", "offer.taken_early"]


@pytest.mark.parametrize(
    ("event", "title", "artist", "shown"),
    [
        ({"title": "Song", "performer": "Band"}, "Song", "Band", "Band — Song"),
        ({"title": None, "performer": None}, "x", "", "x"),
        (
            {"title": " ", "performer": None, "file_name": "01. Band - Song.mp3"},
            "Song",
            "Band",
            "Band — Song",
        ),
        ({"title": None, "performer": None, "file_name": None}, "", "", "♪"),
        ({"title": "<b>\0a\nb", "performer": None}, "<b>a b", "", "<b>a b"),
        ({"title": "й" * 999, "performer": None}, "й" * 200, "", "й" * 99 + "…"),
    ],
)
def test_what_a_track_is_called(
    migrated_db: str,
    bot: Bot,
    event: dict[str, object],
    title: str,
    artist: str,
    shown: str,
) -> None:
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.file(ANNA, **event)
    read(migrated_db, bot)
    assert letters(migrated_db)[-1]["action_data"] == {"track": shown}
    assert query_scalar(migrated_db, "SELECT title FROM offers") == title
    assert query_scalar(migrated_db, "SELECT artist FROM offers") == artist


# -- the answers -----------------------------------------------------------------------


def test_a_hundred_messages_have_few_answers(migrated_db: str, bot: Bot) -> None:
    """Of a hundred tracks three wait, and there are four answers besides the welcome;
    then of anything at all no more than six in a minute."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    for _ in range(100):
        bot.file(ANNA)
    read(migrated_db, bot)
    types = [each.get("type") for each in letters(migrated_db)]
    assert types == [
        None,
        "guest.welcome",
        *["offer.taken"] * 3,
        "offer.too_many",
    ]
    bot.came("text", ANNA, text="a")
    bot.start(ANNA, "AAAAAAAAAAAA", second=1)
    read(migrated_db, bot)
    assert len(letters(migrated_db)) == 7
    execute(migrated_db, "DELETE FROM letters")
    execute(
        migrated_db,
        "UPDATE guests SET said = (SELECT jsonb_agg(jsonb_build_array(e->0, "
        "(e->>1)::float - 61)) FROM jsonb_array_elements(said) AS e)",
    )
    bot.came("text", ANNA, text="a")
    read(migrated_db, bot)
    assert told(migrated_db) == ["offer.not_music"]


def test_what_nobody_wrote_is_answered_least_of_all(migrated_db: str, bot: Bot) -> None:
    """``other`` is a sticker, or a word of Telegram's own: once in an hour, and not
    when the same was just said to a text. A text has its answer each minute."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    ago = (
        "UPDATE guests SET said = (SELECT jsonb_agg(jsonb_build_array(e->0, "
        "(e->>1)::float - {})) FROM jsonb_array_elements(said) AS e)"
    )

    def said(kind: str, later: int) -> list[str]:
        execute(migrated_db, ago.format(later))
        bot.came(kind, ANNA, text="a")
        read(migrated_db, bot)
        found = [str(each.get("type")) for each in letters(migrated_db)]
        execute(migrated_db, "DELETE FROM letters")
        return found

    read(migrated_db, bot)
    execute(migrated_db, "DELETE FROM letters")
    refused = ["offer.not_music"]
    assert said("other", 0) == refused
    assert said("other", 61) == []
    assert said("text", 0) == refused
    assert said("other", 3000) == []
    assert said("other", 700) == refused


def entries_of(redis: Redis) -> list[tuple[str, dict[str, str]]]:
    found = redis.xrange("comms:events")
    assert isinstance(found, list)
    return found


def test_the_letters_go_to_comms_in_their_order(
    migrated_db: str, bot: Bot, redis_url: str, clean_redis: Redis
) -> None:
    """And are nowhere after it. One that is late is not sent; a person always is."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.file(ANNA)

    async def run(hall: Hall) -> list[bool]:
        await hall.read()
        return [await hall.post(redis_url), await hall.post(redis_url)]

    assert in_hall(migrated_db, bot, run) == [True, False]
    sent = [entry for _, entry in entries_of(clean_redis)]
    assert [each["event"] for each in sent] == [
        "user_upserted",
        "notification_request",
        "notification_request",
    ]
    assert json.loads(sent[2]["data"])["type"] == "offer.taken"
    assert query_scalar(migrated_db, "SELECT count(*) FROM letters") == 0
    bot.start(BORIS, None)
    read(migrated_db, bot)
    execute(migrated_db, "UPDATE letters SET until = until - interval '61 minutes'")
    assert in_hall(migrated_db, bot, lambda hall: hall.post(redis_url))
    assert clean_redis.xlen("comms:events") == 4
    assert query_scalar(migrated_db, "SELECT count(*) FROM letters") == 0


# -- the feed --------------------------------------------------------------------------


def test_a_cursor_comms_does_not_keep(migrated_db: str, bot: Bot) -> None:
    """The feed is read from its beginning: what was seen is passed by."""
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.file(ANNA)
    read(migrated_db, bot)
    told(migrated_db)
    execute(migrated_db, "UPDATE feed SET cursor = '0'")
    bot.lost = 1
    bot.file(ANNA)
    read(migrated_db, bot)
    assert told(migrated_db) == ["offer.taken"]
    assert there(migrated_db).count("waiting") == 2


def test_what_is_not_known_stops_nobody(migrated_db: str, bot: Bot) -> None:
    bot.came("poll", ANNA)
    bot.came("press", ANNA, data="x", message="y")
    bot.events.append({"kind": "start"})
    bot.start(0, "x")  # no person has such a number
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.welcome"]


def test_an_event_that_fails_is_passed_by_after_a_while(
    migrated_db: str, bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    """Those behind it wait for no longer, and nothing of it is in the log."""
    bot.file(ANNA, name="Secret", title="Secret")
    bot.start(BORIS, code_of(migrated_db, going(migrated_db)))
    execute(
        migrated_db,
        f"ALTER TABLE guests ADD CONSTRAINT planted CHECK (telegram_id <> {ANNA})",
    )

    async def run(hall: Hall) -> None:
        for _ in range(TRIES - 1):
            with pytest.raises(InboundError):
                await hall.read()
        await hall.read()

    in_hall(migrated_db, bot, run)
    assert told(migrated_db) == ["guest.welcome"]
    assert "IntegrityError" in caplog.text
    assert "Secret" not in caplog.text


@pytest.mark.parametrize(
    "answer", [(503, '{"error":{"class":"unavailable"}}'), (200, "{}"), (500, "<a>")]
)
def test_comms_that_does_not_answer_moves_nothing(
    migrated_db: str, bot: Bot, answer: tuple[int, str]
) -> None:
    bot.start(ANNA, code_of(migrated_db, going(migrated_db)))
    bot.fail = lambda _: answer
    with pytest.raises(InboundError):
        read(migrated_db, bot)
    assert query_scalar(migrated_db, "SELECT count(*) FROM events_seen") == 0
    bot.fail = lambda _: None
    read(migrated_db, bot)
    assert told(migrated_db) == ["guest.welcome"]


# -- the host takes it -----------------------------------------------------------------


def offered(database: str, bot: Bot, body: bytes, **more: object) -> str:
    """A track of a guest that waits at a party; the number of the party."""
    mine = going(database)
    bot.start(ANNA, code_of(database, mine))
    bot.file(ANNA, body, **more)
    read(database, bot)
    return mine


async def _first(hall: Hall) -> UUID:
    return (await hall.offers())[0].id


def test_a_track_that_is_taken_is_a_track_of_the_party(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """By its tags, with the type it is of, under a name of its own; a press more
    changes nothing. The file as comms brought it is named to be deleted."""
    body = mp3("a", ("Truth", "Tags"))
    mine = offered(migrated_db, bot, body, title="Lie", mime_type="text/html")

    async def run(hall: Hall) -> list[object]:
        first = await _first(hall)
        said: list[object] = [getattr(await hall.yes(first), "status", None)]
        said.append(getattr(await hall.yes(first), "copies", None))
        await hall.go()
        said.append(getattr(await hall.yes(first), "status", None))
        return said

    assert in_hall(migrated_db, bot, run, s3) == ["asking", 1, "taken"]
    track = query_scalar(
        migrated_db,
        "SELECT concat_ws('|', t.party_id, title, artist, verdict, until) "
        "FROM tracks AS t",
    )
    assert track == f"{mine}|Truth|Tags"
    assert s3.types[-1] == "audio/mpeg"
    assert known(migrated_db, s3) == (1, 1, 2)
    # what the guest's telephone called text/html is not what a link is made to
    apart = "SELECT t.id <> o.file_id AND t.file_id IS NULL AND o.track_id = t.id "
    assert query_scalar(migrated_db, f"{apart} FROM tracks AS t, offers AS o") is True
    kept = "SELECT not_before > now() + interval '1 hour' FROM leftovers"
    assert query_scalar(migrated_db, kept) is True
    assert "X-Amz-Expires=3600" in bot.links[0]


def test_the_host_is_refused(migrated_db: str, bot: Bot, s3: Double) -> None:
    """In the words of the limits of an upload; the offer waits as it did."""
    mine = offered(migrated_db, bot, mp3("a"))

    async def yes(hall: Hall) -> object:
        return await hall.yes(await _first(hall), low=low)

    low = True
    assert in_hall(migrated_db, bot, yes, s3) is Refusal.NO_DISK
    low = False
    execute(migrated_db, rows(mine, TRACKS_MOST))
    assert in_hall(migrated_db, bot, yes, s3) is Refusal.TOO_MANY
    execute(migrated_db, "DELETE FROM tracks")
    full = (ROOM - RESERVED) // (50 * 2**20)
    # over all the parties of the host
    execute(migrated_db, rows(going(migrated_db), full + 1, 50 * 2**20))
    assert in_hall(migrated_db, bot, yes, s3) is Refusal.NO_ROOM
    execute(migrated_db, "DELETE FROM tracks")
    execute(
        migrated_db,
        "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours'",
    )
    assert in_hall(migrated_db, bot, yes, s3) is Refusal.OVER
    assert there(migrated_db).endswith(":waiting")


def test_an_offer_on_its_way_holds_its_place(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Two offers, one place: the second is refused though no track is there yet."""
    mine = offered(migrated_db, bot, mp3("a"))
    bot.file(ANNA, mp3("b"))
    read(migrated_db, bot)
    execute(migrated_db, rows(mine, TRACKS_MOST - 1))

    async def run(hall: Hall) -> list[object]:
        one, two = [each.id for each in await hall.offers()]
        said: list[object] = [isinstance(await hall.yes(one), Offer)]
        said.append(await hall.yes(two))
        await hall.go()
        said.append(await hall.yes(two))
        return said

    said = in_hall(migrated_db, bot, run, s3)
    assert said == [True, Refusal.TOO_MANY, Refusal.TOO_MANY]
    count = f"SELECT count(*) FROM tracks WHERE party_id = '{mine}'"  # noqa: S608
    assert query_scalar(migrated_db, count) == TRACKS_MOST


@pytest.mark.parametrize(
    ("body", "why"),
    [(b"", "not_music"), (b"<html>", "not_music"), (b"PK\3\4" * 999, "not_music")],
)
def test_a_file_that_is_no_music_is_no_track(
    migrated_db: str, bot: Bot, s3: Double, body: bytes, why: str
) -> None:
    offered(migrated_db, bot, body)

    async def run(hall: Hall) -> None:
        await hall.yes(await _first(hall))
        await hall.go()

    in_hall(migrated_db, bot, run, s3)
    assert (
        query_scalar(migrated_db, "SELECT status || why FROM offers") == f"failed{why}"
    )
    assert known(migrated_db, s3) == (0, 1, 1)


def test_the_file_the_party_has_already(migrated_db: str, bot: Bot, s3: Double) -> None:
    """Under another name of Telegram, or uploaded by the host: the bytes are one."""
    offered(migrated_db, bot, mp3("a"))
    bot.file(ANNA, mp3("a"))
    read(migrated_db, bot)

    async def run(hall: Hall) -> list[str]:
        for each in await hall.offers():
            await hall.yes(each.id)
            await hall.go()
        return [f"{each.status}{each.why or ''}" for each in await hall.offers()]

    assert in_hall(migrated_db, bot, run, s3) == ["taken", "failedtwice"]
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 1


def test_one_the_net_did_not_bring_waits_again(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Changed by MX-16: after three copies that did not come the offer had failed, and
    could be sent beside itself. It waits, so it is sent once, and is taken again."""
    offered(migrated_db, bot, mp3("a"), file_unique="u")
    bot.outcome = ("failed", "storage_refused")

    async def run(hall: Hall) -> list[object]:
        first = await _first(hall)
        await hall.yes(first)
        await hall.go()
        said: list[object] = [f"{o.status} {o.why}" for o in await hall.offers()]
        said.append(len(set(bot.links)))
        bot.file(ANNA, mp3("a"), file_unique="u")
        await hall.read()
        bot.outcome = ("stored", None)
        await hall.yes(first)
        await hall.go()
        return said

    said = in_hall(migrated_db, bot, run, s3)
    assert said == ["waiting again", 3]
    assert there(migrated_db).endswith("taken")
    assert query_scalar(migrated_db, "SELECT count(*) FROM offers") == 1


def test_the_end_of_a_copy_is_asked_for_when_it_does_not_come(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    offered(migrated_db, bot, mp3("a"))
    bot.tells = False
    soon = "UPDATE offers SET again_at = now()"

    async def run(hall: Hall) -> None:
        await hall.yes(await _first(hall))
        await hall.go()

    in_hall(migrated_db, bot, run, s3)
    assert there(migrated_db).endswith("copying")
    execute(migrated_db, soon)
    in_hall(migrated_db, bot, Hall.go, s3)
    assert there(migrated_db).endswith("taken")


@pytest.mark.parametrize("outcome", ["stored", "failed"])
def test_a_result_that_is_late_is_nothing(
    migrated_db: str, bot: Bot, s3: Double, outcome: str
) -> None:
    """Another event of the same key, when the track is there."""
    offered(migrated_db, bot, mp3("a"))

    async def run(hall: Hall) -> None:
        await hall.yes(await _first(hall))
        await hall.go()
        bot.end(next(iter(bot.copies)), outcome, None)
        await hall.go()

    in_hall(migrated_db, bot, run, s3)
    assert there(migrated_db).endswith(":taken")
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 1


def test_a_result_of_a_strange_key_is_nothing(migrated_db: str, bot: Bot) -> None:
    mine = offered(migrated_db, bot, mp3("a"))
    offer = query_scalar(migrated_db, "SELECT id::text FROM offers")
    for key in (str(uuid4()), str(offer), f"{offer}:{uuid4()}", ""):
        bot.end(key, "stored", None)
    read(migrated_db, bot)
    assert there(migrated_db) == f"{ANNA}:{mine}:waiting"


# -- the names -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Анна Петрова", "Анна"),
        ("  Boris\tX", "Boris"),
        ("🎄 Анна", "Анна"),
        ("🎄", ""),
        ("", ""),
        ("...", ""),
        ("Хуйло", ""),
        ("xyй", ""),
        ("fuck you", ""),
        ("t.me/spam", ""),
        ("spam.ru", ""),
        ("@spam", ""),
        ("89991234567", ""),
        ("<b>Анна</b>", "<b>Анна</b>"),
        ("a" * 200, "a" * 20),
        ("Bo\u202ery", "Bory"),
        ("Анна\0", "Анна"),
        ("007", "007"),
    ],
)
def test_the_name_all_may_see(given: str, shown: str) -> None:
    assert first_name(given) == shown


# -- what is no longer anybody's -------------------------------------------------------


def test_a_guest_with_nothing_left_is_forgotten(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Whoever is at a party that is not closed stays, however long they are silent."""
    offered(migrated_db, bot, mp3("a"))
    bot.start(BORIS, None)
    read(migrated_db, bot)
    told(migrated_db)
    execute(
        migrated_db,
        "UPDATE guests SET seen_at = now() - interval '25 hours'",
        "UPDATE events_seen SET at = now() - interval '7 days 23 hours'",
    )
    in_hall(migrated_db, bot, Hall.tidy, s3)
    names = "SELECT string_agg(telegram_id::text, ' ') FROM guests"
    assert query_scalar(migrated_db, names) == str(ANNA)
    (gone,) = letters(migrated_db)
    assert (gone["telegram_id"], gone["active"]) == (None, False)
    assert query_scalar(migrated_db, "SELECT count(*) FROM events_seen") == 3
    execute(
        migrated_db,
        "UPDATE parties SET starts_at = now() - interval '9 days', "
        "ends_at = now() - interval '8 days'",
        "UPDATE events_seen SET at = now() - interval '8 days 1 hour'",
    )
    in_hall(migrated_db, bot, Hall.tidy, s3)
    assert [
        query_scalar(migrated_db, f"SELECT count(*) FROM {each}")  # noqa: S608
        for each in ALL
    ] == [0, 0, 0]


def test_a_host_who_is_a_guest_is_touched_by_nothing_of_it(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """The host of the party is the person of the same number of Telegram. The guest
    goes; the host, their session and their party stay, and comms is told to delete
    nobody: that would take all the person sent the bot, by the number.

    Changed by MX-16: comms is told of the host too, who has started the bot now."""
    mine = party(migrated_db, "-9 days", "-8 days")
    execute(
        migrated_db,
        "INSERT INTO sessions (token_hash, user_id, expires_at) "
        "SELECT 'x', id, now() + interval '1 day' FROM users",
    )
    bot.start(HOST, code_of(migrated_db, mine))
    read(migrated_db, bot)
    host, guest = [each.get("recipient_id") for each in letters(migrated_db)[:2]]
    execute(migrated_db, "UPDATE guests SET seen_at = now() - interval '25 hours'")
    in_hall(migrated_db, bot, Hall.tidy, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 0
    rest = "SELECT u.id::text FROM users AS u JOIN sessions ON user_id = u.id"
    assert host == query_scalar(
        migrated_db,
        f"{rest} JOIN parties ON owner_id = u.id WHERE telegram_id = {HOST}",
    )
    assert host not in (None, guest)
    events = "SELECT string_agg(DISTINCT event, ' ') FROM letters"
    assert query_scalar(migrated_db, events) == "notification_request user_upserted"
    told_of = [
        (each["recipient_id"], each["active"])
        for each in letters(migrated_db)
        if "recipient_id" in each
    ]
    assert told_of == [(host, True), (guest, True), (guest, False)]
