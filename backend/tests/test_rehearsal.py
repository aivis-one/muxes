"""The press of a rehearsal on its way: how long it waits, and that it is one."""

from uuid import UUID, uuid4

import pytest

from app.remote.rehearsal import KEPT_S, SCENE_S, WAITS_S, Rehearsals, Stage

PARTY, OTHER, PRESS = UUID(int=1), UUID(int=2), UUID(int=3)


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def taken(made: Rehearsals, party: UUID) -> UUID | None:
    press = made.take(party)
    return None if press is None else press.id


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def made(clock: Clock) -> Rehearsals:
    return Rehearsals(clock)


def test_a_press_is_taken_once(made: Rehearsals) -> None:
    assert (made.take(PARTY), made.stage(PARTY)) == (None, None)
    assert made.press(PARTY, PRESS) is True
    assert made.stage(PARTY) is Stage.WAITING
    assert made.take(OTHER) is None
    assert [taken(made, PARTY) for _ in range(3)] == [PRESS, None, None]
    assert (made.stage(PARTY), made.stage(OTHER)) == (Stage.ON, None)


def test_ten_presses_are_one_scene(made: Rehearsals, clock: Clock) -> None:
    """The same or others, before it is taken and while the scene is on."""
    assert made.press(PARTY, PRESS)
    assert not any(made.press(PARTY, each) for each in (PRESS, uuid4(), uuid4()))
    assert taken(made, PARTY) == PRESS
    clock.now += SCENE_S - 1
    assert not any(made.press(PARTY, each) for each in (PRESS, uuid4()))
    assert made.take(PARTY) is None
    assert made.press(OTHER, uuid4())  # another party has a scene of its own
    clock.now += 1
    assert made.stage(PARTY) is Stage.OVER
    assert not made.press(PARTY, PRESS)  # late, and still the same press
    assert made.press(PARTY, uuid4())


def test_one_that_was_not_taken_is_lost(made: Rehearsals, clock: Clock) -> None:
    """A screen that comes back later does not play it; a new press is a new one."""
    made.press(PARTY, PRESS)
    clock.now += WAITS_S - 0.1
    assert made.stage(PARTY) is Stage.WAITING
    clock.now += 0.1
    assert made.stage(PARTY) is Stage.LOST
    assert made.take(PARTY) is None
    assert not made.press(PARTY, PRESS)
    assert made.press(PARTY, other := uuid4())
    assert taken(made, PARTY) == other


def test_nothing_is_kept_for_ever(made: Rehearsals, clock: Clock) -> None:
    for _ in range(50):
        made.press(uuid4(), uuid4())
    clock.now += KEPT_S
    assert made.stage(PARTY) is None
    assert made._presses == {}
