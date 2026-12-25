"""Is the worker alive: not that it exists, but that its loops turn.

The thought of it is of aivis-one/comms@a481d80: app/core/liveness.py.

Each loop promises its next step in time (``step``, ``rest``). A thread, which no
stuck loop holds, looks at the promises: while they are kept it touches the file
``ALIVE``; one that is broken ends the process at once, ``ffmpeg`` with it, and
``restart`` of compose starts another. Docker does not restart what is unhealthy, it
only says so, and the machine shows it.

``python -m app.worker.pulse`` is the healthcheck: 0 -- the file is fresh. It needs
neither a setting nor the network."""

import logging
import os
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

ALIVE = Path("/tmp/muxes-worker.alive")  # noqa: S108 -- the container's own
TICK_S = 5.0
STALE_S = 30.0
STUCK = 70


class Loop:
    """One loop, and the moment its next step is due."""

    def __init__(self, name: str, bound: float) -> None:
        self.name = name
        self._bound = bound
        self.step()

    def step(self) -> None:
        self.rest(0)

    def rest(self, seconds: float) -> None:
        """It sleeps ``seconds``, then makes a step."""
        self._due = time.monotonic() + seconds + self._bound

    def is_late(self) -> bool:
        return time.monotonic() > self._due


class Pulse:
    def __init__(self, loops: list[Loop], alive: Path = ALIVE) -> None:
        self._loops = loops
        self._alive = alive
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def start(self) -> None:
        self._alive.unlink(missing_ok=True)  # of a process before
        self._thread.start()

    def stop(self) -> None:
        self._over.set()
        self._thread.join()

    def _watch(self) -> None:
        while True:
            late = [loop.name for loop in self._loops if loop.is_late()]
            if late:
                logger.error(
                    "stuck, and starts anew: %s",
                    ", ".join(late),
                    extra={"event": "worker.stuck", "ctx": {"loops": late}},
                )
                os._exit(STUCK)
            self._alive.touch()
            if self._over.wait(TICK_S):
                return


def is_alive(alive: Path = ALIVE) -> bool:
    try:
        return time.time() - alive.stat().st_mtime <= STALE_S
    except FileNotFoundError:
        return False


if __name__ == "__main__":
    sys.exit(0 if is_alive() else 1)
