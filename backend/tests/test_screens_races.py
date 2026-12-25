"""Everybody who writes the screen of one party, at the same moment."""

import asyncio
from collections.abc import Callable

from redis import Redis

from app.main import create_app
from tests.comms_double import Double as Comms
from tests.conftest import query_scalar, settings_for
from tests.evening import ASTRAY, good, see
from tests.parties import form
from tests.served import Screen
from tests.signin import comms
from tests.test_party_races import make, sign_in
from tests.test_signin_races import Page, pages
from tests.working import stores

__all__ = ["comms"]

OF_THE_STAGE = (
    "SELECT count(*) FROM passes JOIN parties ON parties.id = passes.party_id "
    "WHERE passes.stage > parties.stage"
)


async def _token(page: Page, path: str) -> str:
    return str((await page.post(f"{path}/screens")).json()["token"])


async def _plays(screen: Screen, look: Callable[[], object], takes: int) -> set[int]:
    """Takes the stage, tells what it plays, and does not give up at once."""
    codes = set()
    for _ in range(takes):
        view = await look()  # type: ignore[misc]
        codes.add(await screen.take(screen.stage))
        if view.next:
            play = view.next[0].play
            codes.add(await screen.say("started", play))
            codes.add(await screen.say("position", play, second=5))
        screen.stage += 1
    return codes


def test_screens_and_the_owner_at_once(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms
) -> None:
    """Many rounds: two screens after one stage, the owner who removes a track, changes
    the party, gives another pass and takes all of them back. Nobody fails and nobody
    waits for ever; what was refused has changed nothing it should not."""
    app = create_app(settings_for(migrated_db, redis_url, comms=comms.url))

    async def run() -> set[int]:
        found: set[int] = set()
        async with pages(app, 1) as (page,), stores(migrated_db, None) as own:
            await sign_in(page)
            for number in range(20):
                path = await make(page)
                mine = path.rpartition("/")[2]
                made = await asyncio.to_thread(good, migrated_db, mine, 5)
                token = await _token(page, path)
                screens = [Screen(page, mine, token) for _ in range(2)]

                async def look(party: str = mine) -> object:
                    return await see(own, party)

                async def owner(
                    where: str = path, gone: str = made[0], back: bool = number % 2 == 1
                ) -> set[int]:
                    answers = await asyncio.gather(
                        page.delete(f"{where}/tracks/{gone}"),
                        page.put(where, json=form(name="x")),
                        page.post(f"{where}/screens"),
                    )
                    codes = [each.status_code for each in answers]
                    assert codes == [204, 200, 201]
                    if back:
                        answer = await page.delete(f"{where}/screens")
                        assert answer.status_code == 204
                    return set()

                codes = await asyncio.gather(
                    *(_plays(each, look, 4) for each in screens), owner()
                )
                found |= codes[0] | codes[1]
                assert await asyncio.to_thread(query_scalar, migrated_db, ASTRAY) == 0
                ahead = await asyncio.to_thread(query_scalar, migrated_db, OF_THE_STAGE)
                assert ahead == 0
                if number % 2:
                    assert await screens[0].say("finished", mine) == 404
                assert (await page.delete(path)).status_code == 204
        return found

    assert asyncio.run(run()) == {200, 204, 404, 409}
    assert query_scalar(migrated_db, "SELECT count(*) FROM passes") == 0
