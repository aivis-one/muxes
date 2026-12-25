"""The rehearsal of midnight: a press of the owner on its way to the screen.

It lives in the memory of ``app`` and nowhere else, on purpose: an old scene must not
begin after a restart, and there is one process of ``app``. A press waits ``WAITS_S``
for the stream of the screen to take it (``take``), then it is lost, and the remote says
so. Once taken, it is the scene's time, ``SCENE_S``: any other press, of another tab
too, is of the same scene. The same press again is always the same press.

Nothing here waits between a look and a write, so one loop needs no lock."""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

WAITS_S = 10.0
"""The screen passes by a press older than that, too: ``LATE_MS`` of ``server.ts``."""
LEAD_S = 15
"""The scene takes the stage so long before its midnight,"""
AFTER_S = 75
"""and holds it so long after."""
SCENE_S = float(LEAD_S + AFTER_S)
"""The same as the scene of the screen has; ``frontend/src/rehearsal.spec.ts`` compares
them."""
KEPT_S = 10 * 60.0
"""How long a press is remembered: the remote tells of a lost one, and a repeat of it
begins nothing."""


class Stage(StrEnum):
    WAITING = "waiting"
    ON = "on"
    LOST = "lost"
    OVER = "over"


@dataclass(frozen=True)
class Press:
    id: uuid.UUID
    at: float
    pressed_at: int
    """The same moment for the screen: milliseconds, as ``now`` of a snapshot."""
    taken: float | None = None

    def stage(self, now: float) -> Stage:
        if self.taken is not None:
            return Stage.ON if now - self.taken < SCENE_S else Stage.OVER
        return Stage.WAITING if now - self.at < WAITS_S else Stage.LOST


class Rehearsals:
    """The last press of every party."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._presses: dict[uuid.UUID, Press] = {}

    def _last(self, party_id: uuid.UUID) -> Press | None:
        now = self._clock()
        old = [
            each for each, press in self._presses.items() if now - press.at >= KEPT_S
        ]
        for each in old:
            del self._presses[each]
        return self._presses.get(party_id)

    def press(self, party_id: uuid.UUID, press_id: uuid.UUID) -> bool:
        """``False`` -- it is pressed already, or the scene is on."""
        last, now = self._last(party_id), self._clock()
        if last is not None and (
            last.id == press_id or last.stage(now) in (Stage.WAITING, Stage.ON)
        ):
            return False
        pressed_at = time.time_ns() // 1_000_000
        self._presses[party_id] = Press(id=press_id, at=now, pressed_at=pressed_at)
        return True

    def take(self, party_id: uuid.UUID) -> Press | None:
        """The press to be sent now, for the one stream that sends it."""
        last, now = self._last(party_id), self._clock()
        if last is None or last.stage(now) is not Stage.WAITING:
            return None
        self._presses[party_id] = replace(last, taken=now)
        return last

    def stage(self, party_id: uuid.UUID) -> Stage | None:
        last = self._last(party_id)
        return None if last is None else last.stage(self._clock())
