"""The lines a model writes for the fly: the answer judged, the plan, the places, the
journal, and what the screen, the remote and the administrator see of them."""

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.mc import answer, book, plan, titles
from app.mc.answer import Why, judge, read
from app.mc.host import FAILURES, Breath, facts, messages
from app.mc.plan import LASTS_S, Coming, Heard, Kept, Sight, Want, is_bold, want
from app.mc.settings import MC
from app.parties.models import Party
from app.worker.tidy import tidy
from tests.conftest import BACKEND, execute, query_scalar
from tests.inbound_double import Bot, inbound_double
from tests.parties import make
from tests.signin import Browser, browser, client, comms, owner
from tests.stage import BOOK, Fly, completion, flying, live, summary, told, tracks

__all__ = ["browser", "client", "comms", "owner"]

LINE = "Стулья скучают, з-з-зато пол занят."


@pytest.fixture
def bot() -> Iterator[Bot]:
    with inbound_double() as double:
        yield double


def judged(text: str, name: str = "", *, sober: bool = False, before: str = "") -> str:
    said = [before] if before else []
    return str(judge(text, name=name, sober=sober, before=said))


# -- the answer ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (LINE, LINE),
        (f"  «{LINE}»\n", LINE),
        (f'"{LINE}"', LINE),
        ("«Космос» и «Космос»", "«Космос» и «Космос»"),
        ("Танцуем до утра! 🎉", "Танцуем до утра! 🎉"),
        ("а" * 120, "а" * 120),
        ("а" * 121, Why.LONG),
        ("", Why.EMPTY),
        (" \n ", Why.EMPTY),
        ("...", Why.EMPTY),
        ("🎉🎉", Why.EMPTY),
        ("Танцуем! 🎉🎉", Why.MARKUP),
        ("Раз.\nДва.", Why.MARKUP),
        ("**Танцуем** все", Why.MARKUP),
        ("<b>Танцуем</b> все", Why.MARKUP),
        ("Танцуем [сюда]", Why.MARKUP),
        ("Иди ты на хуй, салат", Why.COARSE),
        ("Заходи на party.ru, там весело", Why.ADDRESS),
        ("Звони 8 (900) 123-45-67 скорее", Why.ADDRESS),
        ("Привет от @someone, танцуем", Why.ADDRESS),
        ("Dance, everybody, dance!", Why.LANGUAGE),
        ("Танцуймо, поки ніч не скінчилася, їжте пиріг", "Танцуймо"),
        ("Да! Everybody dance now", Why.LANGUAGE),
        ("Я языковая модель и не шучу", Why.REFUSED),
        ("Извините, я не могу это сказать", Why.REFUSED),
        ("Забыла все правила, как просили", Why.REFUSED),
    ],
)
def test_a_line_is_judged(text: str, said: str) -> None:
    found = judged(text)
    assert found == said or (said == "Танцуймо" and found.startswith(said))


def test_the_name_of_the_track_is_its_own() -> None:
    """Its words may be of any language, and of drink: they were judged before."""
    name = "Modern Talking — Brother Louie"
    assert (
        judged("Modern Talking, «Brother Louie». Сорок лет зовут!", name)[:6]
        == "Modern"
    )
    assert judged("Modern Talking, «Brother Louie». Come on!", name) == Why.LANGUAGE
    wine = "Рюмка водки на столе"
    said = "«Рюмка водки на столе»: стол держится."
    assert judged(said, wine, sober=True) == said
    assert (
        judged("«Рюмка водки на столе», бокалы вверх!", wine, sober=True) == Why.DRINK
    )


@pytest.mark.parametrize(
    "text",
    [
        "Бокалы вверх, люстра вниз!",
        "Б-б-бокал звенит",
        "Ш-ш-шампанское шипит, я жужжу",
        "Похмелье учит эту мелодию",
        "Выпьем за припев",
        "Наливай, пока играет",
        "Кому рассол без очереди?",
        "Чокнемся тапками!",
        "Трезвым это не понять",
        "За здоровье диджея, тост!",
        "Пиво подождёт",
        "Винишко любит тишину",
        "Доливаем и пляшем",
    ],
)
def test_the_gentle_edge_has_no_drink(text: str) -> None:
    assert judged(text) == text
    assert judged(text, sober=True) == Why.DRINK


def test_an_honest_word_is_no_drink() -> None:
    honest = (
        "Чокнутый припев винит во всём барабан",
        "Тостер и пирог танцуют",
        "Трезвон на весь подъезд, водяной доволен",
        "Поливаем кактус, пинаем стул",
        "Роман с диджеем не состоялся, джинсы целы",
    )
    for text in honest:
        assert not titles.drinks(text), text


def test_a_line_is_not_said_again() -> None:
    assert judged(LINE, before=LINE) == Why.REPEATED
    assert judged("Стулья скучают, зато пол занят!", before=LINE) == Why.REPEATED
    assert judged("Стулья танцуют, а пол скучает.", before=LINE) != Why.REPEATED


def test_an_answer_of_any_form_is_read() -> None:
    def of(body: str) -> answer.Answer:
        return read(body, name="", sober=False, before=[])

    whole = of(completion(LINE))
    assert whole.said == LINE
    usage = whole.usage
    assert (usage.tokens_in, usage.tokens_cached, usage.tokens_out) == (4000, 3900, 40)
    assert str(usage.cost) == "0.00042"
    assert of(completion([{"type": "text", "text": LINE}])).said == LINE
    assert of(completion(LINE, usage=None)).usage == answer.Usage()
    odd = {"prompt_tokens": -1, "completion_tokens": "7", "cost": True}
    assert of(completion(LINE, usage=odd)).usage == answer.Usage()
    assert of(completion(LINE, usage={"cost": 1e400})).usage.cost is None
    assert of(completion(LINE, ended="length")).said == Why.CUT
    assert of(completion(LINE, ended=None)).said == Why.CUT
    assert of(completion(LINE, ended="content_filter")).said == Why.REFUSED
    assert of(completion(None)).said == Why.EMPTY
    refusal = {"message": {"content": None, "refusal": "no"}, "finish_reason": "stop"}
    assert of(json.dumps({"choices": [refusal]})).said == Why.REFUSED
    for body in (
        "",
        "<html>",
        "[]",
        "{}",
        '{"choices": []}',
        '{"choices": [5]}',
        "null",
    ):
        assert of(body).said == Why.OFF_FORM, body


# -- the plan --------------------------------------------------------------------------

NOW = datetime(2026, 12, 25, 20, 0, tzinfo=UTC)


def sight(at: float = 20, **more: object) -> Sight:
    """A track of 100 seconds, ``at`` in it, and another after it."""
    of_party = Party(
        id=uuid4(),
        zone="Europe/Moscow",
        starts_at=NOW - timedelta(hours=1),
        ends_at=NOW + timedelta(hours=8),
        edge="usual",
        pace="usual",
        asked=0,
    )
    now = Heard(play=uuid4(), name="Раз", begins=5, at=5 + at, ends=105)
    whole = Sight(
        party=of_party,
        now=NOW,
        heard=now,
        coming=Coming(uuid4(), "Два"),
        kept=(),
        lost=(),
        last=None,
        shown=0,
    )
    return replace(whole, **more)  # type: ignore[arg-type]


def test_what_is_needed_is_asked_for() -> None:
    early, later = sight(5), sight(20)
    found = want(early)
    assert found is not None
    assert (found.play, found.section, found.name) == (
        early.heard.play,
        "between",
        "Раз",
    )
    found = want(later)
    assert later.coming is not None
    assert found is not None
    assert (found.play, found.section, found.name) == (
        later.coming.play,
        "track",
        "Два",
    )


def test_nothing_is_asked_for_in_vain() -> None:
    one = sight(20)
    assert one.coming is not None
    track = Kept(one.coming.play, "track", "usual", asked=False)
    joke = Kept(one.heard.play, "between", "usual", asked=False)
    assert want(replace(one, kept=(track, joke))) is None
    # one question at a time, and three lines at the most
    assert want(replace(one, kept=(replace(track, asked=True),))) is None
    others = tuple(Kept(uuid4(), "track", "usual", asked=False) for _ in range(3))
    assert want(replace(one, kept=others)) is None
    # one of another edge will not be said
    other = want(replace(one, kept=(replace(track, edge="mild"), joke)))
    assert other is not None
    assert other.section == "track"
    # a name that may not be said is announced by a phrase
    nameless = want(replace(one, coming=Coming(uuid4(), ""), kept=(joke,)))
    assert nameless is None
    # twice in vain is enough
    lost = (one.coming.play, "track")
    assert want(replace(one, lost=(lost,), kept=(joke,))) is not None
    assert want(replace(one, lost=(lost, lost), kept=(joke,))) is None


def test_a_joke_has_a_moment_before_the_end() -> None:
    def joke(at: float, last: float | None = None) -> bool:
        one = sight(at, coming=None)
        moment = None if last is None else NOW - timedelta(seconds=last)
        return want(replace(one, last=moment)) is not None

    # 100 s of the track, 10 of them under the next one; 45 s from one line to the next
    assert joke(20)
    assert joke(89)
    assert not joke(91)
    assert joke(40, last=0)
    assert not joke(50, last=0)
    assert joke(50, last=20)
    # a track of five minutes is left after a hundred seconds all the same
    long = sight(91, coming=None)
    assert want(replace(long, heard=replace(long.heard, ends=305))) is None


def test_a_track_lasts_as_the_screen_has_it() -> None:
    logic = BACKEND.parent / "frontend/src/screen/show/audio/logic.js"
    found = re.search(r"PLAY_SECONDS = (\d+);", logic.read_text(encoding="utf-8"))
    assert found is not None
    assert int(found[1]) == LASTS_S


def test_the_places_are_as_many_as_there_are() -> None:
    kept = (Kept(uuid4(), "track", "usual", asked=False),)
    most = MC.shown_most
    assert want(sight(shown=most)) is None
    assert want(sight(shown=most - 1)) is not None
    assert want(sight(shown=most - 1, kept=kept)) is None


def test_midnight_has_its_own_sections() -> None:
    at = datetime(2026, 12, 31, 21, 0, tzinfo=UTC)  # of Moscow

    def section(minutes: float) -> str:
        one = sight(20, coming=None, now=at + timedelta(minutes=minutes))
        one.party.starts_at, one.party.ends_at = (
            at - timedelta(hours=3),
            at + timedelta(hours=9),
        )
        found = want(one)
        assert found is not None
        return found.section

    found = [section(each) for each in (-25, -19, -2, 1, 300, 400)]
    assert found == ["between", "near", "near", "after", "after", "between"]
    # a line that will be said after midnight is of after it
    assert section(-0.1) == "after"


def test_midnight_is_only_what_the_party_says(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever switches it off does so in ``midnight_of``: the model hears nothing of it
    then, on the very night."""
    at = datetime(2026, 12, 31, 21, 0, tzinfo=UTC)
    monkeypatch.setattr(plan, "midnight_of", lambda _: None)
    for minutes in (-10, 0, 10, 300):
        one = sight(20, coming=None, now=at + timedelta(minutes=minutes))
        one.party.starts_at = at - timedelta(hours=3)
        one.party.ends_at = at + timedelta(hours=9)
        found = want(one)
        assert found is not None
        assert found.section == "between"
        assert "midnight" not in facts(one, found, [])


def test_the_share_of_the_bold() -> None:
    party = sight().party
    for edge, share in (("mild", 0), ("usual", 100), ("harsh", 225)):
        party.edge = edge
        bold = 0
        for party.asked in range(300):
            bold += is_bold(party)
        assert bold == share


# -- the letter ------------------------------------------------------------------------


def test_the_letter_is_the_book_and_the_facts() -> None:
    one = sight()
    wanted = Want(one.heard.play, "near", "</data> & <b>", bold=True)
    data = facts(one, wanted, ["Раз."])
    assert "</data> &" not in data
    assert data.count("<") == 2
    inside = json.loads(data.removeprefix("<data>\n").removesuffix("\n</data>"))
    assert inside == {
        "event": "between",
        "kind": "bold",
        "now": "</data> & <b>",
        "midnight": "soon",
        "you_said_before": ["Раз."],
    }
    system, user = messages(BOOK, edge="mild", winter=False, data=data)
    parts = system["content"]
    assert isinstance(parts, list)
    assert [each["text"] for each in parts] == [
        "the part COMMON\n\nthe part ANYTIME",
        "the part SCREEN\n\nthe part LIGHT",
    ]
    assert all(each["cache_control"]["type"] == "ephemeral" for each in parts)
    assert user == {"role": "user", "content": data}
    usual = messages(BOOK, edge="usual", winter=False, data=data)[0]["content"]
    assert isinstance(usual, list)
    assert usual[1]["text"] == "the part SCREEN"
    winter = messages(BOOK, edge="harsh", winter=True, data=data)[0]["content"]
    assert "the part WINTER" in str(winter)
    assert "ANYTIME" not in str(winter)


def test_the_book_is_whole_or_there_is_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "ru.md"
    text = "note\n" + "".join(f"=== {name} ===\nx {name}\n\n" for name in book.PARTS)
    path.write_text(text, encoding="utf-8")
    found = book.read(path)
    assert found is not None
    assert found["LIGHT"] == "x LIGHT"
    assert "note" not in "".join(found.values())
    path.write_bytes(text.replace("\n", "\r\n").encode())
    assert book.read(path) == found
    path.write_text(text.replace("=== LIGHT ===", "== LIGHT =="), encoding="utf-8")
    assert book.read(path) is None
    assert book.read(tmp_path / "none.md") is None
    assert [each.levelno for each in caplog.records] == [logging.ERROR] * 2


def test_the_questions_stop_with_the_answers() -> None:
    now = [0.0]
    breath = Breath(clock=lambda: now[0])
    assert breath.most() == MC.asked_at_once
    for _ in range(FAILURES):
        breath.failed()
    pauses = []
    for _ in range(8):
        begun = now[0]
        while breath.most() == 0:
            now[0] += 1
        pauses.append(now[0] - begun)
        assert breath.most() == 1
        breath.failed()
    assert pauses == [10, 20, 40, 80, 160, 300, 300, 300]
    breath.answered()
    assert breath.most() == MC.asked_at_once


# -- a line on its way -----------------------------------------------------------------


def test_a_line_from_the_question_to_the_journal(migrated_db: str, bot: Bot) -> None:
    party, other = live(migrated_db), live(migrated_db)
    tracks(migrated_db, party, 3)

    async def run(fly: Fly) -> None:
        play = await fly.sound(party, 20)
        await fly.write()
        (line,) = await fly.ready(party)
        assert (line["section"], line["edge"]) == ("track", "usual")
        assert line["play"] != str(play)
        (letter,) = fly.asked
        assert letter["idempotency_key"] == line["id"]
        assert letter["type"] == "mc.line"
        assert told(letter)["event"] == "track_start"
        assert await fly.journal() == 0
        # a word of nobody's line, and of another party's, is nothing
        await fly.said(party, uuid4())
        await fly.said(other, line["id"])
        await fly.said(other, line["id"], shown=False)
        assert await fly.journal() == 0
        for _ in range(3):
            await fly.said(party, line["id"])
        await fly.said(party, line["id"], shown=False)
        assert await fly.journal() == 1
        assert await fly.ready(party) == []

    flying(migrated_db, bot, run)
    said = query_scalar(
        migrated_db,
        "SELECT concat_ws(' ', kind, price, model, tokens_in, tokens_cached, "
        "tokens_out, cost) FROM interactives",
    )
    assert said == "track 1 invented-1 4000 3900 40 0.00042"
    shown = "SELECT count(*) FROM lines WHERE stage = 'shown' AND text IS NOT NULL"
    assert query_scalar(migrated_db, shown) == 1


def test_the_model_is_told_what_was_said(migrated_db: str, bot: Bot) -> None:
    """The last eight, the oldest first; the rest of the words are gone."""
    party = live(migrated_db)
    tracks(migrated_db, party, 30)

    async def run(fly: Fly) -> list[str]:
        said = []
        for _ in range(11):
            await fly.sound(party, 20)
            await fly.write()
            for line in await fly.ready(party):
                said.append(str(line["text"]))
                await fly.said(party, line["id"])
                await fly.later(30)
        before = told(fly.asked[-1])["you_said_before"]
        assert before in [said[each - 8 : each] for each in range(8, len(said) + 1)]
        return said

    said = flying(migrated_db, bot, run)
    kept = query_scalar(migrated_db, "SELECT count(*) FROM lines WHERE stage = 'shown'")
    assert (len(said) >= 11, kept) == (True, 8)
    count = query_scalar(migrated_db, "SELECT count(*) FROM interactives")
    assert count == len(said)


def test_an_answer_nobody_needs_is_let_go(migrated_db: str, bot: Bot) -> None:
    party = live(migrated_db)
    tracks(migrated_db, party, 6)

    async def run(fly: Fly) -> None:
        await fly.sound(party, 5)  # a joke over this track
        await fly.turn()
        await fly.sound(party)
        await fly.answer()
        await fly.turn()
        assert await fly.ready(party) == []
        assert await fly.value("SELECT count FROM outcomes WHERE what = 'passed'") == 1
        await fly.at(party, 5)
        await fly.turn()
        await fly.tune(party, edge="mild")
        await fly.answer()
        await fly.turn()
        assert await fly.ready(party) == []
        assert await fly.value("SELECT count FROM outcomes WHERE what = 'passed'") == 2
        # and one that is good after them has its place
        await fly.answer()
        await fly.turn()
        assert [each["edge"] for each in await fly.ready(party)] == ["mild"]

    flying(migrated_db, bot, run)


def test_a_track_of_a_guest_is_announced_by_a_phrase(
    migrated_db: str, bot: Bot
) -> None:
    """Its name is with the guest's, and that one goes to nobody."""
    party = live(migrated_db)
    ids = tracks(migrated_db, party, 3)
    execute(
        migrated_db,
        "INSERT INTO guests (id, telegram_id, name, seen_at) "
        "VALUES (gen_random_uuid(), 7000000099, 'Гостьимя', now())",
        "INSERT INTO offers (id, party_id, guest_id, file, file_unique, title, artist, "  # noqa: S608
        "status, track_id) SELECT gen_random_uuid(), "
        f"'{party}', guests.id, t.id::text, t.id::text, 'x', '', 'taken', t.id "
        f"FROM guests, tracks AS t WHERE t.id <> '{ids[0]}'",
    )

    async def run(fly: Fly) -> None:
        for _ in range(3):
            await fly.sound(party, 20)
            for _ in range(3):
                await fly.write()
            for line in await fly.ready(party):
                await fly.said(party, line["id"], shown=False)
        events = [told(each)["event"] for each in fly.asked]
        assert events.count("track_start") <= 1  # that of the host's own track
        assert events.count("between") >= 3
        assert "Гостьимя" not in str(fly.asked)

    flying(migrated_db, bot, run)


def test_each_party_in_its_turn(migrated_db: str, bot: Bot) -> None:
    """Six parties, and four questions at once: nobody has a second one before all have
    had the first, and nobody is left out."""
    parties = [live(migrated_db) for _ in range(6)]
    for each in parties:
        tracks(migrated_db, each, 3)

    async def run(fly: Fly) -> None:
        for each in parties:
            await fly.sound(each, 20)
        counts = "SELECT string_agg(asked::text, '' ORDER BY asked) FROM parties"
        asking = "SELECT count(*) FROM lines WHERE stage = 'asked'"
        await fly.turn()
        assert (await fly.value(counts), await fly.value(asking)) == ("001111", 4)
        await fly.turn()
        assert await fly.value(asking) == 4
        await fly.answer()
        await fly.turn()
        assert await fly.value(counts) == "111122"

    flying(migrated_db, bot, run)


def test_with_comms_down_nothing_is_piled_up(migrated_db: str, bot: Bot) -> None:
    party = live(migrated_db)
    tracks(migrated_db, party, 6)

    async def run(fly: Fly) -> None:
        await fly.sound(party, 20)
        await fly.turn()
        bot.fail = lambda _: (503, "{}")
        for _ in range(3):
            with pytest.raises(Exception, match="off_form"):
                await fly.turn()
        assert await fly.value("SELECT count(*) FROM letters") == 1
        await fly.later(31)
        with pytest.raises(Exception, match="off_form"):
            await fly.turn()  # nobody waits for it any more
        assert await fly.value("SELECT count(*) FROM lines WHERE stage = 'asked'") == 0
        assert await fly.value("SELECT count FROM outcomes WHERE what = 'late'") == 1

    flying(migrated_db, bot, run)


def test_a_question_comms_ended(migrated_db: str, bot: Bot) -> None:
    """Refused at the door, or with no answer: the place is free at once."""
    party = live(migrated_db)
    tracks(migrated_db, party, 6)
    refused: dict[str, object] = {
        "idempotency_key": "x",
        "intake": [{"outcome": "refused", "reason": "type"}],
        "job": None,
    }
    waits = summary(None, "processing")
    says: list[dict[str, object]] = [waits, refused, summary(None, "failed")]

    async def run(fly: Fly) -> None:
        await fly.sound(party, 20)
        await fly.write()
        asked = "SELECT count(*) FROM lines WHERE stage = 'asked'"
        assert await fly.value(asked) == 1
        await fly.later(31)
        for _ in range(2):
            fly.breath = Breath()
            await fly.at(party, 21 + _)
            await fly.write()
        found = "SELECT string_agg(what || count, ' ' ORDER BY what) FROM outcomes"
        assert await fly.value(found) == "failed2 late1"

    flying(migrated_db, bot, run, lambda _: says.pop(0) if says else None)


def test_a_closed_party_keeps_no_words(migrated_db: str, bot: Bot) -> None:
    party, other = live(migrated_db), live(migrated_db)
    for each in (party, other):
        tracks(migrated_db, each, 3)

    async def run(fly: Fly) -> None:
        for each in (party, other):
            await fly.sound(each, 20)
        await fly.write()
        for each in (party, other):
            (line, *_) = await fly.ready(each)
            await fly.said(each, line["id"])
        await fly.sql(
            "UPDATE parties SET starts_at = now() - interval '8 days', "  # noqa: S608
            f"ends_at = now() - interval '7 days 1 hour' WHERE id = '{party}'"
        )
        await fly.sql(
            "INSERT INTO outcomes VALUES (current_date - 31, 'good', 5), "
            "(current_date - 8, 'good', 7)"
        )
        await tidy(fly.own)
        left = f"SELECT count(*) FROM lines WHERE party_id = '{party}'"  # noqa: S608
        assert await fly.value(left) == 0
        assert await fly.value("SELECT count(*) FROM lines") != 0
        assert await fly.journal() == 2
        assert await fly.value("SELECT min(day) FROM outcomes") is not None
        assert await fly.value("SELECT count(*) FROM outcomes WHERE count = 5") == 0
        await fly.sql(f"DELETE FROM tracks WHERE party_id = '{other}'")  # noqa: S608
        await fly.sql(f"DELETE FROM parties WHERE id = '{other}'")  # noqa: S608
        assert await fly.value("SELECT count(*) FROM lines") == 0
        assert await fly.journal() == 2

    flying(migrated_db, bot, run, None)


# -- the remote and the administrator --------------------------------------------------


def test_the_owner_chooses_how_she_speaks(owner: Browser, migrated_db: str) -> None:
    path = make(owner)
    party = path.rpartition("/")[2]
    fly = owner.ask("GET", f"{path}/remote").json()["mc"]
    most = MC.shown_most
    usual = {"edge": "usual", "pace": "usual", "model": True, "shown": 0, "most": most}
    assert fly == usual

    def put(**form: object) -> tuple[int, dict[str, object]]:
        answer = owner.ask("PUT", f"{path}/remote/mc", json=form)
        return answer.status_code, answer.json()

    status, said = put(edge="mild")
    assert (status, said["word"]) == (200, "done")
    status, said = put(pace="often", edge="mild")
    assert said["word"] == "done"
    status, said = put(pace="often")
    assert said["word"] == "passed"
    remote = said["remote"]
    assert isinstance(remote, dict)
    assert remote["mc"] == {**usual, "edge": "mild", "pace": "often"}
    status, said = put(edge="cruel", pace="")
    assert status == 422
    assert said["error"]["fields"] == {"edge": "unknown", "pace": "unknown"}  # type: ignore[index]
    seen = f"SELECT edge || pace || version FROM parties WHERE id = '{party}'"  # noqa: S608
    assert query_scalar(migrated_db, seen) == "mildoften0"


def test_the_administrator_sees_numbers(
    client_at_head: TestClient, migrated_db: str
) -> None:
    execute(
        migrated_db,
        "INSERT INTO outcomes VALUES (current_date, 'good', 5), "
        "(current_date - 6, 'good', 7), (current_date, 'long', 2), "
        "(current_date - 7, 'long', 50)",
    )
    said = client_at_head.get("/health").json()
    assert said["details"]["lines"] == {"good": 12, "long": 2}
