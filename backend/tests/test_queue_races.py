"""Everybody who writes the queue of one party, at the same moment."""

import asyncio
from collections.abc import Callable, Iterator
from random import Random
from uuid import UUID, uuid4

import pytest
from redis import Redis

from app.main import create_app
from app.music import jobs
from app.music.measure import Sound
from app.queue.order import Answer, Command, Finished, Shuffle, Skip, Started
from app.queue.store import View
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from tests.comms_double import Double as Comms
from tests.conftest import execute, query_scalar, settings_for
from tests.evening import ASTRAY, good, held_do, see, tell
from tests.music import said
from tests.parties import form
from tests.s3_double import Double, s3_double
from tests.signin import comms
from tests.test_party_races import make, sign_in
from tests.test_signin_races import Page, pages
from tests.working import stores, track

__all__ = ["comms"]

SOUND = Sound(seconds=200, loudness=-14, starts=0, ends=200)
# A track not heard that stands behind one that was.
BEHIND = (
    "SELECT count(*) FROM turns AS a JOIN turns AS b USING (party_id) "
    "WHERE a.heard AND NOT b.heard AND a.place < b.place"
)
SOON = (
    "UPDATE parties SET ends_at = now() - interval '30 days' + interval '{1} ms', "
    "starts_at = now() - interval '30 days 2 hours' WHERE id = '{0}'"
)


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    return lambda: create_app(settings)


class Shown:
    """What the readers were shown: one version is one queue, whoever reads it."""

    def __init__(self) -> None:
        self.of: dict[int, object] = {}

    def add(self, view: View) -> View:
        queue = (view.playing, view.skip, view.next)
        assert self.of.setdefault(view.version, queue) == queue
        return view


async def _screen(own: Own, mine: str, shown: Shown, chance: Random) -> None:
    for _ in range(6):
        view = shown.add(await see(own, mine))
        if view.next:
            begun = Started(chance.choice(view.next).play)
            await tell(own, mine, begun)
            assert await tell(own, mine, begun) is Answer.PASSED


async def _remote(own: Own, mine: str, shown: Shown) -> None:
    for _ in range(4):
        view = shown.add(await see(own, mine))
        orders: list[Command] = [Shuffle(view.mix)]
        if view.playing is not None:
            orders.append(Skip(view.playing.play))
        await asyncio.gather(*(tell(own, mine, each) for each in orders * 2))


async def _measured(own: Own, mine: str, number: str) -> None:
    job = await held_do(own, mine, lambda held: jobs.take(held, UUID(number)))
    assert job is not None
    assert await held_do(own, mine, lambda held: jobs.settle(held, job, SOUND))


async def _owner(page: Page, path: str, gone: list[str]) -> None:
    """Removes tracks, changes the party and asks for places: the last two take the
    lock of the person first."""
    for each in gone:
        codes = [
            answer.status_code
            for answer in await asyncio.gather(
                page.delete(f"{path}/tracks/{each}"),
                page.put(path, json=form(name="x")),
                page.post(f"{path}/tracks", json=said(f"new {each}".encode())),
            )
        ]
        assert codes == [204, 200, 201]


def test_probe_MX_9_everything_at_once(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """Many rounds of a screen, two remotes, an owner and a worker. Nobody fails and
    nobody waits for ever; every good track is in the queue once, those not heard
    first; and whoever reads one version reads one queue."""

    async def run() -> None:
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            for number in range(15):
                path = await make(page)
                mine = path.rpartition("/")[2]
                made = await asyncio.to_thread(good, migrated_db, mine, 7)
                new = [
                    await asyncio.to_thread(track, migrated_db, None, mine)
                    for _ in range(3)
                ]
                shown = Shown()
                await asyncio.gather(
                    _screen(own, mine, shown, Random(number)),  # noqa: S311
                    _remote(own, mine, shown),
                    _remote(own, mine, shown),
                    _owner(page, path, made[:3]),
                    *(_measured(own, mine, each) for each in new),
                )
                for query in (ASTRAY, BEHIND):
                    found = await asyncio.to_thread(query_scalar, migrated_db, query)
                    assert found == 0
                there = f"SELECT count(*) FROM turns WHERE party_id = '{mine}'"  # noqa: S608
                assert await asyncio.to_thread(query_scalar, migrated_db, there) == 7
                assert (await page.delete(path)).status_code == 204

    asyncio.run(run())
    assert query_scalar(migrated_db, "SELECT count(*) FROM turns") == 0


def test_the_term_and_the_screen_at_once(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The music goes at the very moment a track begins: it sounds and is no more, or
    the party is closed and does not hear of it. Never a place with no track."""

    async def run() -> None:
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            for number in range(15):
                path = await make(page)
                mine = path.rpartition("/")[2]
                await asyncio.to_thread(good, migrated_db, mine, 4)
                first = (await see(own, mine)).next[0]
                soon = SOON.format(mine, 5 + 3 * (number % 10))
                await asyncio.to_thread(execute, migrated_db, soon)
                answer, _ = await asyncio.gather(
                    tell(own, mine, Started(first.play)), tidy(own)
                )
                await asyncio.sleep(0.05)  # the pass may have looked before the term
                await tidy(own)
                view = await see(own, mine)
                assert view.next == ()
                assert (view.playing is not None) == (answer is Answer.DONE)
                assert view.playing is None or not view.playing.there
                assert await tell(own, mine, Finished(uuid4())) is Answer.PASSED
                assert (await page.delete(path)).status_code == 204

    asyncio.run(run())
