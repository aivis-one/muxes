"""Sign-ins and sign-outs at the same time, on the live Postgres and Redis."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from redis import Redis

from app.main import create_app
from tests.comms_double import Double
from tests.conftest import API, FRONTEND, execute, query_scalar, settings_for
from tests.failing import inner_app
from tests.signin import ATTEMPT, LOGOUT, ME, RETURN, START, comms, end

__all__ = ["comms"]

Page = httpx.AsyncClient


@asynccontextmanager
async def pages(app: object, count: int) -> AsyncIterator[list[Page]]:
    """``count`` browsers of one running application."""
    inner = inner_app(app)  # type: ignore[arg-type]
    async with inner.router.lifespan_context(inner):
        made = [
            Page(
                transport=httpx.ASGITransport(app=inner),
                base_url=API,
                headers={"Origin": FRONTEND},
            )
            for _ in range(count)
        ]
        yield made
        for each in made:
            await each.aclose()


async def begin(page: Page) -> str:
    await page.get(START)
    return page.cookies[ATTEMPT]


async def back(page: Page, state: str, code: str) -> str:
    return end(await page.get(RETURN, params={"state": state, "code": code}))


def test_probe_MX_5_two_first_sign_ins_are_one_person(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double
) -> None:
    """Many rounds, each a person nobody knows yet."""

    async def run() -> None:
        app = create_app(settings_for(migrated_db, redis_url, comms=comms.url))
        async with pages(app, 4) as made:
            for number in range(1, 16):
                states = [await begin(page) for page in made]
                ends = await asyncio.gather(
                    *(
                        back(page, state, f"{number}.N{at}")
                        for at, (page, state) in enumerate(
                            zip(made, states, strict=True)
                        )
                    )
                )
                assert ends == ["in"] * 4
                names = {(await page.get(ME)).text for page in made}
                assert len(names) == 1

    asyncio.run(run())
    assert query_scalar(migrated_db, "SELECT count(*) FROM users") == 15
    assert query_scalar(migrated_db, "SELECT count(*) FROM sessions") == 60


def test_of_two_returns_at_once_one_signs_in(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double
) -> None:
    """The same address with the same cookie, sent twice: comms is asked once."""

    async def run() -> None:
        app = create_app(settings_for(migrated_db, redis_url, comms=comms.url))
        async with pages(app, 1) as (page,):
            for _ in range(10):
                state = await begin(page)
                header = {"Cookie": f"{ATTEMPT}={state}"}
                asked = f"{RETURN}?state={state}&code=7.Anna"
                page.cookies.clear()
                answers = await asyncio.gather(
                    *(page.get(asked, headers=header) for _ in range(3))
                )
                assert sorted(map(end, answers)) == ["again", "again", "in"]

    asyncio.run(run())
    assert comms.calls("complete") == 10


def test_sign_ins_against_sign_outs_of_one_person(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double
) -> None:
    """The writers of a person's rows at once: sign-ins, which clear the sessions
    out of term, and sign-outs of those very sessions. The locks go one way, so no
    round ends in a deadlock: every step has its own good end."""

    async def leave(page: Page) -> str:
        return str((await page.post(LOGOUT)).status_code)

    async def run() -> None:
        app = create_app(settings_for(migrated_db, redis_url, comms=comms.url))
        async with pages(app, 8) as made:
            old, new = made[:4], made[4:]
            for _ in range(15):
                for page in old:
                    assert await back(page, await begin(page), "7.Anna") == "in"
                execute_now = "UPDATE sessions SET expires_at = now()"
                await asyncio.to_thread(execute, migrated_db, execute_now)
                states = [await begin(page) for page in new]
                steps: list[Callable[[], Awaitable[str]]] = []
                for at in range(4):
                    page, state = new[at], states[at]
                    steps.append(lambda p=page, s=state: back(p, s, "7.Anna"))  # type: ignore[misc]
                    steps.append(lambda p=old[at]: leave(p))  # type: ignore[misc]
                ends = await asyncio.gather(*(step() for step in steps))
                assert ends == ["in", "204"] * 4
                for page in new:
                    assert (await page.get(ME)).status_code == 200

    asyncio.run(run())
