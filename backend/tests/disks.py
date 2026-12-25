"""The free room of the disk is not that of the machine the suite runs on: neither in
the process of the tests (``conftest.py``) nor in one they start (``roomy``)."""

from dataclasses import dataclass

from app.core import disk

ROOMY = 1000 * 2**30
PLANT = f"from app.core import disk\ndisk.free = lambda: {ROOMY}"


@dataclass
class Disk:
    """``there`` -- so much is free; ``None`` -- the system does not say."""

    there: int | None = ROOMY


def roomy() -> None:
    """For the whole of a process that is no test."""
    disk.free = lambda: ROOMY
