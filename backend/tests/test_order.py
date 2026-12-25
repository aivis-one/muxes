"""The order of the tracks, with no database: whatever is told in whatever order."""

from random import Random
from uuid import UUID, uuid4

import pytest

from app.queue.order import (
    Anew,
    Answer,
    Change,
    Enter,
    Failed,
    Finished,
    Leave,
    Playing,
    Shuffle,
    Skip,
    Started,
    State,
    Why,
    after,
)


def do(state: State, *changes: Change, seed: int = 1) -> State:
    for number, change in enumerate(changes):
        state, answer = after(state, change, seed + number)
        assert answer is Answer.DONE, change
    return state


def filled(count: int, seed: int = 1) -> State:
    return do(State(), *(Enter([uuid4()]) for _ in range(count)), seed=seed)


def tracks(state: State) -> list[UUID]:
    return [each.track for each in state.turns]


def go(state: State, at: int = 0, seed: int = 1) -> State:
    """The screen begins the turn ``at``."""
    return do(state, Started(state.turns[at].play), seed=seed)


def all_heard(count: int, seed: int = 1) -> State:
    state = filled(count, seed)
    for number in range(count):
        state = go(state, seed=seed + number)
    assert all(each.heard for each in state.turns)
    return state


class Watch:
    """What was heard, known without asking the order: the last time of each."""

    def __init__(self) -> None:
        self.good: set[UUID] = set()
        self.removed: set[UUID] = set()
        self.heard: dict[UUID, int] = {}
        self.last: UUID | None = None
        self.mixed = False
        self.time = 0

    def begun(self, track: UUID) -> None:
        self.time += 1
        self.heard[track] = self.time
        self.last = track

    def holds(self, state: State) -> None:
        """What is true of the queue at every moment."""
        found = tracks(state)
        assert len(found) == len(set(found))
        assert set(found) == self.good
        plays = [each.play for each in state.turns]
        if state.playing is not None:
            plays.append(state.playing.play)
            assert state.playing.there == (state.playing.track not in self.removed)
        assert len(plays) == len(set(plays))
        fresh = [each for each in found if each not in self.heard]
        assert found[: len(fresh)] == fresh  # each once, before any is heard again
        assert [each.track for each in state.turns if each.heard] == found[len(fresh) :]
        times = [self.heard[each] for each in found[len(fresh) :]]
        assert [t.track for t in sorted(state.turns, key=lambda t: t.nth or 0)][
            len(fresh) :
        ] == sorted(found[len(fresh) :], key=self.heard.__getitem__)
        if not self.mixed:
            assert times == sorted(times)  # the longest ago first
        if len(found) > 1:
            assert found[0] != self.last  # never twice running


def _change(state: State, chance: Random) -> Change:
    turn = chance.choice(state.turns) if state.turns else None
    any_play = turn.play if turn else uuid4()
    nearest = [each.play for each in state.turns[:2]] or [any_play]
    sounds = state.playing.play if state.playing else uuid4()
    every: list[Change] = [
        *[Started(nearest[0])] * 6,
        Started(nearest[-1]),
        Started(any_play),
        Finished(sounds),
        Failed(chance.choice([any_play, sounds]), chance.choice(list(Why))),
        Skip(chance.choice([sounds, any_play])),
        *[Shuffle(state.mix)] * 3,
        *[Enter([uuid4()])] * 2,
        Leave([turn.track] if turn else []),
        Leave([state.playing.track] if state.playing else []),
    ]
    if chance.random() < 0.02:
        return Anew()
    return chance.choice(every)


def _seen_shuffled(before: State, state: State) -> None:
    assert before.turns[0] == state.turns[0]
    assert before.playing == state.playing
    assert before.turns != state.turns
    if any(not each.heard for each in before.turns):
        old = [each for each in before.turns if each.heard]
        assert [each for each in state.turns if each.heard] == old


@pytest.mark.parametrize("size", [1, 2, 3, 4, 7, 20])
def test_probe_MX_9_the_order_holds_at_every_step(size: int) -> None:
    """Many evenings of ``size`` tracks and two hundred commands of chance each."""
    done = set()
    for seed in range(120):
        chance = Random(seed)  # noqa: S311
        watch, state = Watch(), filled(size, seed)
        watch.good = set(tracks(state))
        for _ in range(200):
            change = _change(state, chance)
            # as many tracks as the evening is of, more or less
            if isinstance(change, Enter) and len(state.turns) > size:
                continue
            before = state
            state, answer = after(before, change, chance.getrandbits(64))
            assert (state == before) or answer is Answer.DONE
            if answer is not Answer.DONE:
                continue
            done.add(type(change).__name__)
            match change:
                case Started(play):
                    (track,) = [t.track for t in before.turns if t.play == play]
                    watch.begun(track)
                case Failed():
                    assert len(watch.good - set(tracks(state))) <= 1
                    watch.good &= set(tracks(state))
                case Enter(new):
                    watch.good |= set(new)
                case Leave(gone):
                    watch.good -= set(gone)
                    watch.removed |= set(gone)
                case Shuffle():
                    _seen_shuffled(before, state)
                    watch.mixed |= all(each.heard for each in before.turns)
                case Anew():
                    watch = Watch()
                    watch.good = set(tracks(before))
                case _:
                    assert before.turns == state.turns
            watch.holds(state)
    every = {"Started", "Finished", "Failed", "Skip", "Enter", "Leave", "Anew"}
    # of two tracks, the most there are when size is one, there is nothing to mix
    assert done == (every if size == 1 else every | {"Shuffle"})


@pytest.mark.parametrize("size", [1, 2, 3, 4, 40])
def test_the_rounds_go_by_themselves(size: int) -> None:
    """Each once, then again in the same order, whatever number of rounds."""
    state, heard = filled(size), []
    for number in range(4 * size):
        state = go(state, seed=number)
        assert state.playing is not None
        heard.append(state.playing.track)
    first = heard[:size]
    assert len(set(first)) == size
    assert heard == first * 4


def test_what_was_not_taken_stays_the_nearest() -> None:
    state = filled(5)
    old = tracks(state)
    assert tracks(go(state, 1)) == [old[0], old[2], old[3], old[4], old[1]]
    assert tracks(go(state, 2)) == [old[0], old[1], old[3], old[4], old[2]]


def test_a_new_track_comes_among_those_not_heard() -> None:
    """Anywhere before the evening; while something sounds, behind the nearest; first
    of all when everything was heard."""
    new = uuid4()

    def where(state: State) -> set[int]:
        return {
            tracks(after(state, Enter([new]), seed)[0]).index(new)
            for seed in range(200)
        }

    begun = go(go(filled(5)))  # three are not heard, two are
    assert where(filled(3)) == {0, 1, 2, 3}
    assert where(begun) == {1, 2, 3}
    assert where(all_heard(3)) == {0}
    assert where(State()) == {0}


def test_a_shuffle_of_those_not_heard() -> None:
    """They alone move, and the nearest does not; every order comes."""
    state = go(go(filled(6)))
    old = tracks(state)
    orders = set()
    for seed in range(200):
        new = tracks(do(state, Shuffle(state.mix), seed=seed))
        assert (new[0], new[4:]) == (old[0], old[4:])
        orders.add(tuple(new[1:4]))
    assert len(orders) == 5  # all but the one there was
    one_left = go(go(filled(3)))
    assert after(one_left, Shuffle(0), 1) == (one_left, Answer.NOTHING_TO_MIX)


def test_a_shuffle_when_all_were_heard() -> None:
    """The second round: all but what sounds and the nearest."""
    state = all_heard(5)
    old = tracks(state)
    assert state.playing is not None
    assert old[-1] == state.playing.track
    orders = set()
    for seed in range(200):
        new = tracks(do(state, Shuffle(0), seed=seed))
        assert (new[0], new[-1]) == (old[0], old[-1])
        orders.add(tuple(new[1:4]))
    # three of the other four sound before one comes back: so the last but one of them
    # all is not the first now
    _, second, third, fourth, _ = old
    assert orders == {
        (second, fourth, third),
        (third, second, fourth),
        (third, fourth, second),
    }
    # What sounds is no more in the queue: the last there is moves as any other.
    gone = do(state, Leave([old[-1]]))
    ends = {tracks(do(gone, Shuffle(0), seed=s))[-1] for s in range(50)}
    assert len(ends) > 1


@pytest.mark.parametrize("size", [0, 1, 2, 3])
def test_a_shuffle_of_too_few(size: int) -> None:
    """Of three heard one sounds and one is the nearest."""
    state = all_heard(size)
    assert after(state, Shuffle(0), 1) == (state, Answer.NOTHING_TO_MIX)


def test_a_shuffle_pressed_at_another_queue() -> None:
    state = do(filled(9), Shuffle(0))
    assert state.mix == 1
    for old in (0, 2, -1):
        assert after(state, Shuffle(old), 5) == (state, Answer.PASSED)


def test_a_skip() -> None:
    state = go(filled(2))
    assert state.playing is not None
    play = state.playing.play
    asked = do(state, Skip(play))
    assert asked.playing == Playing(state.playing.track, play, skip=True)
    assert asked.turns == state.turns
    assert after(asked, Skip(play), 1) == (asked, Answer.PASSED)
    assert after(state, Skip(state.turns[0].play), 1) == (state, Answer.PASSED)
    begun = go(asked)
    assert begun.playing is not None
    assert not begun.playing.skip
    assert after(begun, Skip(play), 1) == (begun, Answer.PASSED)
    alone = do(state, Leave(tracks(state)))
    assert after(alone, Skip(play), 1) == (alone, Answer.NOTHING_NEXT)


def test_what_sounds_sounds_on_when_it_is_removed() -> None:
    state = go(filled(3))
    assert state.playing is not None
    left = do(state, Leave([state.playing.track]))
    assert left.playing == Playing(state.playing.track, state.playing.play, there=False)
    assert tracks(left) == tracks(state)[:2]
    assert do(left, Finished(state.playing.play)).playing is None


@pytest.mark.parametrize("why", list(Why))
def test_what_the_screen_cannot_play(why: Why) -> None:
    """A file goes for good, the next or the one that sounds; a link and a network
    come back, and nothing moves."""
    state = go(filled(4))
    assert state.playing is not None
    next_one, sounds = Failed(state.turns[0].play, why), Failed(state.playing.play, why)
    if why is not Why.FILE:
        for each in (next_one, sounds):
            assert after(state, each, 1) == (state, Answer.PASSED)
        return
    without = do(state, next_one)
    assert (without.turns, without.playing) == (state.turns[1:], state.playing)
    silent = do(state, sounds)
    assert (silent.turns, silent.playing) == (state.turns[:-1], None)


def test_a_party_held_once_more() -> None:
    state = do(go(go(filled(8))), Shuffle(0))
    new = do(state, Anew())
    assert new.playing is None
    assert set(tracks(new)) == set(tracks(state))
    assert tracks(new) != tracks(state)
    assert not any(each.heard for each in new.turns)
    assert not {t.play for t in new.turns} & {t.play for t in state.turns}
    assert new.mix == state.mix  # an old press is old still


def test_the_same_seed_is_the_same_order() -> None:
    state = filled(9)
    for change in (Shuffle(0), Anew(), Enter([uuid4()]), Started(state.turns[0].play)):
        assert after(state, change, 7) == after(state, change, 7)
        assert after(state, change, 7) != after(state, change, 8)
