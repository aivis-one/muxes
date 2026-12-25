"""Music of the tests with a beat: a drum, a bass and a mark at the beginning of each
bar, made of numbers and nobody's. A tune is the seconds of its beats and what sounds at
them, so the truth of its grid is known.

``tiny.onnx`` is a model for these tunes and for nothing else: it hears a beat where the
low bands grow louder, and a downbeat where the high ones do (``ci/beat_model.py`` makes
it). It is asked and answers as the real one, which is in the image alone."""

import io
import subprocess
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from numpy.typing import NDArray

from app.grid.beats import Floats
from app.music.measure import ffmpeg

TINY = Path(__file__).resolve().parent / "tiny.onnx"
RATE = 44100

ENCODERS = {
    "mp3": ("-b:a", "128k", "-f", "mp3"),
    "mp3, variable": ("-q:a", "3", "-f", "mp3"),
    "mp3, no header": ("-q:a", "3", "-write_xing", "0", "-f", "mp3"),
    "aac": ("-c:a", "aac", "-f", "adts"),
    "m4a": ("-c:a", "aac", "-f", "ipod"),
    "flac": ("-c:a", "flac", "-f", "flac"),
    "ogg": ("-c:a", "libvorbis", "-f", "ogg"),
    "opus": ("-c:a", "libopus", "-f", "ogg"),
}


def evenly(bpm: float, seconds: float, start: float = 0.5) -> list[float]:
    return [float(at) for at in np.arange(start, seconds - 0.5, 60 / bpm)]


def drifting(bpm: float, to: float, seconds: float) -> list[float]:
    """A tempo that goes from ``bpm`` to ``to`` all the way."""
    beats, at = [], 0.5
    while at < seconds - 0.5:
        beats.append(at)
        at += 60 / (bpm + (to - bpm) * at / seconds)
    return beats


def halves(bpm: float, then: float, seconds: float) -> list[float]:
    """Two speeds, one after the other."""
    first = evenly(bpm, seconds / 2 + 0.5)
    return [*first, *evenly(then, seconds, first[-1] + 60 / then)]


def _hit(hertz: float, falls: float, rate: int, seconds: float) -> NDArray[np.float64]:
    at = np.arange(int(rate * seconds)) / rate
    return np.asarray(np.sin(2 * np.pi * hertz * at) * np.exp(-at * falls))


def tune(
    beats: Sequence[float],
    seconds: float,
    *,
    bar: int = 4,
    drums: bool = True,
    quiet: tuple[float, float] = (0, 0),
    rate: int = RATE,
) -> NDArray[np.float32]:
    """The sound of it; between the two moments of ``quiet`` nothing sounds. Every
    eighth bar brings a chord more, or takes it away: the phrases."""
    noise = np.random.default_rng(21)
    out = noise.standard_normal(int(seconds * rate)) * 0.002

    def put(at: float, sound: NDArray[np.float64], loud: float) -> None:
        start = int(at * rate)
        part = out[start : start + len(sound)]
        part += sound[: len(part)] * loud

    drum = _hit(160, 14, rate, 0.3) + 0.6 * _hit(60, 9, rate, 0.3)
    mark = noise.standard_normal(int(0.05 * rate)) * np.exp(
        -np.arange(int(0.05 * rate)) / rate * 90
    )
    chord = sum(_hit(each, 1.5, rate, 0.45) for each in (440.0, 554.0, 659.0))
    for number, at in enumerate(beats):
        if drums:
            put(at, drum, 0.5)
        else:
            put(at, _hit(50, 5, rate, 0.4), 0.3)
        if number % bar == 0:
            put(at, mark, 0.4)
        if number // (bar * 8) % 2:
            put(at, np.asarray(chord), 0.08)
    out[int(quiet[0] * rate) : int(quiet[1] * rate)] = 0
    return np.clip(out, -1, 1).astype(np.float32)


def wav(sound: NDArray[np.float32], rate: int = RATE, channels: int = 1) -> bytes:
    file = io.BytesIO()
    whole = (np.repeat(sound, channels) * 32000).astype("<i2").tobytes()
    with wave.open(file, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(whole)
    return file.getvalue()


def _waltz(bpm: float, seconds: float) -> list[float]:
    return list(accumulate([0.5] + [60 / bpm] * int((seconds - 1) * bpm / 60)))


@dataclass(frozen=True)
class Tune:
    """What ``tune`` makes one of, but for the rate."""

    beats: list[float]
    seconds: float
    bar: int = 4
    drums: bool = True
    quiet: tuple[float, float] = (0, 0)

    def at(self, rate: int) -> NDArray[np.float32]:
        how = {"bar": self.bar, "drums": self.drums, "quiet": self.quiet}
        return tune(self.beats, self.seconds, rate=rate, **how)  # type: ignore[arg-type]


def every() -> dict[str, Tune]:
    """The set the show and we are compared on."""
    return {
        "steady": Tune(evenly(124, 180), 180),
        "steady, slow": Tune(evenly(87.5, 150), 150),
        "drifting": Tune(drifting(118, 126, 180), 180),
        "two speeds": Tune(halves(120, 128, 240), 240),
        "no drums": Tune(evenly(110, 150), 150, drums=False),
        "a waltz": Tune(_waltz(132, 150), 150, bar=3),
        "short": Tune(evenly(120, 5), 5),
        "quiet in the middle": Tune(evenly(122, 180), 180, quiet=(80, 95)),
        "nothing": Tune([], 20),
    }


def by_hand(name: str) -> tuple[Floats, Floats, NDArray[np.float32]]:
    """What a model would hear in a tune, to a fiftieth of a second, and its sound as
    the model has it."""
    made = every()[name]
    beats = np.round(np.array(made.beats) * 50) / 50
    return beats, beats[:: made.bar], made.at(22050)


def encoded(sound: NDArray[np.float32], kind: str) -> bytes:
    """As a host has it. A file and not a pipe: the encoder goes back to its beginning
    to write down how long it is."""
    with NamedTemporaryFile() as file:
        command = [ffmpeg(), "-v", "error", "-y", "-i", "pipe:0", *ENCODERS[kind]]
        subprocess.run([*command, file.name], input=wav(sound), check=True)
        return Path(file.name).read_bytes()


def decoded(body: bytes) -> NDArray[np.float32]:
    """The sound of a file, as the ``ffmpeg`` of the package has it."""
    command = [ffmpeg(), "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(RATE)]
    done = subprocess.run(
        [*command, "-f", "f32le", "pipe:1"], input=body, check=True, capture_output=True
    )
    return np.frombuffer(done.stdout, dtype="<f4")
