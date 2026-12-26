"""The guests of the parties, what they offer, and what goes to and from comms."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Guest(Base):
    """A person who wrote to the bot. They are strangers, and this is all that is kept:
    the number of Telegram, one clean name (``app/mc/titles.py``), and where they came.

    ``id`` is theirs as a guest and is what comms knows them by. A host who is a guest
    too is another row of another table, with another number: whatever is done to a
    guest is not done to a host.

    ``party_id`` with the ``code`` they came by; ``came_at`` -- when, by Telegram: the
    last code wins. No key leads to the party: a guest of a deleted one is told so. One
    whose code is not the party's any more has no party.

    ``said`` -- marks of what the bot wrote in the last hour (``app/guests/say.py``),
    none of its words."""

    __tablename__ = "guests"
    __table_args__ = (
        UniqueConstraint("telegram_id", name="guests_telegram_id"),
        CheckConstraint("char_length(name) <= 20", name="guests_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str]
    party_id: Mapped[uuid.UUID | None]
    code: Mapped[str | None]
    came_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    said: Mapped[list[list[object]]] = mapped_column(JSONB, server_default="[]")


class Status(StrEnum):
    """Where an offer is (``app/guests/offers.py``)."""

    WAITING = "waiting"
    """For the host to decide."""
    ASKING = "asking"
    """The host took it; comms is to be asked for the file."""
    COPYING = "copying"
    """comms brings the file."""
    LANDED = "landed"
    """The file is in the storage, and nobody has looked at it yet."""
    TAKEN = "taken"
    """It is a track of the party, and is not measured yet."""
    QUEUED = "queued"
    """It is in the queue; whatever becomes of the track then, the host has decided."""
    DECLINED = "declined"
    FAILED = "failed"


UNDER_WAY = (Status.ASKING, Status.COPYING, Status.LANDED)


class Offer(Base):
    """A track a guest offers to a party. The file stays with Telegram until the host
    takes it.

    ``file`` -- comms' reference to it; ``file_unique`` is the same for one file whoever
    sends it. ``file_id`` -- the name comms puts it under in the storage: never that of
    the track. ``copy_key`` -- the name of the request to comms, ``copies`` -- how many
    there were. ``again_at`` -- nobody looks at it before. ``track_id`` -- what became
    of it. ``why`` -- of a failed one; and of one that waits, why the last yes came to
    nothing. ``asked`` -- which in turn the host said yes to it at this party."""

    __tablename__ = "offers"
    __table_args__ = (
        UniqueConstraint("copy_key", name="offers_copy_key"),
        CheckConstraint(
            "status IN ('waiting', 'asking', 'copying', 'landed', 'taken', 'failed', "
            "'queued', 'declined')",
            name="offers_status",
        ),
        CheckConstraint(
            "status NOT IN ('asking', 'copying', 'landed') "
            "OR (file_id IS NOT NULL AND copy_key IS NOT NULL)",
            name="offers_under_way",
        ),
        CheckConstraint(
            "CASE status WHEN 'failed' THEN why IS NOT NULL "
            "WHEN 'waiting' THEN true ELSE why IS NULL END",
            name="offers_why",
        ),
        Index("offers_of_party", "party_id"),
        Index("offers_of_guest", "guest_id"),
        Index("offers_of_track", "track_id"),
        Index(
            "offers_once",
            "party_id",
            "file_unique",
            unique=True,
            postgresql_where=text("status <> 'failed'"),
        ),
        Index(
            "offers_under_way",
            "again_at",
            postgresql_where=text("status IN ('asking', 'copying', 'landed')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", name="offers_party_id")
    )
    guest_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("guests.id", name="offers_guest_id")
    )
    file: Mapped[str]
    file_unique: Mapped[str]
    title: Mapped[str]
    artist: Mapped[str]
    seconds: Mapped[int | None]
    status: Mapped[str]
    why: Mapped[str | None]
    file_id: Mapped[uuid.UUID | None]
    copy_key: Mapped[str | None]
    copies: Mapped[int] = mapped_column(server_default="0")
    again_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    track_id: Mapped[uuid.UUID | None]
    asked: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Ask(Base):
    """The message to a host about an offer: what it is to say, and what it says
    (``app/guests/asks.py``). It has the name of a guest and of a track, so it goes as
    soon as there is nothing more to say, and with the guests of the party at the
    latest; no key leads to the party or the offer, for the last word is said after both
    are gone.

    ``what`` -- the type of the letter it is to be; ``about`` -- what stands in the
    braces; ``file`` -- the track itself, ``None`` when it cannot be sent. ``wanted``
    grows with every new ``what``; ``sent`` -- the one of the last request to comms,
    whose name is ``key`` until its end is known, asked for ``looks`` times. ``message``
    -- comms' reference to what is in the chat. ``again_at`` -- the next step; ``None``
    -- the message says what it is to. ``until`` -- of a party that was deleted."""

    __tablename__ = "asks"
    __table_args__ = (
        Index("asks_of_party", "party_id"),
        Index("asks_due", "again_at"),
    )

    offer_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID]
    host_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", name="asks_host_id")
    )
    what: Mapped[str]
    about: Mapped[dict[str, str]] = mapped_column(JSONB)
    file: Mapped[str | None]
    wanted: Mapped[int]
    sent: Mapped[int]
    key: Mapped[str | None]
    looks: Mapped[int]
    message: Mapped[str | None]
    again_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Letter(Base):
    """An event for comms, written in the transaction of what led to it and sent after
    it (``app/guests/post.py``), in the order of ``id``. One that is sent is deleted.
    ``until`` -- too late to send it then."""

    __tablename__ = "letters"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event: Mapped[str]
    data: Mapped[dict[str, object]] = mapped_column(JSONB)
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Feed(Base):
    """The one row of how far the feed of comms is read; its lock is that of the
    reading (``app/guests/feed.py``)."""

    __tablename__ = "feed"
    __table_args__ = (CheckConstraint("id = 1", name="feed_one"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    cursor: Mapped[str | None]


class EventSeen(Base):
    """An event of the feed that is acted on: its number, and nothing of what it was."""

    __tablename__ = "events_seen"
    __table_args__ = (Index("events_seen_at", "at"),)

    event_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
