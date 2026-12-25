"""The lines a model writes for the fly, the journal of those that are paid for, and the
count of what became of the answers."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Stage(StrEnum):
    """Where a line is. One the screen has no use for has no row any more."""

    ASKED = "asked"
    READY = "ready"
    SHOWN = "shown"
    LOST = "lost"
    """The answer was no good. It has no place, and stays while its playing is near, so
    that the model is not asked for the same for ever."""


class Line(Base):
    """A line, from the question to the model on. ``id`` is its number everywhere: the
    key of the request to comms, what the screen names, and the number of its record in
    the journal.

    ``play`` -- the playing it is for: of a ``track`` line, the one it announces; of any
    other, the one it is said over. ``section`` -- of the phrases it stands among.
    ``edge`` -- the party's as the model was asked.

    ``text`` is there while it may be shown, and then while it is one of the last the
    model is told of. It goes with the party, and when the party is closed."""

    __tablename__ = "lines"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('asked', 'ready', 'shown', 'lost')", name="lines_stage"
        ),
        CheckConstraint(
            "(stage IN ('asked', 'lost')) = (text IS NULL)", name="lines_text"
        ),
        CheckConstraint("(stage = 'shown') = (shown_at IS NOT NULL)", name="lines_at"),
        Index("lines_of_party", "party_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", ondelete="CASCADE", name="lines_party_id")
    )
    play: Mapped[uuid.UUID]
    section: Mapped[str]
    edge: Mapped[str]
    bold: Mapped[bool]
    stage: Mapped[str]
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    text: Mapped[str | None]
    model: Mapped[str | None]
    tokens_in: Mapped[int | None]
    tokens_cached: Mapped[int | None]
    tokens_out: Mapped[int | None]
    cost: Mapped[Decimal | None] = mapped_column(Numeric)


class Interactive(Base):
    """The journal: one row for each thing the owner of a party pays for, written once
    and never changed. It outlives the party, and has none of its words: no name, no
    track, no text.

    ``kind`` -- of a line on the screen, its section; ``price`` -- in interactives.
    ``cost`` -- what the product itself paid, in dollars, when the provider said so, and
    it is not for the owner; ``tokens_cached`` of ``tokens_in`` were read from the
    provider's cache."""

    __tablename__ = "interactives"
    __table_args__ = (
        CheckConstraint("price >= 0", name="interactives_price"),
        Index("interactives_of_party", "party_id"),
        Index("interactives_of_owner", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID]
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", name="interactives_owner_id")
    )
    kind: Mapped[str]
    price: Mapped[int]
    model: Mapped[str | None]
    tokens_in: Mapped[int | None]
    tokens_cached: Mapped[int | None]
    tokens_out: Mapped[int | None]
    cost: Mapped[Decimal | None] = mapped_column(Numeric)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Outcome(Base):
    """So many answers of a day came to ``what``: ``good``, or why one was thrown away
    (``app/mc/answer.py``). Numbers alone, of all the parties together."""

    __tablename__ = "outcomes"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    what: Mapped[str] = mapped_column(primary_key=True)
    count: Mapped[int]
