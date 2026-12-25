"""The music of a party, and the files that are no longer anybody's."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Track(Base):
    """A track of one party; its file is ``<party_id>/<id>`` of the storage.

    A row is there before its file is (``app/music/places.py``). ``until`` is set
    while the file is awaited: then the row holds a place and room, to that moment
    and no longer; without it the file is there. ``claimed`` -- an upload has begun:
    from then on there may be a file.

    ``title`` is empty when nothing said it. ``seconds`` -- what the file says of
    its length, if it says."""

    __tablename__ = "tracks"
    __table_args__ = (
        UniqueConstraint("party_id", "sha256", name="tracks_once"),
        CheckConstraint("size BETWEEN 1 AND 52428800", name="tracks_size"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="tracks_sha256"),
        CheckConstraint(
            "char_length(title) <= 200 AND char_length(artist) <= 200",
            name="tracks_texts",
        ),
        CheckConstraint("seconds > 0 AND seconds <= 86400", name="tracks_seconds"),
        CheckConstraint("claimed OR until IS NOT NULL", name="tracks_claimed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id"))
    sha256: Mapped[str]
    size: Mapped[int]
    title: Mapped[str]
    artist: Mapped[str]
    seconds: Mapped[float | None]
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Leftover(Base):
    """A file that may lie in the storage and is no track any more. No key leads
    to the party: it may be gone.

    Before ``not_before`` the row stays, whatever the storage says of a deletion:
    an upload may still be on its way, and a file it writes after the deletion
    would be nobody's."""

    __tablename__ = "leftovers"

    track_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID]
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
