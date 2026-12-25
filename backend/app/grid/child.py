"""The process that runs the model: ``python -m app.grid.child <model> <parent>``.

Samples come to its input, ``RATE`` of them a second, one channel, single floats; the
grid goes to its output as JSON. Somebody's file is never here, only its sound, and
neither is a secret: the environment is given empty. One track, one process: the memory
all goes back, and a model or a formula that falls takes nobody with it.

The machine takes no limits of memory and processor from compose, so it takes them on
itself: so much memory; one thread; the first to be killed when the server has no memory
left (``oom_score_adj``); and it dies with whoever began it. It has no network, and the
kernel holds that (``refuse`` of ``app/music/cage.py``): the library that runs the model
would tell its makers of itself.

Why it cannot work is the line of its errors that begins with ``SAYS``: the library
writes there too, whatever it likes.

``try-out`` in place of a sound: does the model work here at all."""

import ctypes
import json
import os
import resource
import signal
import sys
from pathlib import Path

import numpy as np

from app.grid.beats import RATE, NoModelError, beats_of, load, try_out
from app.grid.judge import judge
from app.music import cage

SECONDS_MOST = 600
"""Of a longer track the beginning is measured: the show plays the first four minutes
at the most, and the formulas want 100 MB a minute."""

MEMORY = 3 * 2**30
NO_MODEL = 3
SAYS = "no model: "
_PR_SET_PDEATHSIG = 1


def _limits(parent: int) -> None:
    ctypes.CDLL(None).prctl(_PR_SET_PDEATHSIG, int(signal.SIGKILL), 0, 0, 0)
    if os.getppid() != parent:
        raise SystemExit("whoever began it is gone")
    os.nice(19 - os.nice(0))
    Path("/proc/self/oom_score_adj").write_text("1000")
    for what, most in (
        (resource.RLIMIT_AS, MEMORY),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(what, (most, most))
    cage.refuse()


def main(path: str, parent: str, *what: str) -> int:
    try:
        _limits(int(parent))
        model = load(Path(path))
        if what == ("try-out",):
            try_out(model)
            return 0
        sound = sys.stdin.buffer.read(SECONDS_MOST * RATE * 4)
        samples = np.frombuffer(sound[: len(sound) // 4 * 4], dtype="<f4")
        found = judge(samples, *beats_of(model, samples))
    except (NoModelError, cage.NotShutError) as error:
        print(f"{SAYS}{error}", file=sys.stderr)
        return NO_MODEL
    # A number that is none would be no JSON, and no grid.
    print(json.dumps(found, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
