# From CPJKU/beat_this@b95c8ab: beat_this/preprocessing.py, inference.py and
# model/postprocessor.py (MIT License, app/grid/LICENSE.beat_this.txt), without torch.
"""The beats and the downbeats of a sound, by the model of beat_this.

What the authors' code does round the model is written here with numpy alone: the
spectrogram, the cutting into pieces the model was taught on, the picking of peaks. The
numbers of the two are one (``probes/test_grid.py``). The model itself is run by
``onnxruntime``; ``ci/beat_model.py`` makes its file of the authors' weights."""

import os
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

type Floats = NDArray[np.float64]
type Singles = NDArray[np.float32]
type Model = Callable[[Singles], tuple[Singles, Singles]]
"""A spectrogram, frames by bands, to how sure a beat and a downbeat is at a frame."""

RATE = 22050
FPS = 50
BANDS = 128

_WINDOW = 1024
_HOP = 441
_LOW_HZ, _HIGH_HZ = 30.0, 11000.0
_LOUDER = 1000
_AT_ONCE = 2000  # frames of the spectrogram in memory at once

PIECE = 1500
BORDER = 6
_NEAR = 3  # frames: no two beats are nearer


class NoModelError(Exception):
    """The model cannot be run, or answers what no model of beats answers."""

    log_text = True


def _bank() -> Floats:
    """The bands of the ear (Slaney's), each a triangle over the frequencies."""
    step, knee = 200 / 3, 1000.0
    bend = np.log(6.4) / 27

    def mel(hertz: float) -> float:
        above = 15 + float(np.log(hertz / knee)) / bend
        return above if hertz >= knee else hertz / step

    marks = np.linspace(mel(_LOW_HZ), mel(_HIGH_HZ), BANDS + 2)
    hertz = np.where(marks < 15, marks * step, knee * np.exp(bend * (marks - 15)))
    slopes = hertz - np.linspace(0, RATE // 2, _WINDOW // 2 + 1)[:, None]
    wide = np.diff(hertz)
    rises, falls = -slopes[:, :-2] / wide[:-1], slopes[:, 2:] / wide[1:]
    return np.maximum(0, np.minimum(rises, falls))


def spectrogram(samples: Singles) -> Singles:
    """How loud each band is, ``FPS`` times a second."""
    window = np.hanning(_WINDOW + 1)[:-1].astype(np.float32)
    padded = np.pad(samples, _WINDOW // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, _WINDOW)[::_HOP]
    bank = _bank()
    parts = [
        np.abs(np.fft.rfft(frames[at : at + _AT_ONCE] * window, axis=1)) @ bank
        for at in range(0, len(frames), _AT_ONCE)
    ]
    loud = np.concatenate(parts) / np.sqrt(_WINDOW)
    return np.asarray(np.log1p(_LOUDER * loud), dtype=np.float32)


def _by_pieces(model: Model, heard: Singles) -> tuple[Singles, Singles]:
    """The answers for the whole; where two pieces meet the earlier is believed, and at
    its edges neither."""
    whole = len(heard)
    starts = np.arange(-BORDER, whole - BORDER, PIECE - 2 * BORDER)
    if whole > PIECE - 2 * BORDER:  # the last is as long as the others
        starts[-1] = whole - (PIECE - BORDER)
    answers = np.full((2, whole), -1000, dtype=np.float32)
    for start in reversed([int(each) for each in starts]):
        end = min(start + PIECE, whole)
        pads = (max(0, -start), max(0, min(BORDER, start + PIECE - whole)))
        piece = np.pad(heard[max(start, 0) : end], (pads, (0, 0)))
        for kept, said in zip(answers, model(piece), strict=True):
            if said.shape != (len(piece),) or not np.isfinite(said).all():
                raise NoModelError("the model does not answer as a model of beats")
            kept[start + BORDER : start + PIECE - BORDER] = said[BORDER:-BORDER]
    return answers[0], answers[1]


def _peaks(sure: Singles) -> Floats:
    """The seconds where it is surer than round it, and rather yes than no."""
    if not len(sure):
        return np.empty(0)
    padded = np.pad(sure, _NEAR, constant_values=-np.inf)
    around = np.lib.stride_tricks.sliding_window_view(padded, 2 * _NEAR + 1).max(axis=1)
    found = np.flatnonzero((sure == around) & (sure > 0))
    runs: list[list[int]] = []
    middle = 0.0
    for at in found.tolist():
        # Neighbours are one beat, in their middle.
        if runs and at - middle <= 1:
            runs[-1].append(at)
        else:
            runs.append([at])
        middle = sum(runs[-1]) / len(runs[-1])
    return np.array([sum(run) / len(run) for run in runs]) / FPS


def beats_of(model: Model, samples: Singles) -> tuple[Floats, Floats]:
    """The seconds of the beats, and of those of them that begin a bar."""
    if len(samples) <= _WINDOW // 2:
        return np.empty(0), np.empty(0)
    beat, downbeat = _by_pieces(model, spectrogram(samples))
    beats, downs = _peaks(beat), _peaks(downbeat)
    if len(beats):
        downs = np.array([beats[np.argmin(np.abs(beats - at))] for at in downs])
    return beats, np.unique(downs)


def load(path: Path) -> Model:
    """The model of the file, on one thread: it works beside a show."""
    # Else the library sends its makers a word of every model it opens, and keeps a
    # number of this machine for that. It is asked before the library is there.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    # Here alone: whoever begins the process of the model never runs one, and is small.
    import onnxruntime  # type: ignore[import-untyped]

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False  # half a gigabyte less, a tenth slower
    try:
        session = onnxruntime.InferenceSession(
            str(path), options, providers=["CPUExecutionProvider"]
        )
    except Exception as error:  # the library has a kind of its own for each reason
        raise NoModelError(
            f"the model does not load: {type(error).__name__}"
        ) from error

    def run(piece: Singles) -> tuple[Singles, Singles]:
        beat, downbeat = session.run(["beat", "downbeat"], {"spect": piece[None]})
        return beat[0], downbeat[0]

    return run


def try_out(model: Model) -> None:
    """``NoModelError`` -- the model hears no beat where there is nothing else: half a
    minute of a drum, two beats a second."""
    at = np.arange(RATE * 30) / RATE
    since = at % 0.5
    drum = np.sin(2 * np.pi * 60 * since) * np.exp(-since * 18)
    click = np.sin(2 * np.pi * 3000 * since) * np.exp(-since * 200) * (at % 2 < 0.5)
    beats, _ = beats_of(model, (0.8 * drum + 0.2 * click).astype(np.float32))
    steady = [abs(b - a - 0.5) < 0.05 for a, b in pairwise(beats.tolist())]
    if sum(steady) < 40:
        raise NoModelError("the model hears no beat in the sound of a drum")
