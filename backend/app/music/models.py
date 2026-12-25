"""The music of a party, the starter set, and the files that are no longer anybody's."""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Gridded:
    """What of a file ``grid`` measures and keeps (``app/grid/jobs.py``): of a track, or
    of a file of the starter set, which its tracks read from there.

    ``grid`` -- the fields of the show, or why there is no sure tempo; ``grid_version``
    -- of the way it was measured by, another than the one of now is no measure.
    ``grid_again_at`` and ``grid_tries`` are as ``again_at`` and ``tries`` of a track.

    ``file_id`` -- the name of the file in the storage, when it is not the first one:
    that was put in the place of the first. ``exact`` -- the screen seeks in it to the
    sample; ``None`` -- not known yet, or still to be made so."""

    grid: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    grid_version: Mapped[int | None]
    grid_again_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    grid_tries: Mapped[int] = mapped_column(server_default="0")
    file_id: Mapped[uuid.UUID | None]
    exact: Mapped[bool | None]


class Track(Gridded, Base):
    """A track of one party; its file is ``<party_id>/<id>`` of the storage, or another
    name there (``file_id``); that of a track of the starter set (``starter_id``) is the
    set's: ``places.file_of``. ``sha256`` is of the file as it was uploaded, whatever
    was put in its place.

    A row is there before its file is (``app/music/places.py``). ``until`` is set
    while the file is awaited: then the row holds a place and room, to that moment
    and no longer; without it the file is there. ``claimed`` -- an upload has begun:
    from then on there may be a file.

    ``title`` is empty when nothing said it. ``seconds`` -- what the file says of
    its length, if it says; once it is measured, its true length.

    THE MEASURE (``app/music/jobs.py``). ``verdict`` -- what came of it; none yet, and
    the track waits. ``again_at`` -- taken: nobody else takes it before. ``tries`` --
    how many times it was taken. ``loudness`` in LUFS, ``sound_from`` and
    ``sound_to``, the sound without the silence around it, are of a good one, and of one
    that was good until the screen could not play it (``app/queue/store.py``)."""

    __tablename__ = "tracks"
    __table_args__ = (
        UniqueConstraint("party_id", "sha256", name="tracks_once"),
        CheckConstraint("size BETWEEN 1 AND 62914560", name="tracks_size"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="tracks_sha256"),
        CheckConstraint(
            "char_length(title) <= 200 AND char_length(artist) <= 200",
            name="tracks_texts",
        ),
        CheckConstraint("seconds > 0 AND seconds <= 86400", name="tracks_seconds"),
        CheckConstraint("claimed OR until IS NOT NULL", name="tracks_claimed"),
        CheckConstraint(
            "verdict IN ('ok', 'unplayable', 'silent', 'short', 'lost')",
            name="tracks_verdict",
        ),
        CheckConstraint(
            "verdict IS DISTINCT FROM 'ok' OR coalesce(loudness > -70 "
            "AND sound_from >= 0 AND sound_to <= seconds "
            "AND sound_to - sound_from >= 5, false)",
            name="tracks_measured",
        ),
        CheckConstraint("tries >= 0", name="tracks_tries"),
        CheckConstraint(
            "starter_id IS NULL OR "
            "(until IS NULL AND coalesce(verdict IN ('ok', 'unplayable'), false))",
            name="tracks_starter",
        ),
        Index(
            "tracks_of_starter",
            "starter_id",
            postgresql_where=text("starter_id IS NOT NULL"),
        ),
        Index("tracks_waiting", "party_id", postgresql_where=text("verdict IS NULL")),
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
    verdict: Mapped[str | None]
    again_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tries: Mapped[int] = mapped_column(server_default="0")
    loudness: Mapped[float | None]
    sound_from: Mapped[float | None]
    sound_to: Mapped[float | None]
    starter_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("starter_files.id", name="tracks_starter_id")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class StarterFile(Gridded, Base):
    """A file of the starter set, one for all the parties: ``<SET>/<id>`` of the
    storage (``places.SET``), or ``<SET>/<file_id>``. It is measured before its row is
    there.

    ``place`` is its place in the set there is now; none -- it is of a set before, or
    of one that is still being laid, and stays while a party has it. A file that went
    and came again is another row: a name is never used twice, so a deletion that is
    late takes nothing of the new one."""

    __tablename__ = "starter_files"
    __table_args__ = (
        UniqueConstraint("sha256", name="starter_files_once"),
        CheckConstraint(
            "source LIKE 'https://%' AND license_url LIKE 'https://%'",
            name="starter_files_addresses",
        ),
        CheckConstraint(
            "title <> '' AND artist <> '' AND license <> ''",
            name="starter_files_texts",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    sha256: Mapped[str]
    size: Mapped[int]
    title: Mapped[str]
    artist: Mapped[str]
    source: Mapped[str]
    license: Mapped[str]
    license_url: Mapped[str]
    seconds: Mapped[float]
    loudness: Mapped[float]
    sound_from: Mapped[float]
    sound_to: Mapped[float]
    place: Mapped[int | None]


class Starter(Base):
    """The one row of what is wrong with the set, in lines for the administrator:
    ``worker`` sees the set and writes them, ``app`` has a ``/health`` to say them."""

    __tablename__ = "starter"
    __table_args__ = (CheckConstraint("id = 1", name="starter_one"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    said: Mapped[list[str]] = mapped_column(ARRAY(String))


class GridWords(Base):
    """The one row of why no tempo is measured, for the administrator: ``grid`` writes
    it when it starts, ``app`` says it in ``/health``."""

    __tablename__ = "grid_words"
    __table_args__ = (CheckConstraint("id = 1", name="grid_words_one"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    said: Mapped[list[str]] = mapped_column(ARRAY(String))


class Leftover(Base):
    """A file that may lie in the storage and is no track any more. No key leads
    to the party: it may be gone.

    Before ``not_before`` the row stays, whatever the storage says of a deletion:
    an upload may still be on its way, and a file it writes after the deletion
    would be nobody's.

    ``was`` -- the track whose file it was before another took its place: it lies there
    for the screens that hold its link, and no longer than the track itself."""

    __tablename__ = "leftovers"

    __table_args__ = (
        Index("leftovers_was", "was", postgresql_where=text("was IS NOT NULL")),
    )

    track_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID]
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    was: Mapped[uuid.UUID | None]
