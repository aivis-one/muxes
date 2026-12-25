"""The queue of a party.

A track measured before this step has no place in it: the product has no server yet,
and nothing is filled in for what there was.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _of(table: str) -> sa.ForeignKey:
    return sa.ForeignKey(f"{table}.id", ondelete="CASCADE")


def upgrade() -> None:
    op.add_column(
        "parties",
        sa.Column("version", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.add_column(
        "parties", sa.Column("mix", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_table(
        "turns",
        sa.Column("track_id", sa.Uuid(), _of("tracks"), primary_key=True),
        sa.Column("party_id", sa.Uuid(), _of("parties"), nullable=False),
        sa.Column("play", sa.Uuid(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=False),
        sa.Column("heard", sa.Boolean(), nullable=False),
        sa.UniqueConstraint(
            "party_id",
            "place",
            name="turns_place",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.UniqueConstraint("play", name="turns_play"),
    )
    op.create_table(
        "playing",
        sa.Column("party_id", sa.Uuid(), _of("parties"), primary_key=True),
        sa.Column("play", sa.Uuid(), nullable=False),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("artist", sa.String(), nullable=False),
        sa.Column("sound_from", sa.Float(), nullable=False),
        sa.Column("sound_to", sa.Float(), nullable=False),
        sa.Column("loudness", sa.Float(), nullable=False),
        sa.Column("skip", sa.Boolean(), nullable=False),
        sa.CheckConstraint("sound_to > sound_from", name="playing_sound"),
    )


def downgrade() -> None:
    op.drop_table("playing")
    op.drop_table("turns")
    op.drop_column("parties", "mix")
    op.drop_column("parties", "version")
