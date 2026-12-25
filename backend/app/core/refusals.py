"""The same failure told over and over, told once: the first of a file whole, with its
trace; then the file is only counted, and the count is a line from time to time."""

import logging
import time
from uuid import UUID

EVERY_S = 60.0
MOST = 10_000


class Refusals:
    """The files that failed and have not gone well since, as one process knows them."""

    def __init__(self, logger: logging.Logger, event: str, what: str) -> None:
        self._logger = logger
        self._event = event
        self._what = what
        self._known: set[UUID] = set()
        self._again: set[UUID] = set()
        self._since = time.monotonic()

    def failed(self, file: UUID) -> None:
        """Called where the exception is being handled."""
        if file in self._known:
            self._again.add(file)
            return
        if len(self._known) >= MOST:
            self._known.clear()
        self._known.add(file)
        self._logger.exception(
            "%s", self._what, extra={"event": self._event, "ctx": {"track": str(file)}}
        )

    def went_well(self, file: UUID) -> None:
        self._known.discard(file)
        self._again.discard(file)

    def tell(self, every_s: float = 0) -> None:
        """The line, once ``every_s`` passed since there is what to say."""
        if not self._again:
            self._since = time.monotonic()
            return
        if time.monotonic() - self._since < every_s:
            return
        self._logger.warning(
            "%s, once more: %s files",
            self._what,
            len(self._again),
            extra={"event": self._event, "ctx": {"files": len(self._again)}},
        )
        self._again.clear()
        self._since = time.monotonic()
