"""The content of a probe's track: both ends make it, nothing large is sent."""

import hashlib
from uuid import UUID


def content(track: UUID, size: int) -> bytes:
    """``size`` bytes that are this track's alone and repeat nowhere."""
    return hashlib.shake_256(track.bytes).digest(size)
