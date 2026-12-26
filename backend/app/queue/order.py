"""The order of a party's tracks: a state and a command in, the new state out. No
database, no network, no clock; whatever is left to chance comes of ``seed``.

The thought of it is of aivis-one/DJMUXES@822ef83: server/app.py, ``Show``.

THE QUEUE is every good track of the party, each in it once. First those not heard
yet; after them those that were. A track that begins to sound goes to the end, and that
is all there is to going round: no round is counted, and none ends. So every track
sounds once before any sounds again, and none twice running while there is another.

THE ORDER is of chance, and then of tempo (``app/queue/arrange.py``): as many as may be
join the next on the beat. It is found when something is new -- a track came or went, a
tempo is known, the queue is shuffled -- and not when a track begins. The nearest stays
where it is while something sounds, for the screen has it. Of those heard none comes
back before more than half of the others have sounded since; ``nth`` tells which those
are, for the place of a track does not, once they were arranged.

A TRACK OF A GUEST the host said yes to is heard soon: it comes in third, or first when
nothing sounds, and after those the host said yes to before it. Till it sounds it stays,
with all that is before it, whatever is arranged or shuffled: it only comes nearer, and
that to be joined better, once its tempo is known. When it has sounded it is a track as
any other.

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
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from itertools import pairwise
from random import Random

from app.queue.arrange import Limit, arrange
from app.queue.tempo import UNKNOWN, Tempo, joins

SOON = 3
"""A track of a guest is heard within so many, those of guests before it not counted."""
SHUFFLES = 8
"""So many times an order that joins is looked for that is not the one there was."""

type Tempos = Mapping[uuid.UUID, Tempo]
"""Of the tracks of the queue and of what sounds; one that is not there is unknown."""


@dataclass(frozen=True)
class Turn:
    """``nth`` -- which in turn it was when it last sounded; none -- it did not yet.
    They grow with every track that begins, and may have gaps. ``asked`` -- of a guest's
    that has not sounded yet: which in turn the host said yes to it."""

    track: uuid.UUID
    play: uuid.UUID
    nth: int | None = None
    asked: int | None = None

    @property
    def heard(self) -> bool:
        return self.nth is not None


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
    """Tracks are found good, one or many at once."""

    tracks: Sequence[uuid.UUID]


@dataclass(frozen=True)
class Ask:
    """A track of a guest is found good; ``asked`` -- as of its turn."""

    track: uuid.UUID
    asked: int


@dataclass(frozen=True)
class Leave:
    """Tracks the party has no more."""

    tracks: Collection[uuid.UUID]


@dataclass(frozen=True)
class Anew:
    """The party is held once more: nothing was heard."""


@dataclass(frozen=True)
class Tuned:
    """The tempo of a track of the queue is known, or is another."""


Command = Started | Finished | Failed | Skip | Shuffle
"""What comes from outside."""
Change = Command | Enter | Ask | Leave | Anew | Tuned


class Answer(StrEnum):
    """What a command did. All but ``DONE`` changed nothing."""

    DONE = "done"
    PASSED = "passed"
    """Done before, of what is over, or of nothing there is."""
    NOTHING_NEXT = "nothing_next"
    NOTHING_TO_MIX = "nothing_to_mix"


def _new_play(chance: Random) -> uuid.UUID:
    return uuid.UUID(int=chance.getrandbits(128), version=4)


def _awaited(turns: Sequence[Turn]) -> int:
    """So many of the first turns there are to the last guest's that is awaited."""
    return max((at + 1 for at, each in enumerate(turns) if each.asked), default=0)


def _joined(state: State, tempos: Tempos, pinned: int | None = None) -> State:
    """The same turns in the order they join best. The first ``pinned`` stay: the
    nearest alone while something sounds, if nothing else is said, and in any case all
    to the last guest's that is awaited."""

    def tempo(turn: Turn) -> Tempo:
        return tempos.get(turn.track, UNKNOWN)

    turns = state.turns
    awaited = _awaited(turns)
    last = max(turns, key=lambda each: each.nth or 0, default=None)
    if state.playing is not None:
        last = next((t for t in turns if t.track == state.playing.track), None)
    if awaited and turns[0].heard and turns[0] is last:
        # what stood between it and the guest's went: it is not to sound twice running
        turns, awaited = (*turns[1:], turns[0]), awaited - 1
    if pinned is None:
        pinned = 1 if state.playing is not None else 0
    pinned = max(pinned, awaited)
    held, rest = list(turns[:pinned]), turns[pinned:]
    fresh = [each for each in rest if not each.heard]
    heard = [each for each in rest if each.heard]
    leave: float | None = None
    if held:
        leave = tempo(held[-1]).leave
    elif state.playing is not None:
        leave = tempos.get(state.playing.track, UNKNOWN).leave
    elif heard:
        leave = tempo(max(heard, key=lambda each: each.nth or 0)).leave
    fresh = arrange(leave, fresh, tempo)
    if fresh:
        leave = tempo(fresh[-1]).leave
    heard = arrange(leave, heard, tempo, _limit(turns, heard))
    return replace(state, turns=(*held, *fresh, *heard))


def _limit(turns: Sequence[Turn], heard: Sequence[Turn]) -> Limit:
    """For ``heard``, some of ``turns``: each of the others will sound before them, or
    has since."""
    others = (len(turns) - 1) // 2 + 1 if len(turns) > 1 else 0
    ahead = len(turns) - len(heard)
    return Limit([each.nth or 0 for each in heard], others, ahead)


def _nearer(state: State, tempos: Tempos) -> State:
    """Each guest's that is awaited, in turn, where it joins best of the places from the
    one before it to its own; of equals the nearest. One whose tempo is not known has no
    better place than its own."""

    def tempo(turn: Turn | None) -> Tempo:
        return UNKNOWN if turn is None else tempos.get(turn.track, UNKNOWN)

    turns = list(state.turns)
    first = 1 if state.playing is not None else 0
    for turn in [each for each in turns if each.asked]:
        own = turns.index(turn)
        mine = tempo(turn)
        if own > first and (mine.enter or mine.leave):
            del turns[own]

            def pairs(at: int, turn: Turn = turn) -> int:
                there = [*turns[max(at - 1, 0) : at], turn, *turns[at : at + 1]]
                gained = sum(
                    joins(tempo(one).leave, tempo(two).enter)
                    for one, two in pairwise(there)
                )
                parted = [*turns[max(at - 1, 0) : at], *turns[at : at + 1]]
                lost = len(parted) == 2 and joins(
                    tempo(parted[0]).leave, tempo(parted[1]).enter
                )
                return gained - lost

            own = max(range(first, own + 1), key=pairs)
            turns.insert(own, turn)
        first = max(first, own + 1)
    return replace(state, turns=tuple(turns))


def _started(state: State, play: uuid.UUID, chance: Random) -> State | Answer:
    turn = next((each for each in state.turns if each.play == play), None)
    if turn is None:
        return Answer.PASSED
    rest = tuple(each for each in state.turns if each is not turn)
    nth = 1 + max((each.nth or 0 for each in state.turns), default=0)
    again = Turn(track=turn.track, play=_new_play(chance), nth=nth)
    playing = Playing(track=turn.track, play=play)
    return replace(state, turns=(*rest, again), playing=playing)


def _failed(state: State, given: Failed, tempos: Tempos) -> State | Answer:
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
    return _joined(replace(state, turns=turns, playing=playing), tempos)


def _skip(state: State, play: uuid.UUID) -> State | Answer:
    playing = state.playing
    if playing is None or playing.play != play or playing.skip:
        return Answer.PASSED
    if not state.turns:
        return Answer.NOTHING_NEXT
    return replace(state, playing=replace(playing, skip=True))


def _shuffle(state: State, mix: int, tempos: Tempos, chance: Random) -> State | Answer:
    """What was not heard yet; when all was, all. The nearest stays, for the screen
    has it, and all to the last guest's that is awaited. Of those heard so does the
    last, which sounds or did just now: it is not to come again at once.

    The order is another one for certain, for somebody pressed a button: of a few tracks
    the one that joins best is the only one. So first another that joins and keeps those
    heard apart, then one that keeps them apart, then any."""
    if mix != state.mix:
        return Answer.PASSED
    turns, playing = state.turns, state.playing
    awaited = _awaited(turns)
    first, end = max(1, awaited), len(turns)
    fresh = sum(not each.heard for each in turns[awaited:])
    if fresh:
        end = awaited + fresh
    elif turns and (playing is None or playing.track == turns[-1].track):
        end -= 1
    old = list(turns[first:end])
    if len(old) < 2:
        return Answer.NOTHING_TO_MIX

    def tempo(turn: Turn) -> Tempo:
        return tempos.get(turn.track, UNKNOWN)

    def again(given: list[Turn], of: Callable[[Turn], Tempo]) -> list[Turn]:
        limit = None if fresh else _limit(turns, given)
        return arrange(tempo(turns[first - 1]).leave, given, of, limit)

    tries = [chance.sample(old, len(old)) for _ in range(SHUFFLES)]
    new = next(
        (
            found
            for of in (tempo, lambda _: UNKNOWN)
            for each in tries
            if (found := again(each, of)) != old
        ),
        None,
    )
    if new is None:
        new = next((each for each in tries if each != old), [*old[1:], old[0]])
    return replace(state, turns=(*turns[:first], *new, *turns[end:]), mix=state.mix + 1)


def _enter(
    state: State, tracks: Sequence[uuid.UUID], tempos: Tempos, chance: Random
) -> State | Answer:
    """Among those not heard; while something sounds, not before the nearest of them,
    which the screen has, nor before a guest's that is awaited."""
    there = {each.track for each in state.turns}
    new = [each for each in dict.fromkeys(tracks) if each not in there]
    if not new:
        return Answer.PASSED
    awaited = _awaited(state.turns)
    first, rest = state.turns[:awaited], state.turns[awaited:]
    fresh = [each for each in rest if not each.heard]
    pinned = 1 if fresh and state.playing is not None and not first else 0
    for track in new:
        at = chance.randint(pinned, len(fresh))
        fresh.insert(at, Turn(track=track, play=_new_play(chance)))
    heard = [each for each in rest if each.heard]
    return _joined(replace(state, turns=(*first, *fresh, *heard)), tempos, pinned)


def _ask(state: State, given: Ask, tempos: Tempos, chance: Random) -> State | Answer:
    """The nearest stays while something sounds, heard before or not: the screen has
    it. But not when it is what sounds, alone at the party."""
    turns, playing = state.turns, state.playing
    if any(each.track == given.track for each in turns):
        return Answer.PASSED
    alone = playing is None or turns[:1] == () or turns[0].track == playing.track
    first = 0 if alone else 1
    before = [
        at for at, each in enumerate(turns) if (each.asked or given.asked) < given.asked
    ]
    after = [at for at, each in enumerate(turns) if (each.asked or 0) > given.asked]
    if before:
        at = max(first, before[-1] + 1)
    else:
        soon = 0 if alone else SOON - 1
        at = max(first, min(len(turns), soon, *after))
    new = Turn(track=given.track, play=_new_play(chance), asked=given.asked)
    return _joined(replace(state, turns=(*turns[:at], new, *turns[at:])), tempos)


def _leave(state: State, tracks: Collection[uuid.UUID], tempos: Tempos) -> State:
    """What sounds sounds on: the screen has the file."""
    playing = state.playing
    if playing is not None and playing.track in tracks:
        playing = replace(playing, there=False)
    turns = tuple(each for each in state.turns if each.track not in tracks)
    if turns == state.turns:
        return replace(state, playing=playing)
    return _joined(replace(state, turns=turns, playing=playing), tempos)


def _anew(state: State, tempos: Tempos, chance: Random) -> State:
    """New numbers too: a screen left on since that evening names the old ones."""
    turns = tuple(
        Turn(track=each.track, play=_new_play(chance))
        for each in chance.sample(state.turns, len(state.turns))
    )
    return _joined(replace(state, turns=turns, playing=None), tempos)


def _next(
    state: State, change: Change, tempos: Tempos, chance: Random
) -> State | Answer:
    match change:
        case Started(play):
            return _started(state, play, chance)
        case Finished(play):
            if state.playing is None or state.playing.play != play:
                return Answer.PASSED
            return replace(state, playing=None)
        case Failed():
            return _failed(state, change, tempos)
        case Skip(play):
            return _skip(state, play)
        case Shuffle(mix):
            return _shuffle(state, mix, tempos, chance)
        case Enter(tracks):
            return _enter(state, tracks, tempos, chance)
        case Ask():
            return _ask(state, change, tempos, chance)
        case Leave(tracks):
            return _leave(state, tracks, tempos)
        case Anew():
            return _anew(state, tempos, chance)
        case Tuned():
            found = _joined(_nearer(state, tempos), tempos)
            return Answer.PASSED if found == state else found


ARRANGES = Failed | Shuffle | Enter | Ask | Leave | Anew | Tuned
"""What needs the tempos. The rest leaves the order as it is."""


def after(
    state: State, change: Change, seed: int, tempos: Tempos | None = None
) -> tuple[State, Answer]:
    """The state after ``change``: the same one, unless the answer is ``DONE``."""
    found = _next(state, change, tempos or {}, Random(seed))  # noqa: S311 -- an order, not a secret
    return (state, found) if isinstance(found, Answer) else (found, Answer.DONE)
