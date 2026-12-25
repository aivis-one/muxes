"""Tracks in an order in which as many as may be are mixed on the beat into the next.

``chain`` is ``arrange`` of aivis-one/DJMUXES@822ef83: server/app.py, the same order
found by other means: who may follow whom is kept in the bits of numbers, or two hundred
tracks would take twice as long as all the rest of a command.

The order that is given stays unless another has more pairs that join, so a queue is
still while nothing new is known of it. Whoever wants another one shuffles it first.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.queue.tempo import Tempo, joins

CROWD = 5
"""A track that so many others can follow may wait: it is not left alone at the end."""
PATIENCE = 5
"""A track of no tempo gives way by so many places, to stand where no pair is parted."""


@dataclass(frozen=True)
class Limit:
    """Of tracks that have sounded. ``nths`` -- which in turn each was, the greater the
    later. None sounds again before ``others`` others have since; ``ahead`` -- how many
    others will, whatever the order here."""

    nths: Sequence[int]
    others: int
    ahead: int


class _Ready:
    """Which of the tracks may sound at this place. Once one may, it may later too."""

    def __init__(self, count: int, limit: Limit | None) -> None:
        self.mask = (1 << count) - 1
        self._waiting: dict[int, tuple[int, int]] = {}
        self._placed = 0
        if limit is None:
            return
        older = 0
        by_age = sorted(range(count), key=lambda i: limit.nths[i])
        for at, i in enumerate(by_age):
            # the later ones have sounded since; of the older ones, those placed before
            lacks = limit.others - limit.ahead - (count - 1 - at)
            if lacks > 0:
                self._waiting[i] = (older, lacks)
                self.mask ^= 1 << i
            older |= 1 << i

    def place(self, i: int) -> None:
        self._placed |= 1 << i
        for each, (older, lacks) in list(self._waiting.items()):
            if (older & self._placed).bit_count() >= lacks:
                del self._waiting[each]
                self.mask |= 1 << each


def chain(
    previous: float | None, tempos: Sequence[Tempo], limit: Limit | None = None
) -> list[int]:
    """The places of ``tempos`` in the order found, after a track left at ``previous``.

    The next one is of those that join; of these, and where none does, one that fewer
    than ``CROWD`` others can follow, the fewest first, so that a lone tempo is not left
    to the end. Of equals the first given: without that a shuffle would change
    nothing."""
    entered: dict[float, int] = {}
    for i, tempo in enumerate(tempos):
        if tempo.enter is not None:
            entered[tempo.enter] = entered.get(tempo.enter, 0) | 1 << i

    known: dict[float | None, int] = {}

    def following(leave: float | None) -> int:
        if leave not in known:
            some = (bits for enter, bits in entered.items() if joins(leave, enter))
            known[leave] = sum(some)
        return known[leave]

    after = [following(tempo.leave) & ~(1 << i) for i, tempo in enumerate(tempos)]
    may_enter = sum(entered.values())
    ready = _Ready(len(tempos), limit)
    left = (1 << len(tempos)) - 1
    order: list[int] = []
    while left:
        there = left & ready.mask or left
        some = there & following(previous) or there & may_enter or there
        pick, fewest = -1, CROWD + 1
        while some and fewest > 0:
            low = some & -some
            some ^= low
            i = low.bit_length() - 1
            partners = min((after[i] & left).bit_count(), CROWD)
            if partners < fewest:
                pick, fewest = i, partners
        left ^= 1 << pick
        ready.place(pick)
        order.append(pick)
        previous = tempos[pick].leave
    return order


def _with_unknown(
    previous: float | None, tempos: Sequence[Tempo], known: list[int]
) -> list[int]:
    """The chain of the known with the others put in: each where it was, or up to
    ``PATIENCE`` places from there, if a pair is parted there anyhow."""
    parted = set()
    leave = previous
    for at, i in enumerate(known):
        if not joins(leave, tempos[i].enter):
            parted.add(at)
        leave = tempos[i].leave
    parted.add(len(known))
    put: dict[int, list[int]] = {}
    chained = set(known)
    own = 0
    for i in range(len(tempos)):
        if i in chained:
            own += 1
            continue
        near = [at for at in parted if abs(at - own) <= PATIENCE]
        at = min(near, key=lambda at: (abs(at - own), at), default=own)
        parted.add(at)
        put.setdefault(at, []).append(i)
    order: list[int] = []
    for at in range(len(known) + 1):
        order += put.get(at, [])
        order += known[at : at + 1]
    return order


def arrange[T](
    previous: float | None,
    given: Sequence[T],
    tempo: Callable[[T], Tempo],
    limit: Limit | None = None,
) -> list[T]:
    """``given`` in the order of the most pairs that is found, or as it is."""
    tempos = [tempo(each) for each in given]
    known = [i for i, each in enumerate(tempos) if each.enter or each.leave]
    if known:
        of_known = None
        if limit is not None:
            nths = [limit.nths[i] for i in known]
            of_known = Limit(nths, limit.others, limit.ahead)
        found = chain(previous, [tempos[i] for i in known], of_known)
        order = _with_unknown(previous, tempos, [known[at] for at in found])
    else:
        order = list(range(len(given)))
    as_it_is = list(range(len(given)))
    if limit is not None:
        order, as_it_is = _settled(order, limit), _settled(as_it_is, limit)
    if _pairs(previous, tempos, order) <= _pairs(previous, tempos, as_it_is):
        order = as_it_is
    return [given[i] for i in order]


def _settled(order: list[int], limit: Limit) -> list[int]:
    """The same order, but for those that would come back too soon."""
    ready = _Ready(len(order), limit)
    left, found = list(order), []
    while left:
        i = next((each for each in left if ready.mask >> each & 1), left[0])
        left.remove(i)
        ready.place(i)
        found.append(i)
    return found


def _pairs(previous: float | None, tempos: Sequence[Tempo], order: list[int]) -> int:
    count = 0
    for i in order:
        count += joins(previous, tempos[i].enter)
        previous = tempos[i].leave
    return count
