"""The order of a party's tracks: a state and a command in, the new state out. No
database, no network, no clock; whatever is left to chance comes of ``seed``.

The thought of it is of aivis-one/DJMUXES@822ef83: server/app.py, ``Show``.

THE QUEUE is every good track of the party, each in it once. First those not heard
yet, in an order of chance; after them those that were, the longest ago first. A
track that begins to sound goes to the end, and that is all there is to going round:
no round is counted, and none ends. So every track sounds once before any sounds
again, and none twice running while there is another.

A TURN is a place in the queue and has a number of its own, ``play``: the screen says
by it what it plays. The number is of one playing: once the track sounds, its place
has a new one. So whatever is said twice, or late, names a number that is no more,
and changes nothing. Every place has one, not the nearest alone: a screen without a
network plays what it was given, wherever the place is by then.

NOT TO BE TOLD FROM THE REAL THING: a ``Started`` that was never heard of and comes
after that of a later track. Whoever brings the words of a screen brings them in
their order.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass, replace
from enum import StrEnum
from random import Random


@dataclass(frozen=True)
class Turn:
    track: uuid.UUID
    play: uuid.UUID
    heard: bool


@dataclass(frozen=True)
class Playing:
    """What sounds. ``skip`` -- the screen is asked to leave it; ``there`` -- the party
    still has the track."""

    track: uuid.UUID
    play: uuid.UUID
    skip: bool = False
    there: bool = True


@dataclass(frozen=True)
class State:
    turns: tuple[Turn, ...] = ()
    playing: Playing | None = None
    mix: int = 0
    """How many times the queue was shuffled."""


class Why(StrEnum):
    """Why the screen does not play a track: the file, for good; the rest passes."""

    FILE = "file"
    LINK = "link"
    NETWORK = "network"


@dataclass(frozen=True)
class Started:
    """The screen has begun to go over to it."""

    play: uuid.UUID


@dataclass(frozen=True)
class Finished:
    """It came to its end, and nothing came after it."""

    play: uuid.UUID


@dataclass(frozen=True)
class Failed:
    play: uuid.UUID
    why: Why


@dataclass(frozen=True)
class Skip:
    play: uuid.UUID


@dataclass(frozen=True)
class Shuffle:
    """``mix`` -- that of the state it was pressed at."""

    mix: int


@dataclass(frozen=True)
class Enter:
    """A track is found good."""

    track: uuid.UUID


@dataclass(frozen=True)
class Leave:
    """Tracks the party has no more."""

    tracks: Collection[uuid.UUID]


@dataclass(frozen=True)
class Anew:
    """The party is held once more: nothing was heard."""


Command = Started | Finished | Failed | Skip | Shuffle
"""What comes from outside."""
Change = Command | Enter | Leave | Anew


class Answer(StrEnum):
    """What a command did. All but ``DONE`` changed nothing."""

    DONE = "done"
    PASSED = "passed"
    """Done before, of what is over, or of nothing there is."""
    NOTHING_NEXT = "nothing_next"
    NOTHING_TO_MIX = "nothing_to_mix"


def _new_play(chance: Random) -> uuid.UUID:
    return uuid.UUID(int=chance.getrandbits(128), version=4)


def _started(state: State, play: uuid.UUID, chance: Random) -> State | Answer:
    turn = next((each for each in state.turns if each.play == play), None)
    if turn is None:
        return Answer.PASSED
    rest = tuple(each for each in state.turns if each is not turn)
    again = Turn(track=turn.track, play=_new_play(chance), heard=True)
    playing = Playing(track=turn.track, play=play)
    return replace(state, turns=(*rest, again), playing=playing)


def _failed(state: State, given: Failed) -> State | Answer:
    if given.why is not Why.FILE:
        return Answer.PASSED
    playing = state.playing
    if playing is not None and playing.play == given.play:
        bad, playing = playing.track, None
    else:
        named = [each.track for each in state.turns if each.play == given.play]
        if not named:
            return Answer.PASSED
        (bad,) = named
    turns = tuple(each for each in state.turns if each.track != bad)
    return replace(state, turns=turns, playing=playing)


def _skip(state: State, play: uuid.UUID) -> State | Answer:
    playing = state.playing
    if playing is None or playing.play != play or playing.skip:
        return Answer.PASSED
    if not state.turns:
        return Answer.NOTHING_NEXT
    return replace(state, playing=replace(playing, skip=True))


def _shuffle(state: State, mix: int, chance: Random) -> State | Answer:
    """What was not heard yet; when all was, all. The nearest stays, for the screen
    has it. Of those heard so does the last, which sounds or did just now: it is not
    to come again at once. The order is another one for certain: of two tracks,
    chance alone leaves every second pair as it was."""
    if mix != state.mix:
        return Answer.PASSED
    turns, playing = state.turns, state.playing
    end = len(turns)
    if fresh := sum(not each.heard for each in turns):
        end = fresh
    elif turns and (playing is None or playing.track == turns[-1].track):
        end -= 1
    old = list(turns[1:end])
    if len(old) < 2:
        return Answer.NOTHING_TO_MIX
    new = chance.sample(old, len(old))
    if new == old:
        new = [*old[1:], old[0]]
    return replace(state, turns=(*turns[:1], *new, *turns[end:]), mix=state.mix + 1)


def _enter(state: State, track: uuid.UUID, chance: Random) -> State | Answer:
    """Anywhere among those not heard; while something sounds, not before the
    nearest of them, which the screen has."""
    if any(each.track == track for each in state.turns):
        return Answer.PASSED
    fresh = sum(not each.heard for each in state.turns)
    first = 1 if fresh and state.playing is not None else 0
    at = chance.randint(first, fresh)
    new = Turn(track=track, play=_new_play(chance), heard=False)
    return replace(state, turns=(*state.turns[:at], new, *state.turns[at:]))


def _leave(state: State, tracks: Collection[uuid.UUID]) -> State:
    """What sounds sounds on: the screen has the file."""
    playing = state.playing
    if playing is not None and playing.track in tracks:
        playing = replace(playing, there=False)
    turns = tuple(each for each in state.turns if each.track not in tracks)
    return replace(state, turns=turns, playing=playing)


def _anew(state: State, chance: Random) -> State:
    """New numbers too: a screen left on since that evening names the old ones."""
    turns = tuple(
        Turn(track=each.track, play=_new_play(chance), heard=False)
        for each in chance.sample(state.turns, len(state.turns))
    )
    return replace(state, turns=turns, playing=None)


def _next(state: State, change: Change, chance: Random) -> State | Answer:
    match change:
        case Started(play):
            return _started(state, play, chance)
        case Finished(play):
            if state.playing is None or state.playing.play != play:
                return Answer.PASSED
            return replace(state, playing=None)
        case Failed():
            return _failed(state, change)
        case Skip(play):
            return _skip(state, play)
        case Shuffle(mix):
            return _shuffle(state, mix, chance)
        case Enter(track):
            return _enter(state, track, chance)
        case Leave(tracks):
            return _leave(state, tracks)
        case Anew():
            return _anew(state, chance)


def after(state: State, change: Change, seed: int) -> tuple[State, Answer]:
    """The state after ``change``: the same one, unless the answer is ``DONE``."""
    found = _next(state, change, Random(seed))  # noqa: S311 -- an order, not a secret
    return (state, found) if isinstance(found, Answer) else (found, Answer.DONE)
