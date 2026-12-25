"""The music of the parties.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tracks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("party_id", sa.Uuid(), sa.ForeignKey("parties.id"), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("artist", sa.String(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("party_id", "sha256", name="tracks_once"),
        sa.CheckConstraint("size BETWEEN 1 AND 52428800", name="tracks_size"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="tracks_sha256"),
        sa.CheckConstraint(
            "char_length(title) <= 200 AND char_length(artist) <= 200",
            name="tracks_texts",
        ),
        sa.CheckConstraint("seconds > 0 AND seconds <= 86400", name="tracks_seconds"),
        sa.CheckConstraint("claimed OR until IS NOT NULL", name="tracks_claimed"),
    )
    op.create_table(
        "leftovers",
        sa.Column("track_id", sa.Uuid(), primary_key=True),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("leftovers")
    op.drop_table("tracks")
