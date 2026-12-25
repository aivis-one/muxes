"""Which screens listen, how many words of them there are at once and when the last one
came, in the memory of ``app``.

IT IS RIGHT WHILE ``app`` IS ONE PROCESS (one uvicorn, no ``--workers``, one container:
``docker-compose.yml``). Two would each count their own: the bounds would double, and
the old stream of a page would not know of its new one. Then the count goes to where
both see it. It is not in Redis now, for a screen lives without Redis.

A restart forgets it all, and nothing is lost: the pages come again.

KNOWN CEILING: a stream is taken for open while its line is.
1. Mechanism: a laptop whose network fell says nothing of it. Its stream stands till a
   write into the line fails, which may take minutes; for as long the remote says that
   the screen is connected, and a command told then waits in the line.
2. Status: acknowledged by design.
3. Card: none -- "skip" and the look are told anew by the next stream; ``rehearse`` has
   the moment it was pressed, and the screen passes by an old one.
4. Trigger: an owner who believes the remote and not the hall.
5. Fix: the page answers the stream every few seconds, and one with no answer is closed.
6. Rejected: to judge by the last word of the screen -- in a scene of midnight, and in
   silence, it says nothing for minutes and is well.
"""

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

PAGES_MOST = 8
"""Pages of the screen of one party that listen at once."""
WORDS_A_SECOND, WORDS_AT_ONCE = 5.0, 30.0
"""What a party's screens may tell: so many running, then so many a second. One that
comes back after a break tells what it kept, one after another."""

SPOKE_KEPT_S = 3600.0
"""How long it is remembered when a screen spoke; later it is not told how long ago."""


@dataclass(frozen=True, eq=False)
class Listener:
    """One stream of a page. ``stage`` -- the number of the stage it came with: it has
    the stage while that is the party's number too; none, and it only looks."""

    party: uuid.UUID
    page: uuid.UUID
    stage: int | None = None


@dataclass
class Crowd:
    """``closing`` -- the process is told to stop: every stream ends by itself."""

    clock: Callable[[], float] = time.monotonic
    closing: asyncio.Event = field(default_factory=asyncio.Event)
    _pages: dict[uuid.UUID, dict[uuid.UUID, Listener]] = field(default_factory=dict)
    _words: dict[uuid.UUID, tuple[float, float]] = field(default_factory=dict)
    _spoke: dict[uuid.UUID, float] = field(default_factory=dict)

    def come(
        self, party: uuid.UUID, page: uuid.UUID, stage: int | None = None
    ) -> Listener | None:
        """A new stream of the page, in the place of its old one: a line that fell
        silently is held by nobody. ``None`` -- the party has as many as it may."""
        there = self._pages.setdefault(party, {})
        if page not in there and len(there) >= PAGES_MOST:
            return None
        there[page] = found = Listener(party, page, stage)
        return found

    def has(self, listener: Listener) -> bool:
        return self._pages.get(listener.party, {}).get(listener.page) is listener

    def leave(self, listener: Listener) -> None:
        if self.has(listener):
            there = self._pages[listener.party]
            del there[listener.page]
            if not there:
                del self._pages[listener.party]

    def stages(self, party: uuid.UUID) -> list[int | None]:
        """What each open stream of the party came with."""
        return [each.stage for each in self._pages.get(party, {}).values()]

    def spoke(self, party: uuid.UUID) -> None:
        """The screen that has the stage has said where it is, now."""
        now = self.clock()
        for each, at in list(self._spoke.items()):
            if now - at > SPOKE_KEPT_S:
                del self._spoke[each]
        self._spoke[party] = now

    def silent_for(self, party: uuid.UUID) -> float | None:
        """Seconds since it has; none -- it is long ago, or before a restart."""
        at = self._spoke.get(party)
        return None if at is None else self.clock() - at

    def listening(self) -> int:
        return sum(map(len, self._pages.values()))

    def may_tell(self, party: uuid.UUID) -> bool:
        """Count one word of a screen of the party; is there room for it."""
        now = self.clock()
        full_after = WORDS_AT_ONCE / WORDS_A_SECOND
        for each, (_, at) in list(self._words.items()):
            if now - at > full_after:
                del self._words[each]
        left, at = self._words.get(party, (WORDS_AT_ONCE, now))
        left = min(WORDS_AT_ONCE, left + (now - at) * WORDS_A_SECOND)
        allowed = left >= 1
        self._words[party] = (left - 1 if allowed else left, now)
        return allowed
