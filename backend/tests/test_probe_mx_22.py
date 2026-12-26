"""The order of the queue by tempo: at every step, for an evening, in the database."""

import asyncio
import json
import statistics
import time
from collections.abc import Awaitable, Callable, Iterator
from itertools import pairwise
from random import Random
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import text as text_of

from app.grid import jobs
from app.music.measure import Sound
from app.parties.locks import Held
from app.queue import store
from app.queue.order import (
    ARRANGES,
    Anew,
    Answer,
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
from app.queue.tempo import UNKNOWN, Tempo, joins
from app.worker.__main__ import Own
from tests.conftest import alembic_config, execute, query_scalar
from tests.evening import ASTRAY, GOOD, evening, good, held_do, kept, see, tell
from tests.s3_double import Double, s3_double
from tests.signin import comms
from tests.starters import by_hand
from tests.test_party_races import make, sign_in
from tests.test_queue_races import (
    BEHIND,
    Shown,
    _measured,
    _owner,
    _remote,
    _screen,
    app,
)
from tests.test_signin_races import pages
from tests.test_tempo import level, sets
from tests.working import party, stores, track

__all__ = ["app", "comms"]

FOUR_HOURS = 150
"""Tracks of a hundred seconds, less the fades."""


def tracks(state: State) -> list[UUID]:
    return [each.track for each in state.turns]


def filled(tempos: dict[UUID, Tempo], chance: Random) -> State:
    state, _ = after(State(), Enter(list(tempos)), chance.getrandbits(64), tempos)
    return state


def go(state: State, chance: Random) -> State:
    state, answer = after(state, Started(state.turns[0].play), chance.getrandbits(64))
    assert answer is Answer.DONE
    return state


def apart(state: State) -> bool:
    """Of those heard, all but the nearest wait for more than half of the others."""
    turns = state.turns
    lately = {each.track: each.nth or 0 for each in turns if each.heard}
    for at, turn in enumerate(turns):
        if at == 0 or turn.track not in lately:
            continue
        since = {t for t, nth in lately.items() if nth > lately[turn.track]}
        if len(since | {each.track for each in turns[:at]}) <= (len(turns) - 1) / 2:
            return False
    return True


def more_pairs_or_same(state: State, tempos: dict[UUID, Tempo]) -> bool:
    again, answer = after(state, Tuned(), 1, tempos)

    def pairs(of: State) -> int:
        sounds = [] if of.playing is None else [of.playing.track]
        order = [tempos.get(each, UNKNOWN) for each in (*sounds, *tracks(of))]
        return sum(joins(a.leave, b.enter) for a, b in pairwise(order))

    return (again == state) is (answer is Answer.PASSED) and (
        again == state or pairs(again) >= pairs(state)
    )


def _change(state: State, chance: Random) -> Change:
    turn = chance.choice(state.turns) if state.turns else Turn(uuid4(), uuid4())
    sounds = state.playing.play if state.playing else uuid4()
    nearest = state.turns[0].play if state.turns else uuid4()
    every: list[Change] = [
        *[Started(nearest)] * 8,
        *[Tuned()] * 6,
        Finished(sounds),
        Failed(turn.play, Why.FILE),
        Skip(sounds),
        *[Shuffle(state.mix)] * 2,
        *[Enter([uuid4() for _ in range(chance.randint(1, 3))])] * 2,
        Leave([turn.track]),
    ]
    return Anew() if chance.random() < 0.01 else chance.choice(every)


@pytest.mark.parametrize("size", [1, 2, 3, 5, 12, 30])
def test_probe_MX_22_the_order_holds_at_every_step(size: int) -> None:
    done = set()
    for seed in range(60):
        chance = Random(seed)  # noqa: S311
        tempos: dict[UUID, Tempo] = {uuid4(): UNKNOWN for _ in range(size)}
        state = filled(tempos, chance)
        heard: list[UUID] = []
        for _ in range(150):
            change = _change(state, chance)
            if isinstance(change, Enter) and len(state.turns) > size:
                continue
            if isinstance(change, Tuned):
                for each in chance.sample(list(tempos), min(len(tempos), 3)):
                    bpm = chance.uniform(90, 150)
                    tempos[each] = chance.choice(
                        [level(bpm), Tempo(bpm, None), Tempo(bpm, 100), UNKNOWN]
                    )
            before = state
            state, answer = after(before, change, chance.getrandbits(64), tempos)
            if answer is not Answer.DONE:
                assert state == before
                continue
            done.add(type(change).__name__)
            found = tracks(state)
            assert len(found) == len(set(found))
            assert [e.heard for e in state.turns] == sorted(
                e.heard for e in state.turns
            )
            if isinstance(change, Anew):
                heard = []
            elif isinstance(change, Started):
                heard.append(before.turns[0].track)
                assert found == [*tracks(before)[1:], heard[-1]]  # and nothing else
            assert {t.track for t in state.turns if t.heard} == set(heard) & set(found)
            if len(found) > 1 and heard:
                assert found[0] != heard[-1]
            if not isinstance(change, ARRANGES):
                continue
            # the nearest is with the screen, unless it is the one that went
            old = before.turns[:1]
            stays = old and old[0].track in found and before.playing is not None
            came = isinstance(change, Enter) and old and old[0].heard
            if stays and not came and not isinstance(change, Anew):
                assert state.turns[0] == old[0]
            if not isinstance(change, Shuffle) or len(found) > 5:
                assert apart(state)
            if isinstance(change, Shuffle):
                assert found != tracks(before)
            else:  # it moves for more pairs, and for nothing else
                assert more_pairs_or_same(state, tempos)
    every = {"Started", "Finished", "Failed", "Skip", "Enter", "Leave", "Anew"}
    assert done >= (every if size < 3 else every | {"Shuffle", "Tuned"})


def _four_hours(
    count: int, measured_every: int | None, seed: int
) -> tuple[float, list[int], list[int]]:
    """The share of pairs that join, after how many tracks each came back, and how late
    a track that never has a tempo was. ``None``: all were measured beforehand."""
    chance = Random(seed)  # noqa: S311
    ids = [uuid4() for _ in range(count)]
    true = {each: level(chance.uniform(90, 150)) for each in ids}
    true[ids[0]] = UNKNOWN
    known = dict(true) if measured_every is None else {}
    waiting = [] if measured_every is None else chance.sample(ids, count)
    state = filled({each: known.get(each, UNKNOWN) for each in ids}, chance)
    was_at, late = tracks(state).index(ids[0]), []
    played: list[UUID] = []
    back = []
    for second in range(0, FOUR_HOURS * 95, 5):
        if second % 95 == 0:
            now = state.turns[0].track
            if now in played:
                last = len(played) - 1 - played[::-1].index(now)
                others = set(played[last + 1 :])
                assert len(others) > (count - 1) / 2
                back.append(len(played) - last)
            elif now == ids[0]:
                late.append(len(played) - was_at)
            played.append(now)
            state = go(state, chance)
        if waiting and measured_every and second % measured_every == 0:
            each = waiting.pop()
            known[each] = true[each]
            state, _ = after(state, Tuned(), 1, known)
    pairs = pairwise(played)
    good_ones = sum(joins(true[a].leave, true[b].enter) for a, b in pairs)
    return 100 * good_ones / (len(played) - 1), back, late


def test_probe_MX_22_an_evening_of_four_hours(
    capsys: pytest.CaptureFixture[str],
) -> None:
    lines, shares = [], {}
    for every in (None, 20, 60):
        found = [_four_hours(30, every, seed) for seed in range(25)]
        shares[every] = statistics.mean(share for share, *_ in found)
        back = [each for _, some, _ in found for each in some]
        late = [each for *_, some in found for each in some]
        when = "beforehand" if every is None else f"one in {every} s"
        lines.append(
            f"measured {when:14} {shares[every]:3.0f} of 100 pairs join, a track is "
            f"back after {min(back)}..{max(back)}, one of no tempo up to {max(late)} "
            "places late"
        )
        assert len(late) == len(found)  # it sounded in the first round
    with capsys.disabled():
        print("\n30 tracks, four hours:\n" + "\n".join(lines))
    assert shares[None] > 85
    assert shares[60] > 60


@pytest.mark.parametrize("count", [3, 5, 10, 30])
@pytest.mark.parametrize("heard", [False, True])
def test_probe_MX_22_twenty_shuffles(
    count: int, heard: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    first, all_of_them = [], []
    for seed in range(30):
        chance = Random(seed)  # noqa: S311
        some = sets(count, chance)["even from 90 to 150"]
        tempos = {uuid4(): each for each in some}
        state = filled(tempos, chance)
        for _ in range(count if heard else 0):
            state = go(state, chance)

        def share(of: State) -> float:
            order = [tempos[each] for each in tracks(of)]  # noqa: B023
            pairs = pairwise(order)
            return sum(joins(a.leave, b.enter) for a, b in pairs) / (count - 1)

        first.append(share(state))
        orders = [tracks(state)]
        for _ in range(20):
            state, answer = after(
                state, Shuffle(state.mix), chance.getrandbits(64), tempos
            )
            if answer is Answer.NOTHING_TO_MIX:
                assert count == 3
                assert heard  # one sounds, one is the nearest, one is left
                break
            orders.append(tracks(state))
            assert orders[-1] != orders[-2]
            assert orders[-1][0] == orders[0][0]
            all_of_them.append(share(state))
        if count == 30:
            assert len({tuple(each) for each in orders}) == 21
    if all_of_them:
        was, now = statistics.mean(first), statistics.mean(all_of_them)
        with capsys.disabled():
            print(
                f"\n{count} tracks, {'heard' if heard else 'new'}: "
                f"{100 * was:.0f} of 100 pairs join, shuffled {100 * now:.0f}",
                end="",
            )
        if count == 30:
            assert now > was - 0.12


# -- in the database -------------------------------------------------------------------

GRID = "UPDATE tracks SET grid = '{1}'::jsonb, exact = true WHERE id = '{0}'"


def grid(bpm: float) -> str:
    """As long as a true one."""
    borders = [round(at * 15.484, 4) for at in range(14)]
    return json.dumps(
        {
            **{"confidence": 0.987, "reasons": [], "bpm": bpm, "firstBeat": 0.4123},
            **{"measures": {f"measure {at}": at / 7 for at in range(10)}},
            **{"inBorders": borders, "outBorders": borders},
        }
    )


async def tuned(own: Own, mine: str, *some: tuple[str, float]) -> None:
    """What ``worker`` does with a grid."""

    async def write(held: Held) -> None:
        for number, bpm in some:
            await held.session.execute(text_of(GRID.format(number, grid(bpm))))
        await store.tuned(held)

    await held_do(own, mine, write)


async def measured(own: Own, mine: str, number: str, bpm: float) -> bool:
    """What ``grid`` does: it takes the track, and writes what came of it."""
    async with own.sessions.begin() as session:
        await session.execute(
            text_of(f"UPDATE tracks SET grid_version = NULL WHERE id = '{number}'")  # noqa: S608
        )
    job = await jobs.take(own, UUID(mine), UUID(number))
    return job is not None and await jobs.settle(
        own, job, json.loads(grid(bpm)), exact=True
    )


def order_of(database: str) -> list[str]:
    found = query_scalar(
        database, "SELECT string_agg(track_id::text, ',' ORDER BY place) FROM turns"
    )
    return str(found).split(",")


def test_a_tempo_that_comes_moves_all_but_the_nearest(migrated_db: str) -> None:
    mine = party(migrated_db)
    made = good(migrated_db, mine, 12)

    async def run(own: Own) -> None:
        await tell(own, mine, Started((await see(own, mine)).next[0].play))
        nearest = (await see(own, mine)).next[0]
        now = await asyncio.to_thread(order_of, migrated_db)
        await tuned(
            own, mine, *((each, 100 + 28 * (now.index(each) % 2)) for each in made)
        )
        assert (await see(own, mine)).next[0] == nearest
        bpm = {each: 100 + 28 * (now.index(each) % 2) for each in made}
        order = [bpm[e] for e in (await asyncio.to_thread(order_of, migrated_db))[:-1]]
        assert sum(a != b for a, b in pairwise(order)) == 1
        # the same again, and that of a track nobody has: nothing is another
        was = await asyncio.to_thread(kept, migrated_db)
        await tuned(own, mine, *bpm.items())
        assert await asyncio.to_thread(kept, migrated_db) == was

    evening(migrated_db, run)


@pytest.mark.parametrize("how", ["settle", "replace", "give back"])
def test_whoever_writes_a_grid_arranges_the_queue(migrated_db: str, how: str) -> None:
    """``grid`` has three ways to write one. Of six tracks the tempos go by turns, two
    of them; when all are written, those of one tempo stand together."""
    mine = party(migrated_db)
    good(migrated_db, mine, 6)

    async def run(own: Own) -> list[float | None]:
        now = await asyncio.to_thread(order_of, migrated_db)
        bpm = dict(zip(now, (100, 128, 100, 128, 100, 128), strict=True))
        for each in now:
            job = await jobs.take(own, UUID(mine), UUID(each))
            assert job is not None
            found = json.loads(grid(bpm[each]))
            if how == "settle":
                assert await jobs.settle(own, job, found, exact=True)
            elif how == "replace":
                name = await jobs.promise(own, job)
                assert name is not None
                sound = Sound(seconds=200, loudness=-14, starts=0, ends=200)
                assert await jobs.replace(own, job, name, 1, sound, found)
            else:  # the tempo is known and the file is not ready: no beat to mix on yet
                await jobs.give_back(own, job, counted=False, grid=found)
        return [bpm[e] for e in await asyncio.to_thread(order_of, migrated_db)]

    order = evening(migrated_db, run)
    parted = sum(a != b for a, b in pairwise(order))
    assert parted == (5 if how == "give back" else 1)


def test_the_version_grows_when_the_nearest_three_are_others(migrated_db: str) -> None:
    mine = party(migrated_db)
    good(migrated_db, mine, 8)
    seen_ = set()

    async def run(own: Own) -> None:
        chance = Random(3)  # noqa: S311
        for _ in range(40):
            was = await see(own, mine)
            each = chance.choice(await asyncio.to_thread(order_of, migrated_db))
            await tuned(own, mine, (each, chance.uniform(90, 150)))
            now = await see(own, mine)
            moved = now.next != was.next
            assert (now.version != was.version) is moved
            seen_.add(moved)

    evening(migrated_db, run)
    assert seen_ == {True, False}


def test_the_grid_of_the_set_counts_at_the_next_change(migrated_db: str) -> None:
    """It is one for all the parties, and wakes none of them."""
    execute(migrated_db, *by_hand([f"s{at}" for at in range(8)]))
    execute(
        migrated_db,
        f"UPDATE starter_files SET exact = true, grid = '{grid(100)}'",  # noqa: S608
        f"UPDATE starter_files SET grid = '{grid(128)}' WHERE place % 2 = 0",  # noqa: S608
    )
    mine = party(migrated_db)
    execute(
        migrated_db,
        "INSERT INTO tracks (id, party_id, starter_id, sha256, size, title, artist, "  # noqa: S608
        "claimed, verdict, seconds, loudness, sound_from, sound_to) "
        f"SELECT gen_random_uuid(), '{mine}', id, sha256, size, title, artist, true, "
        "'ok', seconds, loudness, sound_from, sound_to FROM starter_files",
    )
    new = str(
        query_scalar(migrated_db, "SELECT string_agg(id::text, ',') FROM tracks")
    ).split(",")
    evening(
        migrated_db,
        lambda own: held_do(
            own, mine, lambda h: store.enter(h, [UUID(e) for e in new])
        ),
    )
    places = str(
        query_scalar(
            migrated_db,
            "SELECT string_agg((f.place % 2)::text, '' ORDER BY t.place) FROM turns t "
            "JOIN tracks r ON r.id = t.track_id JOIN starter_files f "
            "ON f.id = r.starter_id",
        )
    )
    assert places in ("00001111", "11110000")


def test_a_closed_party_is_not_arranged(migrated_db: str) -> None:
    mine = party(migrated_db)
    made = good(migrated_db, mine, 6)
    execute(
        migrated_db,
        "UPDATE parties SET starts_at = now() - interval '30 days', "
        "ends_at = now() - interval '29 days'",
        *(GRID.format(each, grid(90 + 9 * at)) for at, each in enumerate(made)),
    )
    was = kept(migrated_db)
    evening(migrated_db, lambda own: tuned(own, mine))
    assert kept(migrated_db) == was


def test_the_step_of_the_order_keeps_a_party_that_goes_on(clean_db: str) -> None:
    """The server is updated in the middle of an evening: what sounds, what is next and
    the whole order are the same, and those heard come back in their time. Changed by
    MX-15: of the party what the schema before had, for a later step has columns of its
    own, and takes them away as it goes down. Changed by MX-17: of what sounds, too."""
    command.upgrade(alembic_config(), "0010")
    party_had, playing_had = (
        query_scalar(
            clean_db,
            "SELECT string_agg(column_name, ', ' ORDER BY ordinal_position) "  # noqa: S608
            f"FROM information_schema.columns WHERE table_name = '{table}'",
        )
        for table in ("parties", "playing")
    )
    command.upgrade(alembic_config(), "head")
    mine = party(clean_db)
    good(clean_db, mine, 9)

    async def begin(own: Own) -> None:
        await tell(own, mine, Started((await see(own, mine)).next[0].play))

    for _ in range(4):
        evening(clean_db, begin)
    shown = (
        "SELECT string_agg(concat(track_id, play, heard, place), ';' ORDER BY place) "
        "FROM turns"
    )
    sounds = f"SELECT ROW({playing_had})::text FROM playing"  # noqa: S608
    whole = f"SELECT ROW({party_had})::text FROM parties"  # noqa: S608
    was = [query_scalar(clean_db, each) for each in (shown, sounds, whole)]
    nths = "SELECT string_agg(coalesce(nth::text, '-'), ' ' ORDER BY place) FROM turns"
    assert query_scalar(clean_db, nths) == "- - - - - 1 2 3 4"
    command.downgrade(alembic_config(), "0010")
    assert [query_scalar(clean_db, each) for each in (shown, sounds, whole)] == was
    command.upgrade(alembic_config(), "head")
    assert [query_scalar(clean_db, each) for each in (shown, sounds, whole)] == was
    assert query_scalar(clean_db, nths) == "- - - - - 1 2 3 4"
    evening(clean_db, begin)
    assert query_scalar(clean_db, nths) == "- - - - 1 2 3 4 5"


def test_probe_MX_22_the_price(
    migrated_db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two hundred tracks and two hundred tempos, one after another; then every command
    of a queue whose tempos are all known. The bound is of a slow machine, and is for a
    median: two hundred come at once to a party one time, so there are five of them."""
    parties = {party(migrated_db): [str(uuid4()) for _ in range(200)] for _ in range(5)}
    execute(
        migrated_db,
        *(GOOD.format(each, one) for one, its in parties.items() for each in its),
    )
    mine, made = next(iter(parties.items()))
    spent: dict[str, list[float]] = {}

    async def run(own: Own) -> None:
        async def timed[T](what: str, do: Awaitable[T]) -> T:
            begun = time.perf_counter()
            result = await do
            spent.setdefault(what, []).append((time.perf_counter() - begun) * 1000)
            return result

        for one, its in parties.items():
            ids = [UUID(each) for each in its]
            await timed(
                "all enter",
                held_do(own, one, lambda held, i=ids: store.enter(held, i)),  # type: ignore[misc]
            )
        chance = Random(1)  # noqa: S311
        for number in range(100):
            await tell(own, mine, Started((await see(own, mine)).next[0].play))
            for each in made[2 * number : 2 * number + 2]:
                await timed("tuned", tuned(own, mine, (each, chance.uniform(90, 150))))
        for number in range(50):
            view = await see(own, mine)
            await timed("started", tell(own, mine, Started(view.next[0].play)))
            await timed("shuffle", tell(own, mine, Shuffle(number)))
        for each in made[:20]:
            gone = [UUID(each)]
            await timed(
                "leave",
                held_do(own, mine, lambda held, g=gone: store.leave(held, g)),  # type: ignore[misc]
            )

    evening(migrated_db, run)
    assert len(spent["all enter"]) == 5
    medians = {what: statistics.median(each) for what, each in spent.items()}
    with capsys.disabled():
        print("\n200 tracks, ms:", {w: round(m, 1) for w, m in medians.items()})
    assert max(medians.values()) < 250


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as found:
        yield found


def test_probe_MX_22_everything_at_once(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The rounds of MX-9, with grids that come meanwhile, some of tracks that go."""

    async def grids(own: Own, mine: str, made: list[str], chance: Random) -> None:
        for each in chance.choices(made, k=8):
            await measured(own, mine, each, chance.uniform(90, 150))

    async def run() -> None:
        async with pages(app(), 1) as (page,), stores(migrated_db, s3.url) as own:
            await sign_in(page)
            for number in range(12):
                path = await make(page)
                mine = path.rpartition("/")[2]
                made = await asyncio.to_thread(good, migrated_db, mine, 7)
                new = [
                    await asyncio.to_thread(track, migrated_db, None, mine)
                    for _ in range(3)
                ]
                shown, chance = Shown(), Random(number)  # noqa: S311
                async with asyncio.timeout(60):
                    await asyncio.gather(
                        _screen(own, mine, shown, chance),
                        _remote(own, mine, shown),
                        _owner(page, path, made[:3]),
                        *(_measured(own, mine, each) for each in new),
                        grids(own, mine, made + new, chance),
                        grids(own, mine, made, chance),
                    )
                for query in (ASTRAY, BEHIND):
                    found = await asyncio.to_thread(query_scalar, migrated_db, query)
                    assert found == 0
                there = f"SELECT count(*) FROM turns WHERE party_id = '{mine}'"  # noqa: S608
                assert await asyncio.to_thread(query_scalar, migrated_db, there) == 7
                assert (await page.delete(path)).status_code == 204

    asyncio.run(run())
