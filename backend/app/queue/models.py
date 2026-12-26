"""The queue of a party as it is kept (``app/queue/order.py`` says what it is)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TurnRow(Base):
    """The place of a good track. ``place`` grows along the queue, with gaps. Two
    places change hands within a transaction, so that no two are one is asked at its
    end. ``nth`` -- which in turn it was when it last sounded, the greater the later;
    one that was ``heard`` and has none did so long ago. ``asked`` -- which in turn the
    host said yes to it, of a guest's that has not sounded yet."""

    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint(
            "party_id",
            "place",
            name="turns_place",
            deferrable=True,
            initially="DEFERRED",
        ),
        UniqueConstraint("play", name="turns_play"),
    )

    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", ondelete="CASCADE")
    )
    play: Mapped[uuid.UUID]
    place: Mapped[int]
    heard: Mapped[bool]
    nth: Mapped[int | None]
    asked: Mapped[int | None]


class PlayingRow(Base):
    """What sounds at a party. The track may be removed meanwhile, so what the screen
    is told of it is copied, and no key leads to it. ``second`` -- the last place in it
    the screen has told of; ``heard_at`` -- when it did, while the place grows: none,
    and the music stands, or nothing is told yet."""

    __tablename__ = "playing"
    __table_args__ = (CheckConstraint("sound_to > sound_from", name="playing_sound"),)

    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", ondelete="CASCADE"), primary_key=True
    )
    play: Mapped[uuid.UUID]
    track_id: Mapped[uuid.UUID]
    title: Mapped[str]
    artist: Mapped[str]
    sound_from: Mapped[float]
    sound_to: Mapped[float]
    loudness: Mapped[float]
    skip: Mapped[bool]
    second: Mapped[float] = mapped_column(server_default="0")
    heard_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
