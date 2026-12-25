"""Writers of one party, and of one person's parties, at the same time."""

import asyncio
from collections.abc import Callable
from uuid import UUID, uuid4

import httpx
import pytest
from redis import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import make_engine, make_sessions
from app.main import create_app
from app.parties.locks import hold_party
from tests.comms_double import Double
from tests.conftest import execute, query_scalar, settings_for
from tests.parties import COUNT, PARTIES, form, hours
from tests.signin import comms
from tests.test_signin_races import Page, back, begin, pages

__all__ = ["comms"]


async def sign_in(page: Page, code: str = "7.Anna") -> None:
    assert await back(page, await begin(page), code) == "in"


async def make(page: Page, **changed: object) -> str:
    answer = await page.post(PARTIES, json=form(**changed))
    assert answer.status_code == 201, answer.text
    return f"{PARTIES}/{answer.json()['id']}"


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double
) -> Callable[[], object]:
    """A new application each time: one lives in one loop."""
    settings = settings_for(migrated_db, redis_url, comms=comms.url)
    return lambda: create_app(settings)


def test_probe_MX_6_a_change_and_a_removal_at_once(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Many rounds, two changes and two removals of one party: whoever comes after
    the removal finds no party, and nobody a failure or a deadlock. Two rounds of three
    have their order made: the party is held until the first of them waits for it. So a
    change that goes through and one that does not are both seen, whatever the luck."""

    async def waits(watch: AsyncConnection, many: int) -> None:
        query = text(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database()"
        )
        async with asyncio.timeout(10):
            while await watch.scalar(query) != many:  # noqa: ASYNC110 -- of the database
                await asyncio.sleep(0.01)

    async def run() -> list[tuple[int, list[int]]]:
        rounds = []
        engine = make_engine(migrated_db)
        watch = await engine.connect()
        await watch.execution_options(isolation_level="AUTOCOMMIT")
        async with pages(app(), 4) as made:
            for page in made:
                await sign_in(page)
            for number in range(24):
                path = await make(made[0])
                calls = [
                    lambda path=path: made[0].put(path, json=form(name="one")),
                    lambda path=path: made[2].delete(path),
                    lambda path=path: made[1].put(path, json=form(name="two")),
                    lambda path=path: made[3].delete(path),
                ]
                first = number % 3  # a change, a removal, nobody by our will
                tasks = {}
                if first < 2:
                    async with engine.begin() as holder:
                        await holder.execute(text("SELECT 1 FROM parties FOR UPDATE"))
                        tasks[first] = asyncio.create_task(calls[first]())
                        await waits(watch, 1)
                        for at in {0, 1, 2, 3} - {first}:
                            tasks[at] = asyncio.create_task(calls[at]())
                        await waits(watch, 4)
                else:
                    tasks = {at: asyncio.create_task(calls[at]()) for at in range(4)}
                codes = [(await tasks[at]).status_code for at in (0, 2, 1, 3)]
                assert set(codes[:2]) <= {200, 404}
                assert sorted(codes[2:]) == [204, 404]
                rounds.append((first, codes))
                assert (await made[0].get(path)).status_code == 404
        await watch.close()
        await engine.dispose()
        return rounds

    rounds = asyncio.run(run())
    assert {codes[0] for first, codes in rounds if first == 0} == {200}
    assert {code for first, codes in rounds if first == 1 for code in codes[:2]} == {
        404
    }
    assert query_scalar(migrated_db, COUNT) == 0


def test_a_change_waits_and_sees_what_was_done(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Each end of the race, made to happen: another holds the row first."""

    async def after(sql: str) -> tuple[int, str]:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page, starts=hours(-3), ends=hours(2))
            engine = make_engine(migrated_db)
            async with engine.begin() as other:
                await other.execute(text("SELECT 1 FROM parties FOR UPDATE"))
                asked = asyncio.create_task(page.put(path, json=form(name="late")))
                await asyncio.sleep(0.4)
                assert not asked.done()
                await other.execute(text(sql))
            answer = await asked
            await engine.dispose()
            left = (await page.get(PARTIES)).json()["parties"]
            return answer.status_code, ",".join(each["name"] for each in left)

    assert asyncio.run(after("SELECT 1")) == (200, "late")
    execute(migrated_db, "DELETE FROM parties")
    assert asyncio.run(after("DELETE FROM parties")) == (404, "")
    # it ended meanwhile: with new hours it is to come again (changed by MX-7)
    over = "UPDATE parties SET starts_at = now() - interval '2 hours', ends_at = now()"
    assert asyncio.run(after(over)) == (200, "late")


def test_the_time_is_asked_after_the_wait(migrated_db: str) -> None:
    """The holder changes nothing: the row is the same, the time is not."""
    owner = uuid4()
    execute(
        migrated_db,
        f"INSERT INTO users (id, telegram_id, bot_access) VALUES ('{owner}', 7, true)",  # noqa: S608
        "INSERT INTO parties (id, owner_id, name, zone, starts_at, ends_at, attempt) "
        "SELECT id, id, 'x', 'UTC', now(), now() + interval '2 hours', id FROM users",
    )

    async def run() -> float:
        engine = make_engine(migrated_db)
        sessions = make_sessions(engine)
        try:
            async with sessions.begin() as first:
                held = await hold_party(first, owner, owner_id=owner)
                assert held is not None

                async def second() -> float:
                    async with sessions.begin() as session:
                        again = await hold_party(session, owner, owner_id=None)
                        assert again is not None
                        return (again.now - held.now).total_seconds()

                waiting = asyncio.create_task(second())
                await asyncio.sleep(0.6)
                # a stranger neither waits nor takes
                async with sessions.begin() as session:
                    stranger = hold_party(session, owner, owner_id=uuid4())
                    assert await asyncio.wait_for(stranger, 0.3) is None
                assert not waiting.done()
            return await waiting
        finally:
            await engine.dispose()

    assert asyncio.run(run()) >= 0.6


def test_presses_at_once_make_one_party(
    app: Callable[[], object], migrated_db: str
) -> None:
    async def run() -> None:
        async with pages(app(), 4) as made:
            for page in made:
                await sign_in(page)
            for number in range(1, 11):
                asked = form()
                answers = await asyncio.gather(
                    *(page.post(PARTIES, json=asked) for page in made)
                )
                codes = sorted(each.status_code for each in answers)
                assert codes == [200, 200, 200, 201]
                assert len({UUID(each.json()["id"]) for each in answers}) == 1
                assert await asyncio.to_thread(query_scalar, migrated_db, COUNT) == (
                    number
                )

    asyncio.run(run())


def test_the_last_place_is_taken_once(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Nineteen are there: of four at once one is made; a sign-in of the same
    person, who is locked meanwhile, goes on."""

    async def run() -> None:
        async with pages(app(), 5) as made:
            for page in made:
                await sign_in(page)
            path = ""
            for _ in range(20):
                path = await make(made[0])
            for _ in range(8):
                assert (await made[0].delete(path)).status_code == 204
                state = await begin(made[4])
                came = asyncio.create_task(back(made[4], state, "7.Anna"))
                answers: list[httpx.Response] = await asyncio.gather(
                    *(page.post(PARTIES, json=form()) for page in made[:4])
                )
                assert await came == "in"
                codes = sorted(each.status_code for each in answers)
                assert codes == [201, 409, 409, 409]
                (one,) = [each for each in answers if each.status_code == 201]
                path = f"{PARTIES}/{one.json()['id']}"

    asyncio.run(run())
    assert query_scalar(migrated_db, COUNT) == 20
