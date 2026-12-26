"""What goes by itself: music out of its term, uploads that never came, files that are
left; and what a change of the party at the same moment does to it."""

import asyncio
from collections.abc import Callable, Iterator

import pytest
from redis import Redis

from app.main import create_app
from app.music import places
from app.parties.locks import hold_party
from app.worker import tidy as passes
from app.worker.__main__ import Own
from app.worker.tidy import tidy
from tests.comms_double import Double as Comms
from tests.conftest import execute, query_scalar, settings_for
from tests.music import LEFT, TRACKS, known, rows
from tests.parties import PARTIES, form
from tests.s3_double import Double, s3_double
from tests.signin import comms
from tests.test_party_races import make, sign_in
from tests.test_signin_races import pages
from tests.working import by_worker, party, stores, track

__all__ = ["comms"]

CLOSE = (
    "UPDATE parties SET ends_at = now() - interval '30 days', "
    "starts_at = now() - interval '30 days 2 hours' WHERE id = '{}'"
)

SOON = (
    "UPDATE parties SET ends_at = now() - interval '30 days' + interval '{1} ms', "
    "starts_at = now() - interval '30 days 2 hours' WHERE id = '{0}'"
)
ENDS = {(200, "upcoming", 1), (409, "closed", 0)}


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


def test_music_out_of_its_term_goes(migrated_db: str, s3: Double) -> None:
    """At seven days, and not a minute before; the parties stay."""
    old = party(migrated_db, "-31 days", "-30 days")
    young = party(migrated_db, "-30 days -1 hour", "-29 days -23 hours -59 minutes")
    ahead = party(migrated_db)
    for each in (old, young, ahead):
        for _ in range(2):
            track(migrated_db, s3, each, b"x")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (4, 0, 4)
    kept = {path.split("/")[2] for path in s3.there}
    assert kept == {young, ahead}
    assert query_scalar(migrated_db, "SELECT count(*) FROM parties") == 3
    asked = len(s3.asked)
    assert by_worker(migrated_db, s3.url, tidy) is True  # and there is no more to do
    assert len(s3.asked) == asked


def test_uploads_that_never_came_go(migrated_db: str, s3: Double) -> None:
    """Of a party nobody comes to: both a place not used and an upload cut off. One
    that is still on its way is not touched."""
    mine = party(migrated_db)
    track(migrated_db, s3, mine, b"cut off", until="now()")
    unused = track(migrated_db, None, mine, until="now() - interval '1 hour'")
    execute(
        migrated_db,
        f"UPDATE tracks SET claimed = false WHERE id = '{unused}'",  # noqa: S608
    )
    track(migrated_db, s3, mine, b"on its way", until="now() + interval '1 hour'")
    track(migrated_db, s3, mine, b"there")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (2, 0, 2)
    deleted = [path for method, path in s3.asked if method == "DELETE"]
    assert len(deleted) == 1  # a place not used has no file


def test_more_than_a_hundred_of_a_kind(migrated_db: str, s3: Double) -> None:
    """One pass does all there is."""
    for _ in range(3):
        mine = party(migrated_db, "-31 days", "-30 days")
        execute(migrated_db, rows(f"/{mine}", 100))
    for _ in range(passes.AT_ONCE + 5):
        execute(
            migrated_db,
            "INSERT INTO leftovers VALUES (gen_random_uuid(), gen_random_uuid(), "
            "now())",
        )
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 0, 0)
    deleted = [path for method, path in s3.asked if method == "DELETE"]
    assert len(deleted) == len(set(deleted)) == 300 + passes.AT_ONCE + 5


def test_more_parties_than_a_hundred(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(passes, "AT_ONCE", 2)
    for _ in range(5):
        track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"), b"x")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 0, 0)


def test_what_the_storage_did_not_delete_goes_later(
    migrated_db: str, s3: Double
) -> None:
    """The person is told at once that the music is gone; its files are written down,
    and go when the storage is back, a file an upload may be writing the last."""
    track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"), b"x")
    s3.answers = [(503, "SlowDown")]
    for _ in range(3):
        assert by_worker(migrated_db, s3.url, tidy) is True
        assert known(migrated_db, s3) == (0, 1, 1)
    assert len(s3.asked) == 1  # it is let be for a minute
    s3.answers = [(200, "")]
    execute(migrated_db, "UPDATE leftovers SET not_before = now() + interval '1 hour'")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 1, 1)
    execute(migrated_db, "UPDATE leftovers SET not_before = now()")
    assert by_worker(migrated_db, s3.url, tidy) is True
    assert known(migrated_db, s3) == (0, 0, 0)


def test_two_workers_tidy_at_once(migrated_db: str, s3: Double) -> None:
    for _ in range(6):
        mine = party(migrated_db, "-31 days", "-30 days")
        for _ in range(3):
            track(migrated_db, s3, mine, b"x")

    async def run() -> None:
        both = [stores(migrated_db, s3.url) for _ in range(2)]
        async with both[0] as one, both[1] as two:
            assert all(await asyncio.gather(tidy(one), tidy(two)))

    asyncio.run(run())
    assert known(migrated_db, s3) == (0, 0, 0)


# -- against a change of the party -------------------------------------------------


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    return lambda: create_app(settings)


def test_a_party_made_longer_keeps_its_music_or_is_closed(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The change and the removal at the very moment of the term, many rounds, either
    of them first by turns. Never both a party to come and its music gone."""

    async def run() -> set[int]:
        codes = set()
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            for number in range(30):
                path = await make(page, name="x")
                mine = path.rpartition("/")[2]
                await asyncio.to_thread(track, migrated_db, s3, mine, b"x")
                soon = SOON.format(mine, 10 + 3 * (number % 10))
                await asyncio.to_thread(execute, migrated_db, soon)

                async def longer(path: str = path) -> int:
                    answer = await page.put(path, json=form(name="y"))
                    return answer.status_code

                code, _ = await asyncio.gather(longer(), tidy(own))
                await tidy(own)  # it may have looked before the term
                there = len((await page.get(f"{path}/tracks")).json()["tracks"])
                state = (await page.get(path)).json()["state"]
                assert (code, state, there) in ENDS
                codes.add(code)
                assert (await page.delete(path)).status_code == 204
        return codes

    # Which comes first is of the moment; that both happen is not asked of 30 rounds.
    assert asyncio.run(run()) <= {200, 409}


@pytest.mark.parametrize("first", ["change", "removal"])
def test_who_comes_second_sees_what_the_first_did(
    first: str,
    app: Callable[[], object],
    migrated_db: str,
    s3: Double,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each order by itself: the pass found the party closed, and by the time it has
    the lock the party is to come; or the other way round."""

    async def run() -> None:
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            path = await make(page, name="x")
            mine = path.rpartition("/")[2]
            await asyncio.to_thread(track, migrated_db, s3, mine, b"x")
            await asyncio.to_thread(execute, migrated_db, CLOSE.format(mine))
            true = hold_party
            again = (
                "UPDATE parties SET starts_at = now(), "  # noqa: S608
                f"ends_at = now() + interval '1 hour' WHERE id = '{mine}'"
            )

            async def held(*args: object, **more: object) -> object:
                # A change that had the lock while the pass waited for it.
                if first == "change":
                    await asyncio.to_thread(execute, migrated_db, again)
                return await true(*args, **more)  # type: ignore[arg-type]

            monkeypatch.setattr(passes, "hold_party", held)
            assert await tidy(own) is True
            answer = await page.put(path, json=form(name="y"))
            tracks = (await page.get(f"{path}/tracks")).json()["tracks"]
            expected = (200, 1) if first == "change" else (409, 0)
            assert (answer.status_code, len(tracks)) == expected

    asyncio.run(run())


def test_a_removal_meanwhile_is_no_failure(
    migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The party found is gone by the time its lock is asked for."""
    track(migrated_db, s3, party(migrated_db, "-31 days", "-30 days"))
    true = hold_party

    async def run(own: Own) -> bool:
        async def held(*args: object, **more: object) -> object:
            await asyncio.to_thread(
                execute, migrated_db, "DELETE FROM tracks", "DELETE FROM parties"
            )
            return await true(*args, **more)  # type: ignore[arg-type]

        monkeypatch.setattr(passes, "hold_party", held)
        return await tidy(own)

    assert by_worker(migrated_db, s3.url, run) is True
    assert query_scalar(migrated_db, TRACKS) == query_scalar(migrated_db, LEFT) == 0


def test_the_pages_of_a_person_see_it(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """After the pass: the party is there, its list is empty, its room is free."""

    async def run() -> None:
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            path = await make(page)
            mine = path.rpartition("/")[2]
            await asyncio.to_thread(track, migrated_db, s3, mine, b"x")
            assert (await page.get(f"{path}/tracks")).json()["used"] == 1
            await asyncio.to_thread(execute, migrated_db, CLOSE.format(mine))
            await tidy(own)
            music = (await page.get(f"{path}/tracks")).json()
            assert (music["tracks"], music["used"]) == ([], 0)
            assert (await page.get(PARTIES)).json()["parties"][0]["state"] == "closed"
            assert music["room"] == places.ROOM

    asyncio.run(run())
