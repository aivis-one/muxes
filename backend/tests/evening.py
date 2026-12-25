"""An evening of the tests: a party with good tracks, and the commands to its queue,
each in a transaction of its own as a route or the worker makes it."""

from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

from app.parties.locks import Held, hold_party
from app.queue import store
from app.queue.order import Answer, Command
from app.queue.store import Item, View
from app.worker.__main__ import Own
from tests.conftest import execute, query_scalar
from tests.working import by_worker

GOOD = (
    "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed, "
    "verdict, seconds, loudness, sound_from, sound_to) VALUES ('{0}', '{1}', "
    "encode(sha256('{0}'::bytea), 'hex'), 1, 't {0}', 'a', true, "
    "'ok', 200, -14, 1.5, 190)"
)
# Whatever a change of the queue may write, to the byte; when it was heard last is no
# matter of the queue.
KEPT = (
    "SELECT concat_ws('/', "
    "(SELECT string_agg(t::text, ';' ORDER BY t.party_id, t.place) FROM turns AS t), "
    "(SELECT string_agg((to_jsonb(p) - 'heard_at')::text, ';' ORDER BY p.party_id) "
    "FROM playing AS p), "
    "(SELECT string_agg(e::text, ';' ORDER BY e.id) FROM parties AS e), "
    "(SELECT string_agg(r::text, ';' ORDER BY r.id) FROM tracks AS r))"
)
# The good tracks and the places: the same tracks, each once, each of its own party.
ASTRAY = (
    "SELECT count(*) FROM (SELECT id, party_id FROM tracks WHERE verdict = 'ok') AS r "
    "FULL JOIN turns AS t ON t.track_id = r.id AND t.party_id = r.party_id "
    "WHERE r.id IS NULL OR t.track_id IS NULL"
)


def kept(database: str) -> str:
    found = query_scalar(database, KEPT)
    assert found
    return str(found)


async def held_do[T](own: Own, party: str, do: Callable[[Held], Awaitable[T]]) -> T:
    async with own.sessions.begin() as session:
        held = await hold_party(session, UUID(party), owner_id=None)
        assert held is not None
        return await do(held)


async def tell(own: Own, party: str, command: Command) -> Answer:
    return await held_do(own, party, lambda held: store.act(held, command))


async def see(own: Own, party: str) -> View:
    async with own.sessions() as session:
        view = await store.look(session, UUID(party), owner_id=None)
    assert view is not None
    return view


def evening[T](database: str, act: Callable[[Own], Awaitable[T]]) -> T:
    return by_worker(database, None, act)


def good(database: str, party: str, count: int = 1) -> list[str]:
    """Tracks found good, in the queue by the way the worker brings them there."""
    made = [str(uuid4()) for _ in range(count)]
    execute(database, *(GOOD.format(each, party) for each in made))

    async def run(own: Own) -> None:
        for each in made:
            await held_do(own, party, lambda held, e=each: store.enter(held, [UUID(e)]))  # type: ignore[misc]

    evening(database, run)
    return made


def playing(view: View) -> Item:
    assert view.playing is not None
    return view.playing
