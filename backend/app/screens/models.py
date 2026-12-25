"""The passes of the screens (``app/screens/passes.py`` says what one is)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PassRow(Base):
    """``stage`` -- the last stage of the party that was held by this pass."""

    __tablename__ = "passes"

    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", ondelete="CASCADE"), index=True
    )
    made_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    stage: Mapped[int | None]
