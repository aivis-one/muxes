"""The probes of MX-16 that need no server: the word of the host on the track of a
guest, whatever happens around it. The whole way, with comms itself and the sound, is
``probes/test_guests.py``."""

import asyncio
import contextlib
import random
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from alembic import command

from app.guests import asks, offers
from app.guests.comms import InboundError
from app.guests.offers import Word
from app.music.places import TRACKS_MOST
from app.parties.locks import hold_party
from app.queue import store
from app.queue.order import (
    Anew,
    Answer,
    Ask,
    Change,
    Enter,
    Failed,
    Finished,
    Leave,
    Shuffle,
    Skip,
    Started,
    State,
    Tuned,
    Turn,
    Why,
    after,
)
from app.queue.tempo import UNKNOWN, Tempo
from tests.conftest import alembic_config, execute, query_scalar
from tests.hall import Hall, code_of, going, in_hall, there
from tests.inbound_double import Bot, Letter, Shown, inbound_double
from tests.music import rows
from tests.s3_double import Double, s3_double
from tests.sounds import mp3

ANNA, BORIS, HOST = 7000000001, 7000000002, 7


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


def offered(database: str, bot: Bot, count: int = 1, **more: object) -> str:
    """A party of the host, who has started the bot, and tracks of a guest there."""
    mine = going(database)
    bot.start(HOST, None)
    bot.start(ANNA, code_of(database, mine), name="Anna Smith")
    for each in range(count):
        bot.file(
            ANNA,
            mp3(str(each)),
            **{"title": f"Song {each}", "name": "Anna Smith", **more},
        )
    return mine


def to_guests(bot: Bot) -> list[str]:
    """What the guests were told of their offers, the welcome aside."""
    said = [each.types[0] for each in bot.chats if each.types[0].startswith("offer.")]
    return [each for each in said if each != "offer.taken"]


async def _first(hall: Hall) -> UUID:
    return (await hall.offers())[0].id


async def _status(hall: Hall) -> list[str]:
    return [f"{each.status} {each.why or ''}".strip() for each in await hall.offers()]


# -- 2: the presses --------------------------------------------------------------------


def test_probe_MX_16_presses(migrated_db: str, bot: Bot, s3: Double) -> None:
    """Twice; from the chat and from the cabinet at once; yes and no at once: the first
    under the lock is the word, and there is one message and one answer."""
    offered(migrated_db, bot, 3)

    async def run(hall: Hall) -> None:
        await hall.settle()
        chats = bot.asks()
        assert [each.types for each in chats] == [["ask.new"]] * 3
        assert chats[0].about["guest"] == "Anna"
        assert chats[0].about["length"] == "1:40"
        assert chats[0].file in bot.bodies
        one, two, three = [each.id for each in await hall.offers()]
        yes = chats[0].buttons["yes"]
        bot.press(HOST, chats[0], "yes")
        bot.came("press", HOST, data=yes, message=chats[0].ref)
        await hall.settle()
        assert await hall.decide(one, yes=False) is Word.PASSED

        bot.press(HOST, chats[1], "no")
        both = await asyncio.gather(
            hall.read(), hall.decide(two), hall.decide(two, yes=False)
        )
        assert both[1:].count(Word.DONE) <= 1
        assert set(both[1:]) <= {Word.DONE, Word.PASSED}
        await hall.settle()

        said = list(
            await asyncio.gather(
                *(hall.decide(three, yes=n % 2 == 0) for n in range(8))
            )
        )
        assert said.count(Word.DONE) == 1
        assert said.count(Word.PASSED) == 7
        await hall.settle()
        await hall.measure()
        await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    chats = bot.asks()
    assert len(chats) == 3
    assert chats[0].types[-1] == "ask.taken"
    for each, status in zip(chats, there(migrated_db).split(), strict=True):
        assert each.buttons == {}
        ends = {"queued": "ask.taken", "declined": "ask.declined"}
        assert each.types[-1] == ends[status.split(":")[2]]
    assert len(to_guests(bot)) == 3
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0


def test_a_press_in_a_day_and_after_the_end(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    offered(migrated_db, bot, 3)
    over = "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours'"

    async def run(hall: Hall) -> None:
        await hall.settle()
        chats = bot.asks()
        late = "UPDATE offers SET created_at = created_at - interval '1 day'"
        await asyncio.to_thread(execute, migrated_db, late)
        bot.press(HOST, chats[0], "no")
        await hall.settle()
        assert chats[0].types[-1] == "ask.declined"
        await asyncio.to_thread(execute, migrated_db, over)
        bot.press(HOST, chats[1], "yes")
        await hall.settle()
        assert (chats[1].types[-1], chats[1].buttons) == ("ask.over", {})
        # the third nobody pressed: it says the truth by itself
        await hall.tidy()
        await hall.settle()
        assert (chats[2].types[-1], chats[2].buttons) == ("ask.over", {})
        assert await _status(hall) == ["declined", "failed over", "failed over"]

    in_hall(migrated_db, bot, run, s3)
    assert to_guests(bot) == ["offer.declined"]


@pytest.mark.parametrize("known", [True, False])
def test_a_party_deleted_with_a_track_that_waits(
    migrated_db: str, bot: Bot, s3: Double, known: bool
) -> None:
    """The message says so though the party and the offer are gone, and even if comms
    had not told yet that it is in the chat; then nothing is kept of it."""
    mine = offered(migrated_db, bot)

    async def run(hall: Hall) -> None:
        if known:
            await hall.settle()
        else:
            await hall.read()
            for _ in range(2):  # it is made, and asked for
                await _ask(hall)
            await hall.deliver()
        async with hall.own.sessions.begin() as session:
            held = await hold_party(session, UUID(mine), owner_id=None)
            assert held is not None
            await offers.drop(held)
            await session.delete(held.party)
        await hall.settle()
        (chat,) = bot.asks()
        assert (chat.types[-1], chat.buttons) == ("ask.deleted", {})
        bot.came("press", HOST, data=f"yes:{uuid4()}", message=chat.ref)
        await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0


async def _ask(hall: Hall) -> bool:
    return await asks.go_on(hall.own, hall.comms)


# -- 3: the strangers ------------------------------------------------------------------


def test_probe_MX_16_strangers(migrated_db: str, bot: Bot, s3: Double) -> None:
    """Another host, the guest, a number of nobody, words of nobody: nothing changes,
    and the host's own message is as it was."""
    offered(migrated_db, bot)
    other = going(migrated_db)
    person = "INSERT INTO users (id, telegram_id, bot_access) VALUES ('{}', {}, true)"
    execute(migrated_db, person.format(uuid4(), 8), person.format(uuid4(), BORIS))
    execute(
        migrated_db,
        "UPDATE parties SET owner_id = (SELECT id FROM users WHERE telegram_id = 8) "  # noqa: S608
        f"WHERE id = '{other}'",
    )

    async def run(hall: Hall) -> None:
        await hall.settle()
        (chat,) = bot.asks()
        yes = chat.buttons["yes"]
        for who in (8, ANNA, BORIS, 9):
            bot.came("press", who, data=yes, message=chat.ref)
        for data in (f"yes:{uuid4()}", "yes:", "", f"maybe:{yes[4:]}", yes[4:], "yes"):
            bot.came("press", HOST, data=data, message=chat.ref)
        await hall.settle()
        assert await _status(hall) == ["waiting"]
        assert set(chat.types) == {"ask.new"}
        assert chat.buttons["yes"] == yes
        # the other host names it at their own party
        async with hall.own.sessions.begin() as session:
            held = await hold_party(session, UUID(other), owner_id=None)
            assert held is not None
            first = await _first(hall)
            said = await offers.decide(held, first, yes=True, disk_is_low=False)
            assert said is None

    in_hall(migrated_db, bot, run, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 0


# -- 4: the queue ----------------------------------------------------------------------


def _change(state: State, chance: random.Random, asked: int) -> Change:
    turn = chance.choice(state.turns) if state.turns else Turn(uuid4(), uuid4())
    sounds = state.playing.play if state.playing else uuid4()
    nearest = state.turns[0].play if state.turns else uuid4()
    every: list[Change] = [
        *[Started(nearest)] * 6,
        *[Tuned()] * 5,
        *[Ask(uuid4(), asked)] * 4,
        # one that was taken later may be here sooner
        Ask(uuid4(), max(1, asked - 2)),
        Finished(sounds),
        Failed(turn.play, Why.FILE),
        Skip(sounds),
        *[Shuffle(state.mix)] * 3,
        *[Enter([uuid4() for _ in range(chance.randint(1, 3))])] * 2,
        Leave([turn.track]),
    ]
    return Anew() if chance.random() < 0.01 else chance.choice(every)


def _awaited(state: State) -> dict[UUID, tuple[int, int]]:
    """The tracks of guests that have not sounded: where each is, and its number."""
    return {t.track: (n, t.asked) for n, t in enumerate(state.turns) if t.asked}


def _soon(before: State, state: State, change: Change) -> None:
    """What a guest is promised, at one step."""
    then, now = _awaited(before), _awaited(state)
    # the nearest is with the screen, though one taken sooner comes behind it
    numbers = [asked for at, asked in now.values() if at > 0]
    assert numbers == sorted(numbers)
    if isinstance(change, Ask):
        own, _ = now[change.track]
        sooner_ones = [at for at, asked in now.values() if asked < change.asked]
        within = 2 if state.playing is not None else 0
        assert own <= within or own == sooner_ones[-1] + 1
    for track, (at, asked) in now.items():
        if track not in then:
            continue
        sooner = isinstance(change, Ask) and change.asked < asked
        assert at <= then[track][0] + sooner  # never put off, but by one before it
    if isinstance(change, (Tuned, Shuffle, Ask, Enter)) and before.playing is not None:
        old = before.turns[:1]
        others_there = old and old[0].track != before.playing.track
        if others_there and not (isinstance(change, Enter) and old[0].heard):
            assert state.turns[0] == old[0]  # the screen has it
    if isinstance(change, Anew):
        assert not now


@pytest.mark.parametrize("size", [0, 1, 2, 4, 12])
def test_probe_MX_16_queue(size: int) -> None:
    """Yeses, tempos, skips and shuffles by chance, together: a guest is heard within
    three, those before them not counted; and all the queue promised before is so: each
    track once, the nearest stays, none twice running."""
    done = set()
    for seed in range(150):
        chance = random.Random(seed)  # noqa: S311
        tempos: dict[UUID, Tempo] = {}
        state, last, asked = State(), None, 1
        some = Enter([uuid4() for _ in range(size)])
        state, _ = after(state, some, chance.getrandbits(64), tempos)
        for _ in range(150):
            change = _change(state, chance, asked)
            many = len(state.turns) > size + 4
            if isinstance(change, (Enter, Ask)) and many:
                continue
            if isinstance(change, Ask):
                if any(each.asked == change.asked for each in state.turns):
                    continue
                asked = max(asked, change.asked) + 1
            if isinstance(change, Tuned):
                for turn in state.turns:
                    bpm = chance.uniform(90, 150)
                    tempos[turn.track] = chance.choice([Tempo(bpm, bpm), UNKNOWN])
            before = state
            state, answer = after(before, change, chance.getrandbits(64), tempos)
            if answer is not Answer.DONE:
                assert state == before
                continue
            done.add(type(change).__name__)
            found = [each.track for each in state.turns]
            assert len(found) == len(set(found))
            if isinstance(change, Started):
                last = before.turns[0].track
                assert found == [*[t.track for t in before.turns[1:]], last]
            elif isinstance(change, Anew):
                last = None
            elif not isinstance(change, (Leave, Failed)):
                assert set(found) >= {each.track for each in before.turns}
            if len(found) > 1 and last is not None:
                assert found[0] != last
            _soon(before, state, change)
    assert done >= {"Started", "Ask", "Shuffle", "Enter", "Leave", "Failed", "Tuned"}


def test_a_guest_comes_nearer_to_be_joined_and_never_goes_back() -> None:
    one, two, three, guest = (uuid4() for _ in range(4))
    state, _ = after(State(), Enter([one]), 1)
    state, _ = after(state, Started(state.turns[0].play), 1)
    for each in (two, three):
        state, _ = after(state, Enter([each]), 1)
    near = state.turns[0].track
    state, _ = after(state, Ask(guest, 1), 1)
    assert state.turns[2].track == guest
    tempos = {near: Tempo(100, 100), guest: Tempo(100, 100)}
    state, answer = after(state, Tuned(), 1, tempos)
    assert (answer, state.turns[1].track) == (Answer.DONE, guest)
    state, _ = after(state, Tuned(), 1, {**tempos, near: Tempo(140, 140)})
    assert state.turns[1].track == guest


# -- 5: what fails ---------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_probe_MX_16_failures(
    migrated_db: str, bot: Bot, s3: Double, seed: int
) -> None:
    """comms, the storage and the worker fail at every step, by chance: in the end the
    last message says what is, the track is one, and the guest has one answer."""
    offered(migrated_db, bot)
    chance = random.Random(seed)  # noqa: S311
    failing = True

    def fail(_: str) -> tuple[int, str] | None:
        return (503, "{}") if failing and chance.random() < 0.4 else None

    def refuses(letter: Letter) -> str | None:
        # of an answer to a guest comms has tries of its own, and no one asks of its end
        mine = letter.type.startswith("ask.")
        lost = failing and mine and chance.random() < 0.3
        return "transient_exhausted" if lost else None

    async def tried(hall: Hall) -> None:
        for _ in range(40):
            await asyncio.to_thread(execute, migrated_db, *_no_pauses)
            with contextlib.suppress(InboundError):
                await hall.settle()
                return

    async def run(hall: Hall) -> None:
        nonlocal failing
        bot.fail, bot.refuses = fail, refuses
        pressed = False
        for turn in range(30):
            s3.answers = [(503, "SlowDown") if chance.random() < 0.3 else (200, "")]
            await tried(hall)
            await asyncio.to_thread(execute, migrated_db, *_no_pauses)
            chats = [each for each in bot.asks() if "yes" in each.buttons]
            if chats and (not pressed or turn % 5 == 0):
                bot.press(HOST, chats[-1], "yes")
                pressed = True
            if chance.random() < 0.3:
                await hall.measure()
        failing = False
        s3.answers = [(200, "")]
        for _ in range(4):
            await asyncio.to_thread(execute, migrated_db, *_no_pauses)
            await hall.settle()
            for each in bot.asks():
                if "yes" in each.buttons:
                    bot.press(HOST, each, "yes")
            await hall.settle()
            await hall.measure()
            await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    assert there(migrated_db).endswith(":queued")
    assert query_scalar(migrated_db, "SELECT count(*) FROM turns") == 1
    # one whose edit came to nothing gives way to a new one, and is let be
    assert bot.asks()[-1].types[-1] == "ask.taken"
    assert to_guests(bot) == ["offer.playing"]


_no_pauses = (
    "UPDATE offers SET again_at = now() WHERE again_at IS NOT NULL",
    "UPDATE asks SET again_at = now() WHERE again_at IS NOT NULL",
)


def test_the_host_is_refused_and_told_why(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Each refusal has its words and gives the buttons back, the same twice too."""
    mine = offered(migrated_db, bot)

    async def run(hall: Hall) -> None:
        await hall.settle()
        (chat,) = bot.asks()
        first = await _first(hall)
        assert await hall.decide(first, low=True) is Word.NO_DISK
        await hall.settle()
        assert (chat.types[-1], sorted(chat.buttons)) == ("ask.no_disk", ["no", "yes"])
        await asyncio.to_thread(execute, migrated_db, rows(mine, TRACKS_MOST))
        for _ in range(2):
            bot.press(HOST, chat, "yes")
            await hall.settle()
            assert (chat.types[-1], chat.about["most"]) == ("ask.full", "200")
            assert sorted(chat.buttons) == ["no", "yes"]
        await asyncio.to_thread(execute, migrated_db, "DELETE FROM tracks")
        bot.outcome = ("failed", "storage_refused")
        bot.press(HOST, chat, "yes")
        await hall.settle()
        assert (chat.types[-1], sorted(chat.buttons)) == ("ask.again", ["no", "yes"])
        assert await _status(hall) == ["waiting again"]
        bot.outcome = ("stored", None)
        bot.press(HOST, chat, "yes")
        await hall.settle()
        assert chat.types[-1] == "ask.loading"

    in_hall(migrated_db, bot, run, s3)
    assert to_guests(bot) == []


@pytest.mark.parametrize(
    ("outcome", "body", "verdict", "host", "guest"),
    [
        (("failed", "gone"), b"", None, "ask.broken", "offer.broken"),
        (("failed", "too_large"), b"", None, "ask.broken", "offer.broken"),
        (("stored", None), b"<html>", None, "ask.broken", "offer.broken"),
        (("stored", None), None, "unplayable", "ask.broken", "offer.broken"),
        (("stored", None), None, "", "ask.removed", "offer.declined"),
        (("stored", None), None, "ok", "ask.taken", "offer.playing"),
    ],
)
def test_what_became_of_a_track_is_told_to_both(
    migrated_db: str,
    bot: Bot,
    s3: Double,
    outcome: tuple[str, str | None],
    body: bytes | None,
    verdict: str | None,
    host: str,
    guest: str,
) -> None:
    mine = going(migrated_db)
    bot.start(HOST, None)
    bot.start(ANNA, code_of(migrated_db, mine))
    bot.file(ANNA, mp3("a") if body is None else body, file_unique="u")
    bot.outcome = outcome

    async def run(hall: Hall) -> None:
        await hall.settle()
        (chat,) = bot.asks()
        bot.press(HOST, chat, "yes")
        await hall.settle()
        if verdict == "ok":
            await hall.measure()
        elif verdict == "":
            await asyncio.to_thread(execute, migrated_db, "DELETE FROM tracks")
        elif verdict is not None:
            said = "UPDATE tracks SET verdict = 'unplayable'"
            await asyncio.to_thread(execute, migrated_db, said)
        await hall.settle()
        assert (chat.types[-1], chat.buttons) == (host, {})

    in_hall(migrated_db, bot, run, s3)
    assert to_guests(bot) == [guest]
    # one that is no good may be sent again
    bot.file(ANNA, mp3("b"), file_unique="u")
    in_hall(migrated_db, bot, Hall.settle, s3)
    assert (to_guests(bot)[1:] == ["offer.same"]) is (verdict == "ok")


def test_the_same_track_by_other_bytes_and_a_declined_one(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    offered(migrated_db, bot)
    bot.file(ANNA, mp3("0"), file_unique="x")
    bot.file(ANNA, mp3("9"), file_unique="no")

    async def run(hall: Hall) -> None:
        await hall.settle()
        for chat, word in zip(bot.asks(), ("yes", "yes", "no"), strict=True):
            bot.press(HOST, chat, word)
            await hall.settle()
        bot.file(ANNA, mp3("9"), file_unique="no")
        await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    last = [each.types[-1] for each in bot.asks()]
    assert last == ["ask.loading", "ask.twice", "ask.declined"]
    assert to_guests(bot) == ["offer.twice", "offer.declined", "offer.refused"]


# -- 6: a crowd ------------------------------------------------------------------------


def test_probe_MX_16_a_crowd(migrated_db: str, bot: Bot) -> None:
    """Fifty guests, three tracks each: the host has every one, in the order they came;
    an answer to a guest is a letter of another type, and none waits for these: that
    comms keeps the two apart is told by the profile (``lane``)."""
    mine = going(migrated_db)
    code = code_of(migrated_db, mine)
    bot.start(HOST, None)
    for each in range(50):
        bot.start(ANNA + each, code)
    for turn in range(3):
        for each in range(50):
            bot.file(ANNA + each, title=f"{turn} {each}")

    async def run(hall: Hall) -> None:
        await hall.read()
        await hall.deliver()
        taken = [each for each in bot.chats if each.types == ["offer.taken"]]
        assert len(taken) == 150
        assert bot.asks() == []
        await hall.settle()

    in_hall(migrated_db, bot, run)
    names = [each.about["track"] for each in bot.asks()]
    assert names == [f"Band — {t} {g}" for t in range(3) for g in range(50)]
    due = "SELECT count(*) FROM asks WHERE again_at IS NOT NULL"
    assert query_scalar(migrated_db, due) == 0


# -- 7: hostile words ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "title", "types", "guest"),
    [
        ("<b>x</b>", "<a href='tg://x'>y</a>", "ask.new", "<b>x</b>"),
        ("{track}", "{guest}{0}%s", "ask.new", "{track}"),
        ("a" * 200, "b" * 1000, "ask.new", "a" * 20),
        ("t.me/spam", "\u202egnos", "ask.new_nameless", ""),
        ("", "", "ask.new_nameless", ""),
    ],
)
def test_probe_MX_16_hostile_words(
    migrated_db: str, bot: Bot, name: str, title: str, types: str, guest: str
) -> None:
    """They go as values, which comms escapes; short enough for the words under a
    file; and the number of the offer is the only thing a button has."""
    mine = going(migrated_db)
    bot.start(HOST, None)
    bot.start(ANNA, code_of(migrated_db, mine), name=name)
    bot.file(ANNA, title=title, performer="", file_name="", name=name)
    in_hall(migrated_db, bot, Hall.settle)
    (chat,) = bot.asks()
    assert chat.types == [types]
    assert chat.about.get("guest", "") == guest
    assert 0 < len(chat.about["track"]) <= 100
    offer = query_scalar(migrated_db, "SELECT id::text FROM offers")
    assert chat.buttons == {"yes": f"yes:{offer}", "no": f"no:{offer}"}
    assert max(len(each.encode()) for each in chat.buttons.values()) <= 64


# -- 8: may the bot write --------------------------------------------------------------


def test_probe_MX_16_bot_access(migrated_db: str, bot: Bot, s3: Double) -> None:
    """The host never let the bot write; let it; blocked it; came back. The offers are
    decided all the while, and what waits comes when it may."""
    mine = going(migrated_db)
    execute(migrated_db, "UPDATE users SET bot_access = false")
    bot.start(ANNA, code_of(migrated_db, mine))
    bot.file(ANNA, title="1")
    bot.file(ANNA, title="2")
    lost = "SELECT bot_lost FROM users"

    async def run(hall: Hall) -> None:
        await hall.settle()
        assert bot.asks() == []
        assert await hall.decide(await _first(hall), yes=False) is Word.DONE
        bot.start(HOST, "host")
        await hall.settle()
        ready = [each.types for each in bot.chats if each.types[0] == "host.ready"]
        assert len(ready) == 1
        (one,) = bot.asks()
        assert one.about["track"] == "Band — 2"

        def blocked(letter: Letter) -> str | None:
            host = letter.type.startswith("ask.")
            return "message_rejected" if host else None

        bot.refuses = blocked
        bot.file(ANNA, title="3")
        await hall.settle()
        assert await asyncio.to_thread(query_scalar, migrated_db, lost) is True
        assert len(bot.asks()) == 1
        assert await hall.decide((await hall.offers())[1].id) is Word.DONE

        bot.refuses = lambda _: None
        bot.start(HOST, None)
        await hall.settle()
        assert await asyncio.to_thread(query_scalar, migrated_db, lost) is False
        assert [each.about["track"] for each in bot.asks()] == ["Band — 2", "Band — 3"]

    in_hall(migrated_db, bot, run, s3)


def test_one_bad_file_does_not_stop_the_bot(migrated_db: str, bot: Bot) -> None:
    """A file Telegram does not take: the same words with no file, with the buttons, and
    the host is not lost."""
    offered(migrated_db, bot, 2)
    bot.refuses = lambda letter: "message_rejected" if letter.telegram.file else None
    in_hall(migrated_db, bot, Hall.settle)
    chats = bot.asks()
    assert [(each.types, each.file) for each in chats] == [(["ask.new"], None)] * 2
    assert all(sorted(each.buttons) == ["no", "yes"] for each in chats)
    assert query_scalar(migrated_db, "SELECT bot_lost FROM users") is False


@pytest.mark.parametrize("why", ["transient_exhausted", "message_gone"])
def test_an_edit_with_buttons_that_came_to_nothing_is_a_new_message(
    migrated_db: str, bot: Bot, s3: Double, why: str
) -> None:
    """The host has no buttons by then: the track comes again, with both, and a press
    there decides. A last word has no buttons to give, and is only tried again."""
    offered(migrated_db, bot)

    async def run(hall: Hall) -> None:
        await hall.settle()
        (old,) = bot.asks()
        bot.refuses = lambda letter: why if letter.telegram.edit_of else None
        assert await hall.decide(await _first(hall), low=True) is Word.NO_DISK
        await hall.settle()
        _, new = bot.asks()
        assert (new.types, new.file) == (["ask.no_disk"], old.file)
        assert sorted(new.buttons) == ["no", "yes"]
        bot.refuses = lambda _: None
        bot.press(HOST, new, "no")
        await hall.settle()
        assert (new.types[-1], new.buttons) == ("ask.declined", {})
        assert len(bot.asks()) == 2

    in_hall(migrated_db, bot, run, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0


def test_an_edit_telegram_does_not_answer_holds_back_no_other(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """comms tries "loading" for minutes; the track is in the queue by then, and the
    message says so at once."""
    offered(migrated_db, bot)

    async def run(hall: Hall) -> None:
        await hall.settle()
        (chat,) = bot.asks()
        bot.refuses = lambda letter: "pending" if letter.type == "ask.loading" else None
        bot.press(HOST, chat, "yes")
        for _ in range(3):
            await hall.go()
            await _ask(hall)
            await hall.deliver()
        assert chat.types == ["ask.new"]
        await hall.measure()
        for _ in range(3):
            await hall.go()
            await _ask(hall)
            await hall.deliver()
        assert (chat.types, chat.buttons) == (["ask.new", "ask.taken"], {})
        await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0


def test_a_message_the_host_deleted(migrated_db: str, bot: Bot, s3: Double) -> None:
    """Something to decide yet: it is sent anew, the track too. Nothing: it is let
    be."""
    offered(migrated_db, bot, 2)

    async def run(hall: Hall) -> None:
        await hall.settle()
        gone: list[Shown] = bot.asks()
        for each in gone:
            each.there = False
        one, two = [each.id for each in await hall.offers()]
        assert await hall.decide(one, low=True) is Word.NO_DISK
        assert await hall.decide(two, yes=False) is Word.DONE
        await hall.settle()
        (new,) = bot.asks()[2:]
        assert (new.types, new.file) == (["ask.no_disk"], gone[0].file)

    in_hall(migrated_db, bot, run, s3)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 1


def test_a_host_starts_the_bot_and_a_stranger_does(migrated_db: str, bot: Bot) -> None:
    going(migrated_db)
    for who, code in ((HOST, None), (HOST, "host"), (ANNA, None), (ANNA, "host")):
        bot.start(who, code)
    in_hall(migrated_db, bot, Hall.settle)
    said = [each.types[0] for each in bot.chats]
    assert said == ["host.ready", "host.ready", "guest.no_party"]
    assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 1


def test_a_host_who_is_a_guest_of_their_own(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """Two people for comms with one number of Telegram: each has their own words."""
    mine = going(migrated_db)
    bot.start(HOST, None)
    bot.start(HOST, code_of(migrated_db, mine), second=1)
    bot.file(HOST, mp3("a"), second=2)

    async def run(hall: Hall) -> None:
        await hall.settle()
        (chat,) = bot.asks()
        bot.press(HOST, chat, "no")
        await hall.settle()

    in_hall(migrated_db, bot, run, s3)
    people = {each.to: each.types[-1] for each in bot.chats}
    assert sorted(people.values()) == ["ask.declined", "offer.declined"]


def test_the_step_of_the_decisions_keeps_the_offers(
    clean_db: str, bot: Bot, s3: Double
) -> None:
    """Down and up again on an evening that goes on: the offers stay, and what the
    schema before has no word for has come to nothing."""
    command.upgrade(alembic_config(), "head")
    offered(clean_db, bot, 3)

    async def run(hall: Hall) -> None:
        await hall.settle()
        one, two, three = [each.id for each in await hall.offers()]
        await hall.decide(one)
        await hall.settle()
        await hall.measure()
        await hall.settle()
        await hall.decide(two, yes=False)
        await hall.decide(three, low=True)
        assert await _status(hall) == ["queued", "declined", "waiting no_disk"]

    in_hall(clean_db, bot, run, s3)
    where = (
        "SELECT string_agg(concat_ws(' ', status, why), ',' ORDER BY title) FROM offers"
    )
    command.downgrade(alembic_config(), "0014")
    was = "failed queued,failed declined,waiting"
    assert query_scalar(clean_db, where) == was
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, where) == was
    assert query_scalar(clean_db, "SELECT count(*) FROM turns") == 1
    assert query_scalar(clean_db, "SELECT bool_and(takes_offers) FROM parties") is True


def test_a_track_outlives_the_name_of_its_guest(
    migrated_db: str, bot: Bot, s3: Double
) -> None:
    """In a week after the party its offers, the guests and the messages are gone,
    whether the music is kept for longer or not: the track is one of nobody's asking."""
    mine = offered(migrated_db, bot)
    ago = (
        "UPDATE parties SET starts_at = now() - interval '{0}' - interval '2 hours', "
        "ends_at = now() - interval '{0}'"
    )

    async def whose(hall: Hall) -> list[str | None]:
        async with hall.own.sessions() as session:
            view = await store.look(session, UUID(mine), owner_id=None)
        assert view is not None
        return [each.guest for each in view.next]

    async def run(hall: Hall) -> None:
        await hall.settle()
        bot.press(HOST, bot.asks()[0], "yes")
        await hall.settle()
        await hall.measure()
        await hall.settle()
        assert await whose(hall) == ["Anna"]
        silent = "UPDATE guests SET seen_at = now() - interval '2 days'"
        for days, name in (("6 days 23 hours", "Anna"), ("7 days 1 hour", None)):
            await asyncio.to_thread(execute, migrated_db, ago.format(days), silent)
            await hall.tidy()
            assert await whose(hall) == [name]

    in_hall(migrated_db, bot, run, s3)
    left = "SELECT (SELECT count(*) FROM offers) + (SELECT count(*) FROM asks)"
    assert query_scalar(migrated_db, left) == 0
    assert query_scalar(migrated_db, "SELECT count(*) FROM guests") == 0
    assert query_scalar(migrated_db, "SELECT count(*) FROM tracks") == 1


def test_nothing_is_kept_of_a_closed_party(migrated_db: str, bot: Bot) -> None:
    offered(migrated_db, bot)
    in_hall(migrated_db, bot, Hall.settle)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 1
    execute(
        migrated_db,
        "UPDATE parties SET starts_at = now() - interval '9 days', "
        "ends_at = now() - interval '8 days'",
        "UPDATE offers SET status = 'declined'",
    )
    in_hall(migrated_db, bot, Hall.tidy)
    assert query_scalar(migrated_db, "SELECT count(*) FROM asks") == 0
