"""The uploads that go on this moment, by their person, in the memory of ``app``: it is
one process, and with it they all end.

The rows of the database do not tell of them all. The same file sent again takes the
place of the one before it, and a track may be removed while it comes: either way the
row goes, and the body still comes to the disk (seen: twenty at once, one row)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.core import disk
from app.music.places import AWAITED_MOST, FILE_LARGEST, Refusal


@dataclass
class Coming:
    """One of them. Until its place is known it may be as large as a file may be."""

    person: uuid.UUID
    size: int = FILE_LARGEST


class Arriving:
    def __init__(self) -> None:
        self._all: list[Coming] = []

    def disk_is_low(self) -> bool:
        """With what is on its way, and may not have come to the disk yet."""
        return disk.is_low(sum(each.size for each in self._all))

    @contextmanager
    def one(self, person: uuid.UUID) -> Iterator[Coming | Refusal]:
        """Another upload of ``person``, for as long as the block lasts; or why not.
        There is no wait between the look and the count: of two at once one is the
        eighth."""
        if self.disk_is_low():
            yield Refusal.NO_DISK
            return
        if sum(each.person == person for each in self._all) >= AWAITED_MOST:
            yield Refusal.AT_ONCE
            return
        coming = Coming(person)
        self._all.append(coming)
        try:
            yield coming
        finally:
            # By what it is, not by what it equals: two of one person are alike.
            self._all = [each for each in self._all if each is not coming]
