# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/models.py (the person)
"""The people of the product and their sessions."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    """A person, made by the first sign-in and brought up to date by each next
    one. ``bot_access`` -- the bot may write to them: a yes stays, for comms says
    of one sign-in alone whether it gave the right; and whoever started the bot has
    given it too. ``bot_lost`` -- the last message to them did not come, for they
    blocked the bot, as far as anybody can tell: nothing is sent until they start it
    again."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("telegram_id > 0", name="users_telegram_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    first_name: Mapped[str | None]
    bot_access: Mapped[bool]
    bot_lost: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserSession(Base):
    """A session of a person, known by the SHA-256 of its token: the token itself
    is in the browser alone.

    It lies beside the person, so both are written at once, a sign-out stays when
    the power goes, and a restart of anything signs nobody out. Two things
    follow. A database restored from a copy has the sessions of that moment:
    one closed since is alive again, to the end of its term. And the sessions
    out of term of a person who never came back stay: a hundred bytes each,
    nobody clears them."""

    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
