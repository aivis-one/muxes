"""The party, the border of everything in the product."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Party(Base):
    """A party of one owner. ``zone`` is where it is held: its hours are entered and
    shown by the clock of that place, and kept as moments.

    Whether it is to come, going on or over is told by the time and kept nowhere.

    ``attempt`` is the page's name for one press of "Create": a request sent again,
    its answer lost, finds the party it has made. Unique for the owner alone, so
    nobody learns by it of a party that is another's. The index of it serves the
    list of an owner too.

    ``look`` and ``light`` are names of ``app/parties/looks.py``.

    ``version`` is of what the screen is shown, and only grows; ``mix`` -- how many
    times the queue was shuffled (``app/queue``). ``stage`` -- the number of the screen
    that plays, ``stage_attempt`` -- by which press it was taken (``app/screens``)."""

    __tablename__ = "parties"
    __table_args__ = (
        UniqueConstraint("owner_id", "attempt", name="parties_attempt"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="parties_name"),
        CheckConstraint(
            "ends_at - starts_at BETWEEN interval '1 hour' AND interval '24 hours'",
            name="parties_length",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    zone: Mapped[str]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempt: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(BigInteger, server_default="0")
    mix: Mapped[int] = mapped_column(server_default="0")
    stage: Mapped[int] = mapped_column(server_default="0")
    stage_attempt: Mapped[uuid.UUID | None]
    look: Mapped[str] = mapped_column(server_default="new-year")
    light: Mapped[str] = mapped_column(server_default="show")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
