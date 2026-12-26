"""The screen of a party on the live Postgres: its passes, its stage, its words."""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.music import places
from app.music.models import StarterFile, Track
from app.music.places import SET
from app.parties.models import Party
from app.queue import store
from app.queue.order import Skip
from app.screens import passes, stream
from app.screens.crowd import Crowd
from app.screens.models import PassRow
from app.worker.__main__ import Own
from tests.conftest import execute, query_scalar, settings_for
from tests.evening import evening, good, held_do, kept, playing, see, tell
from tests.parties import make
from tests.relay import relay_to
from tests.served import Refused, Screen, Served, pass_of, served
from tests.signin import SESSION, Browser, browser, client, comms, other, owner
from tests.starters import by_hand
from tests.working import party

__all__ = ["browser", "client", "comms", "other", "owner"]

SCREENS = "/api/v1/screens"
ENTER = f"{SCREENS}/enter"
SECOND = "SELECT second FROM playing"
CLOSED = (
    "UPDATE parties SET starts_at = now() - interval '30 days 3 hours', "
    "ends_at = now() - interval '30 days' WHERE id = '{}'"
)
# A track of the starter set, taken by a party.
TAKEN = (
    "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed, "
    "verdict, seconds, loudness, sound_from, sound_to, starter_id) "
    "SELECT '{}', '{}', sha256, size, title, artist, true, 'ok', "
    "seconds, loudness, sound_from, sound_to, id FROM starter_files"
)
NOT_FOUND = {"error": {"class": "not_found", "message": "Not found"}}


def on(
    database: str, app: Served, act: Callable[[Own, httpx.AsyncClient], Awaitable[None]]
) -> None:
    async def run(own: Own) -> None:
        limits = httpx.Limits(max_connections=None)
        async with httpx.AsyncClient(base_url=app.url, limits=limits) as http:
            await act(own, http)

    evening(database, run)


async def sql(database: str, *statements: str) -> None:
    await asyncio.to_thread(execute, database, *statements)


async def value(database: str, statement: str) -> object:
    return await asyncio.to_thread(query_scalar, database, statement)


# -- the pass --------------------------------------------------------------------------


def given(owner: Browser, path: str) -> str:
    answer = owner.ask("POST", f"{path}/screens")
    assert (answer.status_code, answer.headers["cache-control"]) == (201, "no-store")
    return str(answer.json()["token"])


def opened(browser: Browser, token: str) -> str:
    """The party the pass opens; its cookie is the browser's now."""
    answer = browser.ask("POST", ENTER, json={"token": token})
    assert answer.status_code == 200, answer.text
    return str(answer.json()["party"])


def test_probe_MX_10_the_pass(owner: Browser, other: Browser, migrated_db: str) -> None:
    """It opens one party's screen and nothing else; what is no pass opens nothing, and
    all are told the same."""
    path, second = make(owner), make(owner)
    mine, others = (each.rpartition("/")[2] for each in (path, second))
    token = given(owner, path)
    laptop = Browser(owner.client)
    answer = laptop.ask("POST", ENTER, json={"token": token})
    cookie = answer.headers["set-cookie"]
    name, _, attributes = cookie.partition("; ")
    assert name == f"__Secure-muxes_screen={token}"
    assert set(attributes.lower().split("; ")) == {
        "httponly",
        "max-age=34560000",
        f"path=/api/v1/screens/{mine}",
        "samesite=strict",
        "secure",
    }
    assert opened(laptop, given(owner, second)) == others  # beside the first
    take = {"seen": 0, "attempt": str(uuid4())}

    def tried(who: Browser, number: str, **headers: str) -> set[int]:
        word = {"stage": 0, "type": "finished", "play": str(uuid4())}
        where = f"{SCREENS}/{number}"
        return {
            who.ask("POST", f"{where}/stage", headers, json=take).status_code,
            who.ask("POST", f"{where}/events", headers, json=word).status_code,
        }

    def by(value: str) -> dict[str, str]:
        return {"Cookie": f"{passes.COOKIE}={value}"}

    assert tried(laptop, mine) == {200, 409}
    stranger = Browser(owner.client)
    # nothing, spoilt, empty; the cabinet's cookie, by its own name and by ours
    session = owner.cookies[SESSION]
    for headers in (
        {},
        by(token[:-1] + "!"),
        by(""),
        {"Cookie": f"{SESSION}={session}"},
    ):
        assert tried(stranger, mine, **headers) == {404}
    assert tried(stranger, mine, **by(session)) == {404}
    assert tried(stranger, others, **by(token)) == {404}
    assert tried(owner, mine) == {404}
    # and the pass in the place of the cabinet's cookie
    for name in (SESSION, passes.COOKIE):
        as_session = {"Cookie": f"{name}={token}"}
        for method, where in (
            ("GET", "/api/v1/me"),
            ("GET", path),
            ("DELETE", path),
            ("GET", f"{path}/tracks"),
            ("POST", f"{path}/screens"),
            ("PUT", f"/api/v1/uploads/{mine}/{uuid4()}"),
        ):
            assert stranger.ask(method, where, as_session).status_code == 401
    # the buttons are the owner's
    assert other.ask("POST", f"{path}/screens").status_code == 404
    assert other.ask("DELETE", f"{path}/screens").status_code == 404
    assert tried(laptop, mine) == {200, 409}

    for bad in ("", "x", token + "x", "x" * 101):
        answer = stranger.ask("POST", ENTER, json={"token": bad})
        assert answer.status_code == (422 if len(bad) > 100 else 404)
        assert "set-cookie" not in answer.headers

    # taken back: the one, and not the other's
    assert owner.ask("DELETE", f"{path}/screens").status_code == 204
    assert tried(laptop, mine) == {404}
    refused = stranger.ask("POST", ENTER, json={"token": token})
    assert (refused.status_code, refused.json()) == (404, NOT_FOUND)
    assert tried(laptop, others) == {200, 409}
    assert opened(laptop, given(owner, path)) == mine
    assert tried(laptop, mine) == {409}  # `take` was of a stage long gone
    # the stage it had before went with the passes, whatever pass it comes by now
    word = {"stage": 1, "type": "finished", "play": str(uuid4())}
    where = f"{SCREENS}/{mine}/events"
    assert laptop.ask("POST", where, json=word).status_code == 409
    # of a party that is closed, and of one that is deleted
    token = given(owner, path)
    execute(migrated_db, CLOSED.format(mine))
    assert tried(laptop, mine) == {404}
    assert stranger.ask("POST", ENTER, json={"token": token}).status_code == 404
    assert owner.ask("POST", f"{path}/screens").status_code == 409
    assert owner.ask("DELETE", second).status_code == 204
    assert tried(laptop, others) == {404}
    assert query_scalar(migrated_db, "SELECT count(*) FROM passes") == 2


def test_the_database_has_no_pass(owner: Browser, migrated_db: str) -> None:
    token = given(owner, make(owner))
    rows = str(
        query_scalar(migrated_db, "SELECT string_agg(p::text, '') FROM passes p")
    )
    assert rows
    assert token not in rows
    assert token.encode().hex() not in rows


def test_the_pass_of_the_show_is_never_put_out(migrated_db: str) -> None:
    """The oldest goes when there are too many; that by which the show goes on, and one
    the same browser was given since, stay for as long as it goes on."""
    mine = party(migrated_db)

    async def run(own: Own) -> None:
        async def there(tokens: list[str]) -> list[bool]:
            async with own.sessions() as session:
                found = set(await session.scalars(select(PassRow.token_hash)))
            return [passes.hash_of(each) in found for each in tokens]

        made = [await pass_of(own, mine) for _ in range(3)]

        async def stage(held: object, token: str) -> None:
            await passes.on_stage(held, passes.hash_of(token))  # type: ignore[arg-type]

        async def begun(held: object) -> None:
            held.party.stage += 1  # type: ignore[attr-defined]
            await stage(held, made[0])

        await held_do(own, mine, begun)
        await held_do(own, mine, lambda held: stage(held, made[1]))
        for _ in range(passes.MOST):
            await pass_of(own, mine)
        assert await there(made) == [True, True, False]
        for _ in range(5):
            await pass_of(own, mine)
        assert await there(made) == [True, True, False]
        assert await value(migrated_db, "SELECT count(*) FROM passes") == 52
        # another took the stage: they are as any other
        newest = await pass_of(own, mine)
        made[0], first = newest, made[0]
        await held_do(own, mine, begun)
        await pass_of(own, mine)
        assert await there([first, made[1], newest]) == [False, False, True]

    evening(migrated_db, run)


# -- the stage and the words -----------------------------------------------------------


def test_probe_MX_10_two_screens(migrated_db: str, tmp_path: Path) -> None:
    """The second begins, and the first is told why within two seconds; ten minutes of
    what it played without a network change nothing. Its request that was long on its
    way takes the stage from nobody."""
    mine = party(migrated_db)
    good(migrated_db, mine, 8)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            token = await pass_of(own, mine)
            first, second = Screen(http, mine, token), Screen(http, mine, token)
            attempt = uuid4()
            assert await first.take(0, attempt) == 200
            assert await first.take(0, attempt) == 200  # its answer was lost
            assert first.stage == 1
            nearest = (await see(own, mine)).next
            async with first.listen(first.stage) as heard:
                await heard.event("snapshot")
                assert await first.say("started", nearest[0].play) == 204
                assert (await heard.event()).data["playing"] is not None
                async with second.listen() as looks:
                    shown = (await looks.event("snapshot")).data
                    assert shown["stage"] == 1
                    begun = time.monotonic()
                    assert await second.take(1) == 200
                    # whoever only looks knows by which number to take it
                    assert (await looks.event("snapshot")).data["stage"] == 2
                    (last,) = await heard.ends()
                assert (last.name, last.data) == ("end", {"why": "elsewhere"})
                assert last.at - begun < 2
            assert await second.say("started", nearest[1].play) == 204
            before = await asyncio.to_thread(kept, migrated_db)
            late = [
                await first.say("started", nearest[2].play),
                await first.say("position", nearest[1].play, second=99),
                await first.say("failed", nearest[2].play, why="file"),
                await first.say("finished", nearest[1].play),
                await first.take(0, attempt),
                await first.take(1),
                await first.take(3),
            ]
            assert late == [409] * 7
            assert await asyncio.to_thread(kept, migrated_db) == before
            with pytest.raises(EOFError):
                async with first.listen(1) as heard:
                    assert (await heard.event()).data == {"why": "elsewhere"}
                    await heard.event()
            # pressed again, by who sees it all: the stage is theirs
            assert await first.take(2) == 200
            assert await second.say("finished", nearest[1].play) == 409
            assert await first.say("finished", nearest[1].play) == 204
            assert (await see(own, mine)).playing is None

        on(migrated_db, app, run)


def test_the_pass_of_the_show_is_known(migrated_db: str, tmp_path: Path) -> None:
    """That by which the stage was taken, and that by which its screen speaks since."""
    mine = party(migrated_db)
    marked = "SELECT string_agg(stage::text, ' ' ORDER BY made_at) FROM passes"
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            tokens = [await pass_of(own, mine) for _ in range(3)]
            screen = Screen(http, mine, tokens[1])
            assert await screen.take(0) == 200
            assert await value(migrated_db, marked) == "1"
            screen.token = tokens[2]  # a new link in the same browser
            assert await screen.say("finished", uuid4()) == 204
            assert await value(migrated_db, marked) == "1 1"
            screen.token = tokens[0]
            assert await screen.take(0) == 409
            assert await value(migrated_db, marked) == "1 1"

        on(migrated_db, app, run)


def test_a_word_said_again_is_one(migrated_db: str, tmp_path: Path) -> None:
    """The answer to each is lost and the word is said twice: the queue is that of an
    evening with no loss."""
    mine = party(migrated_db)
    good(migrated_db, mine, 6)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)

            async def twice(type: str, play: object, **more: object) -> None:
                assert await screen.say(type, play, **more) == 204
                once = await asyncio.to_thread(kept, migrated_db)
                assert await screen.say(type, play, **more) == 204
                assert await asyncio.to_thread(kept, migrated_db) == once

            view = await see(own, mine)
            a, b, c = view.next
            await twice("started", a.play)
            await twice("position", a.play, second=15.5)
            await twice("failed", b.play, why="file")
            await twice("failed", c.play, why="link")
            await twice("started", c.play)
            await twice("finished", c.play)
            tracks = [each.track for each in (await see(own, mine)).next]
            assert not {a.track, b.track, c.track} & set(tracks)

        on(migrated_db, app, run)


def test_how_far_the_screen_is(migrated_db: str, tmp_path: Path) -> None:
    """Forward alone, not past the end, of what sounds alone; the next track begins
    from its beginning, and the version of the queue does not move."""
    mine, others = party(migrated_db), party(migrated_db)
    for each in (mine, others):
        good(migrated_db, each, 3)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screens = [
                Screen(http, each, await pass_of(own, each)) for each in (mine, others)
            ]
            plays = []
            for screen in screens:
                await screen.take(0)
                plays.append((await see(own, screen.party)).next[0].play)
                await screen.say("started", plays[-1])
            screen, play = screens[0], plays[0]
            version = (await see(own, mine)).version

            async def at(second: object, of: object = play) -> tuple[int, object]:
                code = await screen.say("position", of, second=second)
                return code, (await see(own, mine)).second

            assert await at(0) == (204, 0)
            assert await at(30.25) == (204, 30.25)
            assert await at(12) == (204, 30.25)
            assert await at(60, plays[1]) == (204, 30.25)
            assert await at(60, uuid4()) == (204, 30.25)
            for bad in (-1, "x", None, True, [1]):
                assert (await at(bad))[0] == 422 or bad is True
            for raw in ("NaN", "Infinity", "-Infinity", "1e999"):
                body = (
                    f'{{"stage": 1, "type": "position", "play": "{play}", '
                    f'"second": {raw}}}'
                )
                answer = await http.post(
                    f"{SCREENS}/{mine}/events",
                    content=body,
                    headers={**screen._headers, "Content-Type": "application/json"},
                )
                assert answer.status_code == 422
            assert await at(1e9) == (204, 190)  # the end of its sound
            assert (await see(own, others)).second == 0
            assert (await see(own, mine)).version == version
            await screen.say("started", (await see(own, mine)).next[0].play)
            assert (await see(own, mine)).second == 0

        on(migrated_db, app, run)


def test_words_off_the_form(migrated_db: str, tmp_path: Path) -> None:
    """Each is refused whole, and nothing is written."""
    mine = party(migrated_db)
    good(migrated_db, mine, 2)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)
            play = str((await see(own, mine)).next[0].play)
            fine = {"stage": 1, "type": "started", "play": play}
            before = await asyncio.to_thread(kept, migrated_db)
            words: tuple[object, ...] = (
                {},
                [],
                {**fine, "type": "exploded"},
                {**fine, "play": "x"},
                {**fine, "stage": None},
                {**fine, "why": "file"},
                {**fine, "type": "failed"},
                {**fine, "type": "failed", "why": "mood"},
                {**fine, "type": "position"},
                {"type": "started", "play": play},
                {**fine, "x": "x" * 4096},
                {**fine, "x": "x" * 2**20},
            )
            for word in words:
                answer = await http.post(
                    f"{SCREENS}/{mine}/events", json=word, headers=screen._headers
                )
                assert answer.status_code == 422, word

            async def pieces() -> object:  # no length said
                yield b'{"stage": 1}'

            answer = await http.post(
                f"{SCREENS}/{mine}/events",
                content=pieces(),  # type: ignore[arg-type]
                headers=screen._headers,
            )
            assert answer.status_code == 422
            assert await asyncio.to_thread(kept, migrated_db) == before

        on(migrated_db, app, run)


def test_what_sounds_and_is_no_more(migrated_db: str, tmp_path: Path) -> None:
    """Its track is removed: the snapshot has no link to it. A page loaded again cannot
    take it up, says so, and the queue goes on."""
    mine = party(migrated_db)
    good(migrated_db, mine, 3)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)
            await screen.say("started", (await see(own, mine)).next[0].play)
            view = await see(own, mine)
            sounds = playing(view)
            await held_do(
                own, mine, lambda held: places.forget(held, Track.id == sounds.track)
            )
            async with screen.listen(1) as heard:
                shown = (await heard.event("snapshot")).data["playing"]
                assert isinstance(shown, dict)
                assert (shown["play"], shown["link"]) == (str(sounds.play), None)
            assert await screen.say("failed", sounds.play, why="file") == 204
            view = await see(own, mine)
            assert (view.playing, len(view.next)) == (None, 2)
            assert await screen.say("started", view.next[0].play) == 204

        on(migrated_db, app, run)


# -- the stream ------------------------------------------------------------------------


def test_a_snapshot_is_whole(migrated_db: str, tmp_path: Path) -> None:
    """The form of ``frontend/src/screen/form.ts`` and what this card adds to it. A
    track of the starter set has a link as any other, to the file of the set.

    Changed by MX-12: the look has its names."""
    mine = party(migrated_db, "-1 hour", "2 hours")
    good(migrated_db, mine, 2)
    execute(migrated_db, *by_hand(["of the set"]))
    file = str(query_scalar(migrated_db, "SELECT id FROM starter_files"))
    number = str(uuid4())
    execute(migrated_db, TAKEN.format(number, mine))
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            await held_do(own, mine, lambda held: store.enter(held, [UUID(number)]))
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)
            links: dict[str, str] = {}
            async with screen.listen() as heard:
                for _ in range(3):
                    shown = (await heard.event("snapshot")).data
                    entries = shown["next"]
                    assert isinstance(entries, list)
                    links |= {each["track"]: each["link"] for each in entries}
                    await screen.say("started", entries[0]["play"])
                shown = (await heard.event("snapshot")).data
            assert set(shown) == {
                *("state", "look", "playing", "next"),
                *("now", "midnight", "winter", "stage", "invite"),
            }
            assert shown["state"] == "live"
            assert shown["look"] == {
                "flies": "new-year",
                "scene": "winter",
                "light": "show",
            }
            assert abs(int(str(shown["now"])) / 1000 - time.time()) < 5
            assert isinstance(shown["next"], list)
            for each, more in (
                (shown["playing"], {"second"}),
                (shown["next"][0], set()),
            ):
                assert isinstance(each, dict)
                assert set(each) == more | {
                    *("play", "track", "title", "artist", "said", "guest"),
                    *("from", "to", "loudness", "link", "file", "grid"),
                }
            assert len(links) == 3
            for track, link in links.items():
                where = f"{SET}/{file}" if track == number else f"{mine}/{track}"
                url = httpx.URL(link)
                assert url.path == f"/music/{where}"
                assert url.params["X-Amz-Expires"] == "3600"

        on(migrated_db, app, run)


PIECE = {
    **{"firstBeat": 0.5, "beatInterval": 0.5, "downbeat": 0.5, "barInterval": 2.0},
    **{"phraseAnchor": 0.5, "phraseInterval": 16.0},
    **{"inBorders": [0.5, 16.5], "outBorders": [80.5]},
}
MORE = {"bpm": 120.0, "confidence": 0.9, "reasons": [], "measures": {"beats": 300}}
ENDS = {"entry": {**PIECE, "from": 1}, "exit": PIECE}


@pytest.mark.parametrize(
    ("grid", "exact", "shown"),
    [
        ({**PIECE, **MORE}, True, PIECE),
        ({**ENDS, **MORE}, True, {"entry": PIECE, "exit": PIECE}),
        ({**PIECE, **MORE}, False, None),
        ({**PIECE, **MORE}, None, None),
        ({"confidence": 0.0, "reasons": ["only 3 beats found"]}, True, None),
        (None, None, None),
        (None, True, None),
    ],
)
def test_the_grid_a_screen_is_told(
    grid: dict[str, object] | None, exact: bool | None, shown: dict[str, object] | None
) -> None:
    assert stream.grid_of(Track(grid=grid, exact=exact)) == shown


def test_the_file_and_its_grid_are_of_one_another(migrated_db: str) -> None:
    """First the file as it was uploaded, then the one put in its place: its name, its
    link and its beat come in one snapshot. The beat of another party's track is
    nowhere."""
    mine, other = party(migrated_db), party(migrated_db)
    (number,) = good(migrated_db, mine, 1)
    (alien,) = good(migrated_db, other, 1)
    better = uuid4()
    execute(
        migrated_db,
        f"UPDATE tracks SET grid = '{json.dumps(MORE | PIECE | {'firstBeat': 7})}', "  # noqa: S608
        f"grid_version = 1, exact = true WHERE id = '{alien}'",
    )

    async def run(own: Own) -> None:
        crowd = Crowd()
        listener = crowd.come(UUID(mine), uuid4())
        assert listener is not None
        token = passes.hash_of(await pass_of(own, mine))
        told = stream.tell(_Core(own, crowd), listener, token, None)  # type: ignore[arg-type]

        async def entry() -> dict[str, object]:
            async with asyncio.timeout(3):
                event = await anext(told)
            (found,) = json.loads(event.partition("data: ")[2])["next"]
            assert isinstance(found, dict)
            return found

        first = await entry()
        assert (first["file"], first["grid"]) == (str(number), None)
        assert f"/{number}?" in str(first["link"])
        change = (
            f"UPDATE tracks SET grid = '{json.dumps(MORE | PIECE)}', grid_version = 1, "  # noqa: S608
            f"exact = true, file_id = '{better}' WHERE id = '{number}'"
        )
        await sql(
            migrated_db,
            change,
            f"UPDATE parties SET version = version + 1 WHERE id = '{mine}'",  # noqa: S608
        )
        second = await entry()
        assert (second["file"], second["grid"]) == (str(better), PIECE)
        assert f"/{better}?" in str(second["link"])
        assert (second["play"], second["track"]) == (first["play"], str(number))
        await told.aclose()  # type: ignore[attr-defined]

    evening(migrated_db, run)


def test_a_track_of_the_set_has_the_file_and_the_beat_of_the_set() -> None:
    row, better = StarterFile(id=uuid4()), uuid4()
    row.file_id, row.grid, row.exact = better, MORE | PIECE, True
    taken = Track(id=uuid4(), starter_id=row.id)
    assert places.file_of(taken, row.file_id) == (SET, better)
    assert stream.sounding(taken, row) == stream.Sounding((SET, better), PIECE)
    assert stream.sounding(Track(id=better, party_id=row.id), None).grid is None


def test_probe_MX_10_the_hours_alone(migrated_db: str, tmp_path: Path) -> None:
    """The party begins, and ends, and nobody writes anything: the screen is told, each
    time within two seconds. Then its owner changes its hours, and it is told again."""
    mine = party(migrated_db)
    good(migrated_db, mine, 1)
    soon = (
        "UPDATE parties SET starts_at = now() + interval '{0}', "
        "ends_at = now() + interval '{1}', zone = '{2}'"
    )
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            for starts, ends, states in (
                ("2 seconds", "2 hours", ["upcoming", "live"]),
                ("-2 hours", "2 seconds", ["live", "ended"]),
            ):
                await sql(migrated_db, soon.format(starts, ends, "UTC"))
                before = await asyncio.to_thread(kept, migrated_db)
                begun = time.monotonic()
                async with screen.listen() as heard:
                    first, then = await heard.event(), await heard.event()
                assert [first.data["state"], then.data["state"]] == states
                assert 1.5 < then.at - begun < 4
                assert await asyncio.to_thread(kept, migrated_db) == before
            async with screen.listen() as heard:
                await heard.event()
                for starts, ends, zone, state in (
                    ("-2 hours", "1 hour", "UTC", "live"),
                    ("3 hours", "5 hours", "UTC", "upcoming"),
                ):
                    begun = time.monotonic()
                    await sql(migrated_db, soon.format(starts, ends, zone))
                    told = await heard.event()
                    assert (told.name, told.data["state"]) == ("snapshot", state)
                    assert told.at - begun < 2

        on(migrated_db, app, run)


def test_the_midnight_is_told_anew(migrated_db: str, tmp_path: Path) -> None:
    """The owner mends the zone, and another midnight is within the hours, or none."""
    mine = party(migrated_db)
    moved = (
        "UPDATE parties SET zone = '{}', starts_at = y + interval '-4 hours', "
        "ends_at = y + interval '-1 hour' FROM (SELECT date_trunc('year', now() "
        "AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' + interval '1 year' AS y) AS of"
    )
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await sql(migrated_db, moved.format("UTC"))
            year = datetime.now(UTC).year + 1
            at = int(datetime(year, 1, 1, tzinfo=UTC).timestamp() * 1000)
            async with screen.listen() as heard:
                assert (await heard.event()).data["midnight"] is None
                await sql(migrated_db, moved.format("Europe/Moscow"))
                assert (await heard.event()).data["midnight"] == {
                    "at": at - 3 * 3600 * 1000,
                    "year": year,
                }

        on(migrated_db, app, run)


def test_what_ends_a_stream(migrated_db: str, tmp_path: Path) -> None:
    """Its last word says why, and the page that comes again finds nothing."""
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            for statement, why in (
                ("DELETE FROM parties WHERE id = '{}'", "deleted"),
                ("DELETE FROM passes WHERE party_id = '{}'", "revoked"),
                (CLOSED, "closed"),
            ):
                mine = await asyncio.to_thread(party, migrated_db)
                screen = Screen(http, mine, await pass_of(own, mine))
                await screen.take(0)
                for stage in (None, 1):
                    async with screen.listen(stage) as heard:
                        await heard.event("snapshot")
                        if stage is not None:
                            await sql(migrated_db, statement.format(mine))
                            (last,) = await heard.ends()
                            assert (last.name, last.data) == ("end", {"why": why})
                with pytest.raises(Refused) as refused:
                    async with screen.listen():
                        pass
                assert refused.value.status == 404

        on(migrated_db, app, run)


def test_a_skip_is_told_until_the_screen_leaves(
    migrated_db: str, tmp_path: Path
) -> None:
    """At once to an open stream, and first thing to each that comes after a break."""
    mine = party(migrated_db)
    good(migrated_db, mine, 4)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)
            await screen.say("started", (await see(own, mine)).next[0].play)
            sounds = playing(await see(own, mine))
            async with screen.listen(1) as heard:
                await heard.event("snapshot")
                await tell(own, mine, Skip(sounds.play))
                assert (await heard.event()).name == "snapshot"
                told = await heard.event()
                assert (told.name, told.data) == ("skip", {"play": str(sounds.play)})
            for _ in range(2):
                async with screen.listen(1) as heard:
                    names = [(await heard.event()).name for _ in range(2)]
                    assert names == ["snapshot", "skip"]
            async with screen.listen(1) as heard:
                await heard.event("skip")
                await screen.say("started", (await see(own, mine)).next[0].play)
                assert (await heard.event()).name == "snapshot"
                await screen.say("started", (await see(own, mine)).next[0].play)
                assert (await heard.event()).name == "snapshot"

        on(migrated_db, app, run)


def test_a_screen_that_only_looks_knows_how_far_it_is(
    migrated_db: str, tmp_path: Path
) -> None:
    """It may begin at any moment, from there. The one that plays is told nothing."""
    mine = party(migrated_db)
    good(migrated_db, mine, 2)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            token = await pass_of(own, mine)
            plays, looks = Screen(http, mine, token), Screen(http, mine, token)
            await plays.take(0)
            await plays.say("started", (await see(own, mine)).next[0].play)
            sounds = playing(await see(own, mine))
            async with looks.listen() as seen, plays.listen(1) as heard:
                await seen.event()
                await heard.event()
                await plays.say("position", sounds.play, second=42)
                shown = (await seen.event()).data["playing"]
                assert isinstance(shown, dict)
                assert shown["second"] == 42
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(heard.event(), 2.5)

        on(migrated_db, app, run)


def test_the_bounds_of_one_party(migrated_db: str, tmp_path: Path) -> None:
    """Eight pages listen; a page that comes again is no ninth, and its old stream ends.
    Words beyond their number are to be said later, and another party has its own."""
    mine, others = party(migrated_db), party(migrated_db)
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            token = await pass_of(own, mine)
            pages = [Screen(http, mine, token) for _ in range(8)]
            open_ones = [page.listen() for page in pages]
            heard = [await each.__aenter__() for each in open_ones]
            for each in heard:
                await each.event("snapshot")
            ninth = Screen(http, mine, token)
            with pytest.raises(Refused) as refused:
                async with ninth.listen():
                    pass
            assert refused.value.status == 429
            foreign = Screen(http, others, await pass_of(own, others))
            async with foreign.listen() as free:
                await free.event("snapshot")
            async with pages[0].listen() as again:
                await again.event("snapshot")
                assert await heard[0].ends() == []
            for one in open_ones[:2]:  # they leave, and there is room
                await one.__aexit__(None, None, None)
            await asyncio.sleep(0.2)
            async with ninth.listen() as at_last:
                await at_last.event("snapshot")
            for one in open_ones[2:]:
                await one.__aexit__(None, None, None)

            codes = [await ninth.say("finished", uuid4()) for _ in range(60)]
            assert codes[:30] == [204] * 30
            assert 429 in codes
            assert await foreign.say("finished", uuid4()) == 204
            await asyncio.sleep(1.2)
            assert await ninth.say("finished", uuid4()) == 204

        on(migrated_db, app, run)


def test_words_are_counted_by_the_clock() -> None:
    now = [0.0]
    crowd = Crowd(clock=lambda: now[0])
    one, two = uuid4(), uuid4()
    assert [crowd.may_tell(one) for _ in range(31)] == [True] * 30 + [False]
    assert crowd.may_tell(two)
    now[0] = 1
    assert [crowd.may_tell(one) for _ in range(6)] == [True] * 5 + [False]
    now[0] = 100
    assert [crowd.may_tell(one) for _ in range(31)] == [True] * 30 + [False]
    assert len(crowd._words) == 1  # nobody is remembered for ever


def test_the_line_is_alive_and_the_links_are_fresh(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A comment in every silence; a snapshot with new links though nothing changed."""
    mine = party(migrated_db)
    good(migrated_db, mine, 1)
    monkeypatch.setattr(stream, "POLL_S", 0.01)
    now = [0.0]

    async def run(own: Own) -> None:
        token = await pass_of(own, mine)
        crowd = Crowd(clock=lambda: now[0])
        core = _Core(own, crowd)
        listener = crowd.come(UUID(mine), uuid4())
        assert listener is not None
        told = stream.tell(core, listener, passes.hash_of(token), None)  # type: ignore[arg-type]
        said = []
        for at in (0, 15, 30, 1800):
            now[0] = at
            said.append(await anext(told))
        assert [each.partition("\n")[0] for each in said] == [
            "event: snapshot",
            ": alive",
            ": alive",
            "event: snapshot",
        ]
        crowd.closing.set()
        assert [each async for each in told] == []

    evening(migrated_db, run)


class _Core:
    """What of a ``Core`` a stream asks."""

    def __init__(self, own: Own, crowd: Crowd) -> None:
        self.sessions, self.storage, self.crowd = own.sessions, own.storage, crowd
        self.settings = settings_for("postgresql+asyncpg://m@db/m", "redis://r/0")


def test_the_database_falls_and_comes_back(migrated_db: str, tmp_path: Path) -> None:
    """The stream ends with no word, so the page comes back, and finds all as it was."""
    mine = party(migrated_db)
    good(migrated_db, mine, 2)
    with relay_to(migrated_db) as relay:
        port = urlsplit(relay.url).port
        url = make_url(migrated_db).set(host="127.0.0.1", port=port)
        relay.up()

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            await screen.take(0)
            async with screen.listen(1) as heard:
                before = await heard.event("snapshot")
                relay.down()
                assert await heard.ends() == []
            relay.up()
            async with screen.listen(1) as heard:
                after = await heard.event("snapshot")
            assert after.data["stage"] == before.data["stage"] == 1
            assert "screen.unanswered" in app.log.read_text()

        shown = url.render_as_string(hide_password=False)
        with served(shown, tmp_path) as app:
            on(migrated_db, app, run)


@pytest.mark.parametrize(
    ("starts", "ends", "zone", "at"),
    [
        ("2026-12-31T21:00", "2027-01-01T03:00", "Europe/Moscow", "2026-12-31T21:00"),
        ("2026-12-31T20:59", "2027-01-01T03:00", "Europe/Moscow", "2026-12-31T21:00"),
        ("2026-12-31T21:01", "2027-01-01T03:00", "Europe/Moscow", None),
        ("2026-12-31T15:00", "2026-12-31T21:00", "Europe/Moscow", "2026-12-31T21:00"),
        ("2026-12-31T15:00", "2026-12-31T20:59", "Europe/Moscow", None),
        # by its own clock: that of UTC is within the hours, and is nobody's
        ("2026-12-31T22:00", "2027-01-01T03:00", "Europe/Moscow", None),
        (
            "2027-01-01T03:00",
            "2027-01-01T09:00",
            "America/New_York",
            "2027-01-01T05:00",
        ),
        # where the clocks are turned, a whole summer apart from it
        (
            "2026-12-31T08:00",
            "2026-12-31T18:00",
            "Pacific/Auckland",
            "2026-12-31T11:00",
        ),
        ("2026-06-30T20:00", "2026-07-01T04:00", "Europe/Moscow", None),
        ("2026-01-01T10:00", "2026-01-01T20:00", "UTC", None),
    ],
)
def test_the_midnight(starts: str, ends: str, zone: str, at: str | None) -> None:
    def when(clock: str) -> datetime:
        return datetime.fromisoformat(clock).replace(tzinfo=UTC)

    party = Party(zone=zone, starts_at=when(starts), ends_at=when(ends), midnight=True)
    there = None if at is None else stream.Midnight(when(at), 2027)
    assert stream.midnight_of(party) == there
    # switched off, there is none, though the moment is what it was
    party.midnight = False
    assert (stream.midnight_of(party), stream.moment_of(party)) == (None, there)


@pytest.mark.parametrize(
    ("now", "zone", "winter"),
    [
        ("2026-12-14T20:59", "Europe/Moscow", False),
        ("2026-12-14T21:00", "Europe/Moscow", True),
        ("2026-12-14T21:00", "UTC", False),
        ("2026-12-31T23:00", "UTC", True),
        ("2027-01-01T00:00", "UTC", True),
        ("2027-01-14T20:59", "Europe/Moscow", True),
        ("2027-01-14T21:00", "Europe/Moscow", False),
        ("2027-07-01T12:00", "Europe/Moscow", False),
    ],
)
def test_the_season(now: str, zone: str, winter: bool) -> None:
    at = datetime.fromisoformat(now).replace(tzinfo=UTC)
    assert stream.is_winter(at, zone) is winter


def test_the_season_and_the_names_are_told(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The season comes with the screen open, and the screen is told so at once."""
    mine = party(migrated_db)
    good(migrated_db, mine, 1)
    execute(migrated_db, "UPDATE tracks SET title = '01.Song www.example.com'")
    season = [False]
    monkeypatch.setattr(stream, "is_winter", lambda *_: season[0])

    async def run(own: Own) -> None:
        crowd = Crowd()
        listener = crowd.come(UUID(mine), uuid4())
        assert listener is not None
        core = _Core(own, crowd)
        token = passes.hash_of(await pass_of(own, mine))
        told = stream.tell(core, listener, token, None)  # type: ignore[arg-type]
        for winter in (False, True):
            season[0] = winter
            async with asyncio.timeout(3):
                event = await anext(told)
            shown = json.loads(event.partition("data: ")[2])
            assert shown["winter"] is winter
            assert shown["next"][0]["title"] == "01.Song www.example.com"
            assert shown["next"][0]["said"] == "a — Song"
        await told.aclose()  # type: ignore[attr-defined]

    evening(migrated_db, run)


def test_probe_MX_10_fifty_screens(
    migrated_db: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fifty parties at once: what they cost, how many connections they hold, and how
    long the process takes to stop under them. The bounds are of a slow machine."""
    parties = [party(migrated_db) for _ in range(50)]
    for each in parties[:3]:
        good(migrated_db, each, 40)
    held = "SELECT count(*) FROM pg_stat_activity WHERE usename = 'muxes'"
    with served(migrated_db, tmp_path) as app:

        def cpu() -> float:
            fields = Path(f"/proc/{app.process.pid}/stat").read_text().split()
            return (int(fields[13]) + int(fields[14])) / 100

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screens = [Screen(http, each, await pass_of(own, each)) for each in parties]
            open_ones = [screen.listen() for screen in screens]
            heard = await asyncio.gather(*(each.__aenter__() for each in open_ones))
            await asyncio.gather(*(each.event("snapshot") for each in heard))
            await own.sessions.kw["bind"].dispose()  # those of the test itself
            begun, spent = time.monotonic(), cpu()
            most = 0
            for _ in range(8):
                await asyncio.sleep(0.5)
                there = int(str(await value(migrated_db, held)))
                most = max(most, there - 1)  # but for the one that asks
            seconds = time.monotonic() - begun
            busy = (cpu() - spent) / seconds
            stopped = await asyncio.to_thread(app.stop)
            endings = await asyncio.gather(*(each.ends() for each in heard))
            assert endings == [[]] * 50
            for each in open_ones:
                await each.__aexit__(None, None, None)
            with capsys.disabled():
                print(
                    f"\n50 screens: {busy:.1%} of a core, {most} connections at most, "
                    f"stopped in {stopped:.2f} s"
                )
            assert most <= 15
            assert busy < 0.6
            assert stopped < 5
            assert "Traceback" not in app.log.read_text()

        on(migrated_db, app, run)
