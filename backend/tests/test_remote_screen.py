"""The remote and the screen together: the application as it is served, a screen on its
stream, and the owner with the remote."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest

from app.access.sessions import open_session
from app.core.state import Core
from app.remote.rehearsal import WAITS_S, Rehearsals
from app.screens import passes
from app.screens.crowd import Crowd
from app.screens.stream import tell
from app.worker.__main__ import Own
from tests.conftest import BOT, FRONTEND
from tests.evening import evening, good, playing, see
from tests.served import Listening, Screen, pass_of, served
from tests.signin import SESSION
from tests.working import party

OWNER = UUID("11111111-1111-4111-8111-111111111111")
SOON_S = 3.0
"""What the owner presses is on the screen no later."""


@dataclass
class Owner:
    client: httpx.AsyncClient
    party: str
    session: str

    async def _ask(self, method: str, name: str, body: object) -> httpx.Response:
        return await self.client.request(
            method,
            f"/api/v1/parties/{self.party}/remote{name}",
            json=body,
            headers={"Origin": FRONTEND, "Cookie": f"{SESSION}={self.session}"},
        )

    async def sees(self) -> dict[str, object]:
        answer = await self._ask("GET", "", None)
        assert answer.status_code == 200, answer.text
        found = answer.json()
        assert isinstance(found, dict)
        return found

    async def gives(self, name: str, **said: object) -> str:
        method = "PUT" if name == "look" else "POST"
        answer = await self._ask(method, f"/{name}", said)
        assert answer.status_code == 200, answer.text
        return str(answer.json()["word"])

    async def until(self, screen: str) -> dict[str, object]:
        """A stream that ends is known of a moment later."""
        async with asyncio.timeout(SOON_S):
            while True:
                now = await self.sees()
                if now["screen"] == screen:
                    return now
                await asyncio.sleep(0.05)


type Act = Callable[[Own, httpx.AsyncClient, Owner], Awaitable[None]]


def on(database: str, tmp_path: Path, mine: str, act: Act) -> None:
    with served(database, tmp_path) as app:

        async def run(own: Own) -> None:
            async with own.sessions.begin() as session:
                token = await open_session(session, OWNER)
            async with httpx.AsyncClient(base_url=app.url) as http:
                await act(own, http, Owner(http, mine, token))

        evening(database, run)


async def begun(own: Own, http: httpx.AsyncClient, mine: str) -> Screen:
    """A screen that has the stage and plays."""
    screen = Screen(http, mine, await pass_of(own, mine))
    assert await screen.take(0) == 200
    first = (await see(own, mine)).next[0].play
    assert await screen.say("started", first) == 204
    return screen


async def hears(heard: Listening, name: str) -> dict[str, object]:
    async with asyncio.timeout(SOON_S):
        return (await heard.event(name)).data


async def silent(heard: Listening, name: str, seconds: float) -> None:
    """The last to be asked of a stream: it is broken after it."""
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(seconds):
            await heard.event(name)


def test_probe_MX_12_every_command_is_seen_on_the_screen(
    migrated_db: str, tmp_path: Path
) -> None:
    """In three seconds, and each once though it is said twice."""
    mine = party(migrated_db)
    good(migrated_db, mine, 8)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        sounds = str(playing(await see(own, mine)).play)
        async with screen.listen(screen.stage) as heard:
            shown = await hears(heard, "snapshot")
            assert shown["look"] == {
                "flies": "new-year",
                "scene": "winter",
                "light": "show",
            }
            for said, seen in (
                ({"look": "golden"}, ("golden", "golden-hall", "show")),
                ({"light": "off"}, ("golden", "golden-hall", "off")),
            ):
                assert await owner.gives("look", **said) == "done"
                assert await owner.gives("look", **said) == "passed"
                shown = await hears(heard, "snapshot")
                names = ("flies", "scene", "light")
                assert shown["look"] == dict(zip(names, seen, strict=True))
            # The three that are shown may come out the same, and then there is nothing
            # to tell the screen: so until they do not.
            before = [each["play"] for each in shown["next"]]  # type: ignore[attr-defined]
            for mix in range(12):
                assert await owner.gives("shuffle", mix=mix) == "done"
                assert await owner.gives("shuffle", mix=mix) == "passed"
                now = (await see(own, mine)).next
                order = [str(each.play) for each in now[: len(before)]]
                if order != before:
                    break
            assert order != before
            shown = await hears(heard, "snapshot")
            assert [each["play"] for each in shown["next"]] == order  # type: ignore[attr-defined]
            assert await owner.gives("skip", play=sounds) == "done"
            assert await owner.gives("skip", play=sounds) == "passed"
            assert await hears(heard, "skip") == {"play": sounds}
            press = str(uuid4())
            assert await owner.gives("rehearse", id=press) == "done"
            assert await owner.gives("rehearse", id=press) == "passed"
            told = await hears(heard, "rehearse")
            assert told["id"] == press
            assert isinstance(told["at"], int)
            assert await owner.gives("rehearse", id=press) == "passed"
            await silent(heard, "rehearse", 2.5)

    on(migrated_db, tmp_path, mine, act)


def test_probe_MX_12_what_the_remote_says_of_the_screen(
    migrated_db: str, tmp_path: Path
) -> None:
    """There is none; one is open and not begun; it plays; and it plays in the middle of
    a rehearsal, when it says nothing at all; another took the stage from it."""
    mine = party(migrated_db)
    good(migrated_db, mine, 4)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        assert (await owner.sees())["screen"] == "none"
        screen = Screen(http, mine, await pass_of(own, mine))
        async with screen.listen() as heard:
            await hears(heard, "snapshot")
            assert (await owner.sees())["screen"] == "open"
            assert await owner.gives("rehearse", id=str(uuid4())) == "no_screen"
            await silent(heard, "rehearse", 2.5)
        await owner.until("none")
        assert await screen.take(0) == 200
        # the press was of nobody, and does not wait for whoever begins later
        async with screen.listen(screen.stage) as heard:
            await hears(heard, "snapshot")
            assert (await owner.sees())["screen"] == "on"
            assert (
                await screen.say("started", (await see(own, mine)).next[0].play) == 204
            )
            assert await owner.gives("rehearse", id=str(uuid4())) == "done"
            await hears(heard, "rehearse")
            for _ in range(8):
                now = await owner.sees()
                assert (now["screen"], now["rehearsal"]) == ("on", "on")
                await asyncio.sleep(0.25)
            # a second laptop is begun
            other = Screen(http, mine, screen.token)
            assert await other.take(screen.stage) == 200
            assert await hears(heard, "end") == {"why": "elsewhere"}
            async with other.listen() as looks:
                await hears(looks, "snapshot")
                await owner.until("open")
            async with other.listen(other.stage) as plays:
                await hears(plays, "snapshot")
                await owner.until("on")
        await owner.until("none")

    on(migrated_db, tmp_path, mine, act)


def test_a_rehearsal_is_for_the_screen_that_plays(
    migrated_db: str, tmp_path: Path
) -> None:
    """Another that is open beside it is told nothing."""
    mine = party(migrated_db)
    good(migrated_db, mine, 3)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        beside = [Screen(http, mine, screen.token) for _ in range(3)]
        async with (
            beside[0].listen() as one,
            beside[1].listen() as two,
            beside[2].listen() as three,
            screen.listen(screen.stage) as plays,
        ):
            for heard in (one, two, three, plays):
                await hears(heard, "snapshot")
            press = str(uuid4())
            assert await owner.gives("rehearse", id=press) == "done"
            assert (await hears(plays, "rehearse"))["id"] == press
            await asyncio.gather(
                *(silent(heard, "rehearse", 2.5) for heard in (one, two, three))
            )

    on(migrated_db, tmp_path, mine, act)


def test_probe_MX_12_commands_with_no_line_to_the_screen(
    migrated_db: str, tmp_path: Path
) -> None:
    """The screen comes back and does all of it once; a rehearsal pressed long ago is
    not played, and the remote says that it was not."""
    mine = party(migrated_db)
    good(migrated_db, mine, 6)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        sounds = playing(await see(own, mine)).play
        async with screen.listen(screen.stage) as heard:
            await hears(heard, "snapshot")
            pressed = owner.gives("rehearse", id=str(uuid4()))
        assert await pressed in ("done", "no_screen")  # the line is just cut
        await owner.until("none")
        assert await owner.gives("skip", play=str(sounds)) == "done"
        assert await owner.gives("shuffle", mix=0) == "done"
        assert await owner.gives("look", look="neon") == "done"
        assert await owner.gives("rehearse", id=str(uuid4())) == "no_screen"
        await asyncio.sleep(WAITS_S + 0.5)
        assert (await owner.sees())["rehearsal"] in (None, "lost")
        async with screen.listen(screen.stage) as heard:
            shown = await hears(heard, "snapshot")
            assert shown["look"]["flies"] == "neon"  # type: ignore[index]
            assert await hears(heard, "skip") == {"play": str(sounds)}
            next_play = (await see(own, mine)).next[0].play
            assert await screen.say("started", next_play) == 204
            # said once more by an old tab: what sounds now goes on
            assert await owner.gives("skip", play=str(sounds)) == "passed"
            assert playing(await see(own, mine)).play == next_play
            async with asyncio.timeout(SOON_S):
                assert (await heard.event()).name == "snapshot"
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(2.5):
                    await heard.event()

    on(migrated_db, tmp_path, mine, act)


def test_a_press_is_taken_by_one_stream_alone(migrated_db: str) -> None:
    """Not by a page that only looks, though it asks first; nor by the old stream of the
    page, which came again while that was at work."""
    mine = party(migrated_db)
    good(migrated_db, mine, 2)

    async def run(own: Own) -> None:
        token = await pass_of(own, mine)
        crowd, rehearsals = Crowd(), Rehearsals()
        core = cast(
            Core,
            SimpleNamespace(
                sessions=own.sessions,
                storage=own.storage,
                crowd=crowd,
                rehearsals=rehearsals,
                settings=SimpleNamespace(telegram_bot_url=BOT),
            ),
        )
        number, page = UUID(mine), uuid4()

        def comes(page: UUID = page, stage: int | None = 0) -> AsyncIterator[str]:
            listener = crowd.come(number, page, stage)
            assert listener is not None
            told = tell(core, listener, passes.hash_of(token), stage)
            # Changed by MX-17: how the fly speaks is told beside, no matter of this.
            return (each async for each in told if not each.startswith("event: lines"))

        looks = comes(uuid4(), None)
        assert (await anext(looks)).startswith("event: snapshot")
        old = comes()
        assert (await anext(old)).startswith("event: snapshot")
        new = comes()
        assert rehearsals.press(number, press := uuid4())
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(2.5):
                await anext(looks)
        assert [each async for each in old] == []
        assert (await anext(new)).startswith("event: snapshot")
        told = await anext(new)
        assert told.startswith("event: rehearse")
        assert str(press) in told

    evening(migrated_db, run)


def test_the_time_of_the_track(migrated_db: str, tmp_path: Path) -> None:
    """By the last word of the screen, counted from the beginning of the sound."""
    mine = party(migrated_db)
    good(migrated_db, mine, 3)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        play = playing(await see(own, mine)).play
        assert await screen.say("position", play, second=61.5) == 204
        await asyncio.sleep(1)
        now = (await owner.sees())["playing"]
        assert isinstance(now, dict)
        assert (now["play"], now["second"]) == (str(play), 60)
        assert 1 <= now["ago"] < 2
        await screen.say("position", play, second=70)
        now = (await owner.sees())["playing"]
        assert isinstance(now, dict)
        assert (now["second"], now["ago"] < 1) == (68.5, True)

    on(migrated_db, tmp_path, mine, act)


def test_skip_and_the_next_track_at_once(migrated_db: str, tmp_path: Path) -> None:
    """The track ends as the owner presses: the next one is never left with it."""
    mine = party(migrated_db)
    good(migrated_db, mine, 5)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        for _ in range(20):
            view = await see(own, mine)
            sounds, coming = playing(view).play, view.next[0].play
            word, code = await asyncio.gather(
                owner.gives("skip", play=str(sounds)), screen.say("started", coming)
            )
            assert (word in ("done", "passed"), code) == (True, 204)
            now = await see(own, mine)
            assert (playing(now).play, now.skip) == (coming, False)

    on(migrated_db, tmp_path, mine, act)


def test_the_pass_of_a_screen_is_no_remote(migrated_db: str, tmp_path: Path) -> None:
    mine = party(migrated_db)
    good(migrated_db, mine, 2)

    async def act(own: Own, http: httpx.AsyncClient, owner: Owner) -> None:
        screen = await begun(own, http, mine)
        for name in (SESSION, "__Secure-muxes_screen"):
            headers = {"Origin": FRONTEND, "Cookie": f"{name}={screen.token}"}
            for method, path in (
                ("GET", ""),
                ("POST", "/skip"),
                ("POST", "/shuffle"),
                ("PUT", "/look"),
                ("POST", "/rehearse"),
            ):
                answer = await http.request(
                    method,
                    f"/api/v1/parties/{mine}/remote{path}",
                    json={},
                    headers=headers,
                )
                assert answer.status_code == 401, (name, path)

    on(migrated_db, tmp_path, mine, act)
