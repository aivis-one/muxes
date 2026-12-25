"""Which two tracks are mixed on the beat, as far as their tempos tell. No database.

THE SAME RULE is the screen's, which does the mixing: the two hold to one table of
pairs, ``tests/tempo_pairs.json``. Of a pair that joins here the screen may still make a
plain fade, for it asks more: a border of a phrase at the right second of each track.

The rule is of aivis-one/DJMUXES@822ef83: server/app.py, ``tempo_of`` and ``joins``.
"""

import math
from dataclasses import dataclass

TOLERANCE = 0.06
"""So far apart, and no further, a track is brought to the tempo of the other."""
_ROUNDING = 1e-9
"""106 over 100 is a little more than 1.06 to a machine."""
SLOWEST, FASTEST = 20.0, 400.0
"""Beats a minute; past these it is no tempo but a grid gone wrong."""


@dataclass(frozen=True)
class Tempo:
    """In beats a minute: at which a track is entered, and at which it is left; two of
    a track that changes on its way. ``None`` -- not known, or not to be mixed."""

    enter: float | None = None
    leave: float | None = None


UNKNOWN = Tempo()


def _good(bpm: object) -> float | None:
    if isinstance(bpm, bool) or not isinstance(bpm, int | float):
        return None
    return float(bpm) if SLOWEST <= bpm <= FASTEST else None


def tempo_of(grid: object, *, exact: bool) -> Tempo:
    """Of the grid of a track as ``worker`` keeps it. ``exact`` -- the screen finds a
    second of the file where the grid has it; without that nothing is on the beat."""
    if not exact or not isinstance(grid, dict):
        return UNKNOWN

    def side(name: str, borders: str) -> float | None:
        own = grid.get(name) or grid
        if not isinstance(own, dict) or not own.get(borders):
            return None
        return _good(own.get("bpm"))

    return Tempo(enter=side("entry", "inBorders"), leave=side("exit", "outBorders"))


def joins(leave: float | None, enter: float | None) -> bool:
    """Whether a track left at one tempo is mixed on the beat into one entered at the
    other. Half of a tempo and twice it are the same."""
    if leave is None or enter is None:
        return False
    ratio = leave / enter
    while ratio > 1.41:
        ratio /= 2
    while ratio < 0.71:
        ratio *= 2
    return math.fabs(ratio - 1) <= TOLERANCE + _ROUNDING
