# From aivis-one/DJMUXES@822ef83: server/grid.py (from ``band`` to ``judge``)
"""The grid of a track by its sound and by the beats the model heard: the fields the
player of the show reads to mix on the beat (``GRID_FIELDS`` of its ``logic.js``).

The formulas and the thresholds are the show's, one for one: a number that differs from
its own is a defect. A grid that is not sure has no tempo and says why (``reasons``):
the track keeps the plain fade. A steady track has its fields at the top; an uneven one
may have ``entry`` and ``exit``, the grids of the stretch it is entered on and of the
one it is left on.

Whoever changes what is measured raises ``VERSION``: every track is measured anew."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from app.grid.beats import RATE, Floats, Singles

type Counts = NDArray[np.int64]
type Fields = dict[str, object]

VERSION = 1
"""Of the way a grid is measured, and the model with it."""

ENVELOPE_STEP = 44  # samples a point of the kick envelope, about 2 ms
BASS_HZ = 150.0  # under it is the low band of the phrases
DRUM_HZ = (110.0, 300.0)  # where the drum is judged: lower, the bass line answers

MIN_BEATS = 64
MAX_ERROR = 0.030  # s, the 95th percentile of the beats against the line through them
ON_LINE = 0.070  # s, a beat farther off is not used for the line
MIN_VOTE = 0.5  # share of the downbeats that agree on the first beat of a bar
MIN_KICK_RATIO = 1.3  # how much more the drum rises on the beat than between two
PIECE_BEATS = 64
OVERLAP_BEATS = 32
LEAD_BEATS = 8  # ahead of an exit the track is still at its usual loudness
ENTRY_BY = 60.0  # s, a stretch to enter on starts no later
EXIT_WINDOW = (45.0, 130.0)  # s, where a track is left
EXIT_NEAR = 100.0


def _size(samples: Singles) -> int:
    return 1 << int(np.ceil(np.log2(len(samples) + 1)))


def band(
    samples: Singles, low: float | None = None, high: float | None = None
) -> Floats:
    """A soft filter that moves nothing in time."""
    size = _size(samples)
    spectrum = np.fft.rfft(samples, size)
    freq = np.fft.rfftfreq(size, 1 / RATE)
    if low:
        spectrum *= np.exp(-((freq / low) ** 4))
    if high:
        spectrum *= 1 - np.exp(-((freq / high) ** 4))
    return np.fft.irfft(spectrum, size)[: len(samples)].astype(np.float64)


def kick_rises(samples: Singles) -> Floats:
    """How fast the drum grows louder, a value per ``ENVELOPE_STEP`` samples."""
    size = _size(samples)
    spectrum = np.fft.fft(samples, size)
    freq = np.fft.fftfreq(size, 1 / RATE)
    # Of the positive frequencies alone the magnitude is the envelope, with no ripple.
    low, high = DRUM_HZ
    spectrum *= (
        np.where(freq > 0, 2.0, 0.0)
        * np.exp(-((freq / high) ** 4))
        * (1 - np.exp(-((freq / low) ** 8)))
    )
    envelope = np.abs(np.fft.ifft(spectrum))[: len(samples)]
    usable = len(envelope) // ENVELOPE_STEP * ENVELOPE_STEP
    means = envelope[:usable].reshape(-1, ENVELOPE_STEP).mean(axis=1)
    return np.maximum(0.0, np.diff(means, prepend=means[:1])).astype(np.float64)


def _rise_at(rises: Floats, times: Floats) -> Floats:
    return np.interp(times, np.arange(len(rises)) * ENVELOPE_STEP / RATE, rises)


def _times(
    t0: float, interval: float, end: float, shift: float = 0.0, start: float = 0.0
) -> Floats:
    first = t0 + shift
    first -= np.floor((first - start) / interval) * interval
    return np.arange(first, end, interval)


def _end(rises: Floats, end: float | None) -> float:
    return end or len(rises) * ENVELOPE_STEP / RATE


def _kick_ratio(
    rises: Floats, t0: float, interval: float, start: float, end: float | None
) -> float:
    """Above 1 the grid sits on the drum."""
    near = np.arange(-0.03, 0.031, 0.002)

    def strength(shift: float) -> float:
        times = _times(t0, interval, _end(rises, end), shift, start)
        return float(_rise_at(rises, times[:, None] + near).max(axis=1).mean())

    return strength(0.0) / max(strength(interval / 2), 1e-12)


def fit_line(beats: Floats) -> tuple[float, float, Counts]:
    """The line ``t0 + n * interval`` through the beats, and ``n`` of each. A beat the
    model missed leaves a gap in ``n``; one between two beats is left out."""
    # The model answers in steps of 20 ms: the period is looked for round the usual gap,
    # the one whose phase the most beats agree on.
    usual = float(np.median(np.diff(beats)))
    periods = usual * np.arange(0.95, 1.05, 0.0001)
    agreement = np.array([np.exp(2j * np.pi * beats / p).sum() for p in periods])
    best = int(np.argmax(np.abs(agreement)))
    interval = float(periods[best])
    t0 = float(np.angle(agreement[best]) / (2 * np.pi)) * interval
    for width in (0.12, ON_LINE, ON_LINE):
        index = np.round((beats - t0) / interval)
        used = np.abs(beats - t0 - index * interval) <= width
        if used.sum() < 2:
            break
        slope, base = np.polyfit(index[used], beats[used], 1)
        interval, t0 = float(slope), float(base)
    return t0, interval, np.round((beats - t0) / interval).astype(np.int64)


def _refine(
    rises: Floats, t0: float, interval: float, start: float, end: float | None
) -> float:
    """The line, moved by up to 50 ms to where the drum rises the most."""
    shifts = np.arange(-0.05, 0.0501, 0.001)
    scores = [
        _rise_at(rises, _times(t0, interval, _end(rises, end), shift, start)).sum()
        for shift in shifts
    ]
    return t0 + float(shifts[int(np.argmax(scores))])


def _vote(downbeats: Floats, t0: float, interval: float) -> tuple[int, float]:
    """Which of four beats the first is, and the share of the votes for it."""
    index = np.round((downbeats - t0) / interval)
    on_line = np.abs(downbeats - t0 - index * interval) <= ON_LINE
    kept = index[on_line].astype(np.int64)
    if not len(kept):
        return 0, 0.0
    votes = np.bincount(kept % 4, minlength=4)
    # A downbeat off the grid is a vote against every phase.
    return int(votes.argmax()), float(votes.max() / len(downbeats))


def _bars(samples: Singles, start: float, bar: float) -> Floats:
    """How loud the low, the middle and the high sounds of each whole bar are."""
    bands = (
        band(samples, low=BASS_HZ),
        band(samples, low=4000, high=BASS_HZ),
        band(samples, high=4000),
    )
    edges = (np.arange(start, len(samples) / RATE, bar) * RATE).astype(np.int64)
    return np.array(
        [
            [10 * np.log10(np.mean(each[i:j] ** 2) + 1e-7) for each in bands]
            for i, j in pairwise(edges.tolist())
        ]
    )


def _phrase(bars: Floats) -> tuple[int, int]:
    """The bars of a phrase, 4 or 8, and the bar of the first border: where the sound
    changes the most."""
    change = np.zeros(len(bars))
    for i in range(1, len(bars)):
        after, before = bars[i : i + 4], bars[max(0, i - 4) : i]
        change[i] = np.abs(after.mean(axis=0) - before.mean(axis=0)).sum()

    def best(length: int) -> tuple[int, float]:
        scores = [
            float(change[k::length].mean()) if len(change[k::length]) else 0.0
            for k in range(length)
        ]
        return int(np.argmax(scores)), max(scores)

    (four, four_score), (eight, eight_score) = best(4), best(8)
    # The longer only when it catches clearly bigger changes.
    return (8, eight) if eight_score > four_score * 1.15 else (4, four)


@dataclass(frozen=True)
class Line:
    """One line through the beats, and what speaks for and against it."""

    t0: float
    interval: float
    phase: int
    reasons: list[str]
    measures: Fields
    confidence: float
    error_ms: float


def _measure(
    beats: Floats,
    downbeats: Floats,
    rises: Floats,
    start: float = 0.0,
    end: float | None = None,
) -> Line:
    t0, interval, index = fit_line(beats)
    offset = np.abs(beats - t0 - index * interval)
    error = float(np.percentile(offset, 95))
    on_line = float(np.mean(offset <= MAX_ERROR))
    t0 = _refine(rises, t0, interval, start, end)
    ratio = _kick_ratio(rises, t0, interval, start, end)
    phase, share = _vote(downbeats, t0, interval)
    reasons = []
    if error > MAX_ERROR:
        reasons.append(
            f"beats leave one steady tempo: 95th percentile {error * 1000:.0f} ms"
        )
    if ratio < MIN_KICK_RATIO:
        reasons.append(f"kicks do not mark the beat: {ratio:.2f} against the half beat")
    if share < MIN_VOTE:
        reasons.append(f"first beat of the bar unsure: {share:.0%} of the votes")
    measures: Fields = {
        "tempo": 60 / interval,
        "errorMs": error * 1000,
        "onLine": on_line,
        "kickRatio": ratio,
        "vote": share,
        "beats": len(beats),
    }
    sure = round(min(on_line, share), 3)
    return Line(t0, interval, phase, reasons, measures, sure, error * 1000)


@dataclass(frozen=True)
class Grid:
    """The fields of a line for a part of the track, as numbers."""

    first: float
    beat: float
    downbeat: float
    phrases: float
    phrase: float

    def fields(self) -> Fields:
        return {
            "bpm": round(60 / self.beat, 3),
            "firstBeat": round(self.first, 4),
            "beatInterval": round(self.beat, 6),
            "downbeat": round(self.downbeat, 4),
            "barInterval": round(4 * self.beat, 6),
            "phraseAnchor": self.phrases,
            "phraseInterval": self.phrase,
        }


def _grid(
    samples: Singles, line: Line, start: float = 0.0, end: float | None = None
) -> Grid:
    interval = line.interval
    from_ = start + 2 * interval
    first = float(_times(line.t0, interval, from_, start=start)[0])
    at = round((first - line.t0) / interval)
    downbeat = first + (line.phase - at) % 4 * interval
    bar = 4 * interval
    stop = len(samples) if end is None else int(end * RATE)
    length, border = _phrase(_bars(samples[:stop], downbeat, bar))
    anchor, phrase = round(downbeat + border * bar, 4), round(length * bar, 6)
    return Grid(first, interval, downbeat, anchor, phrase)


@dataclass(frozen=True)
class Sounds:
    """The whole track, and it under the drum and the bass."""

    all: Singles
    low: Floats
    loud_low: float = field(init=False)
    loud: float = field(init=False)

    def __post_init__(self) -> None:
        for name, part, step in (("loud_low", self.low, 8), ("loud", self.all, 4)):
            seconds = len(part) / RATE
            powers = [power(part, t, 4) for t in np.arange(10, seconds - 10, step)]
            usual = float(np.median(powers or [power(part, 0, seconds)]))
            object.__setattr__(self, name, usual)


def power(part: Singles | Floats, at: float, span: float) -> float:
    cut = part[int(at * RATE) : int((at + span) * RATE)]
    return float(np.mean(np.square(cut, dtype=np.float64))) if len(cut) else 0.0


def _mixable(
    sounds: Sounds,
    grid: Grid,
    start: float = 0.0,
    end: float | None = None,
    before: int = 0,
) -> list[float]:
    """The borders of phrases between ``start`` and ``end`` where ``OVERLAP_BEATS`` can
    be mixed: the drum sounds in both halves, and nothing drops away from ``before``
    beats ahead. If none is so loud, the drum alone."""
    beat = round(grid.beat, 6)
    length = OVERLAP_BEATS * beat
    seconds = len(sounds.all) / RATE
    end = seconds if end is None else min(end, seconds)
    first = np.ceil((start - grid.phrases - ON_LINE) / grid.phrase)
    every = grid.phrases + np.arange(first, 1000) * grid.phrase
    borders = [float(b) for b in every[(every >= 0) & (every + length <= end)]]
    low = sounds.low
    full = [
        b
        for b in borders
        if min(power(low, b, length / 2), power(low, b + length / 2, length / 2))
        > 0.36 * sounds.loud_low
    ]
    steady = [
        b
        for b in full
        if all(
            power(sounds.all, t, 4) > 0.5 * sounds.loud  # 3 dB
            for t in np.arange(max(0.0, b - before * beat), b + length - 3.9, 4)
        )
    ]
    return [round(b, 4) for b in steady or full]


def _is_straight(beats: Floats) -> bool:
    t0, interval, index = fit_line(beats)
    span = index.max() - index.min() + 1
    error = np.percentile(np.abs(beats - t0 - index * interval), 95)
    return bool(error <= MAX_ERROR and span >= PIECE_BEATS and len(beats) >= 0.9 * span)


def _straight(beats: Floats) -> list[tuple[int, int]]:
    """The stretches of ``PIECE_BEATS`` or more that keep one tempo."""
    pieces, i, window = [], 0, PIECE_BEATS + 3
    while i + window <= len(beats):
        if not _is_straight(beats[i : i + window]):
            i += 4
            continue
        j = i + window
        while j < len(beats) and _is_straight(beats[i : j + 8]):
            j = min(len(beats), j + 8)
        pieces.append((i, j))
        i = j
    return pieces


def _holds(beats: Floats, line: Line, border: float) -> bool:
    """The line holds close round the mix from ``border`` too: a long piece may hide a
    bad end."""
    interval = line.interval
    after = border + (OVERLAP_BEATS + 16) * interval
    near = beats[(beats >= border - 16 * interval) & (beats <= after)]
    offset = near - line.t0 - np.round((near - line.t0) / interval) * interval
    inside = ((near >= border) & (near < border + OVERLAP_BEATS * interval)).sum()
    return bool(
        inside >= 0.9 * OVERLAP_BEATS and np.percentile(np.abs(offset), 95) <= MAX_ERROR
    )


def _in_pieces(
    sounds: Sounds, beats: Floats, downbeats: Floats, rises: Floats
) -> Fields:
    """``entry`` and ``exit`` of an uneven track, or nothing unless both are sure."""
    entry: Fields | None = None
    exits: list[tuple[float, Fields]] = []
    for i, j in _straight(beats):
        start, end = float(beats[i]), float(beats[j - 1])
        within = (downbeats >= start - ON_LINE) & (downbeats <= end + ON_LINE)
        line = _measure(beats[i:j], downbeats[within], rises, start, end)
        if line.reasons:
            continue
        grid = _grid(sounds.all, line, start, end)
        ins, outs = (
            [
                b
                for b in _mixable(sounds, grid, start - ON_LINE, end + ON_LINE, before)
                if _holds(beats[i:j], line, b)
            ]
            for before in (0, LEAD_BEATS)
        )
        found = {
            **grid.fields(),
            "from": round(start, 3),
            "to": round(end, 3),
            "confidence": line.confidence,
        }
        if entry is None and ins and start <= ENTRY_BY:
            entry = {**found, "phraseAnchor": ins[0], "inBorders": ins}
        exits += [
            (abs(b - EXIT_NEAR), {**found, "phraseAnchor": b, "outBorders": outs})
            for b in outs
            if EXIT_WINDOW[0] <= b <= EXIT_WINDOW[1]
        ]
    if entry is None or not exits:
        return {}
    return {"entry": entry, "exit": min(exits, key=lambda each: each[0])[1]}


def is_mixed(grid: Fields) -> bool:
    """Is there a tempo to mix on; without one nobody seeks in the track."""
    return "bpm" in grid or "entry" in grid


def unsure(reasons: Sequence[str]) -> Fields:
    return {"confidence": 0.0, "reasons": list(reasons), "measures": {}}


def judge(samples: Singles, beats: Floats, downbeats: Floats) -> Fields:
    """The grid, sure or not."""
    if len(beats) < MIN_BEATS:
        return unsure([f"only {len(beats)} beats found"])
    rises = kick_rises(samples)
    line = _measure(beats, downbeats, rises)
    result: Fields = {
        "confidence": line.confidence,
        "reasons": line.reasons,
        "measures": line.measures,
    }
    if line.reasons and line.error_ms <= MAX_ERROR * 1000:
        return result
    sounds = Sounds(samples, band(samples, low=180.0))
    if line.reasons:
        return {**result, **_in_pieces(sounds, beats, downbeats, rises)}
    grid = _grid(samples, line)
    return {
        **result,
        **grid.fields(),
        "inBorders": _mixable(sounds, grid),
        "outBorders": _mixable(sounds, grid, before=LEAD_BEATS),
    }
