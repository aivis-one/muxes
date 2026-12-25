"""The book of the role: what a language model is told of the fly. It is of the brand,
``mc/<language>.md`` of the package ``texts``, which the machine mounts for ``worker``
too (``primer.yaml``), and tells its own form.

``BOOK`` is the one place that knows where it is. A package changes with the container
alone, so it is read once, at the start. A book that is not there, or lacks a part, is
said of in the log; then no model is asked, and the fly has the ready phrases."""

import logging
import re
from collections.abc import Mapping
from pathlib import Path

logger = logging.getLogger(__name__)

BOOK = Path("/srv/texts/mc/ru.md")
PARTS = ("COMMON", "ANYTIME", "WINTER", "SCREEN", "LIGHT", "HARSH")

_HEAD = re.compile(r"(?m)^=== ([A-Z]+) ===$")


def read(path: Path = BOOK) -> Mapping[str, str] | None:
    """The parts by their names."""
    try:
        text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeError) as error:
        why = type(error).__name__
    else:
        pieces = _HEAD.split(text)[1:]
        parts = {
            name: body.strip()
            for name, body in zip(pieces[::2], pieces[1::2], strict=True)
        }
        lacks = [name for name in PARTS if not parts.get(name)]
        if not lacks:
            return parts
        why = f"it lacks {', '.join(lacks)}"
    logger.error(
        "there is no book of the role: %s",
        why,
        extra={"event": "mc.no_book", "ctx": {"why": why}},
    )
    return None
