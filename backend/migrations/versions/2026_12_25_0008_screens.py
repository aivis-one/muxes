"""The screen of a party: its passes, its stage, the place in the track.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "passes",
        sa.Column("token_hash", sa.LargeBinary(), primary_key=True),
        sa.Column(
            "party_id",
            sa.Uuid(),
            sa.ForeignKey("parties.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "made_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("stage", sa.Integer(), nullable=True),
    )
    op.create_index("ix_passes_party_id", "passes", ["party_id"])
    op.add_column(
        "parties", sa.Column("stage", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("parties", sa.Column("stage_attempt", sa.Uuid(), nullable=True))
    op.add_column(
        "playing", sa.Column("second", sa.Float(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("playing", "second")
    op.drop_column("parties", "stage_attempt")
    op.drop_column("parties", "stage")
    op.drop_table("passes")
