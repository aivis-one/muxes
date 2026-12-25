"""The measure of the tracks.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    "tracks_verdict": "verdict IN ('ok', 'unplayable', 'silent', 'short', 'lost')",
    "tracks_measured": (
        "verdict IS DISTINCT FROM 'ok' OR coalesce(loudness > -70 "
        "AND sound_from >= 0 AND sound_to <= seconds "
        "AND sound_to - sound_from >= 5, false)"
    ),
    "tracks_tries": "tries >= 0",
}


def upgrade() -> None:
    for column in (
        sa.Column("verdict", sa.String(), nullable=True),
        sa.Column("again_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tries", sa.Integer(), server_default="0", nullable=False),
        sa.Column("loudness", sa.Float(), nullable=True),
        sa.Column("sound_from", sa.Float(), nullable=True),
        sa.Column("sound_to", sa.Float(), nullable=True),
    ):
        op.add_column("tracks", column)
    for name, rule in CHECKS.items():
        op.create_check_constraint(name, "tracks", rule)
    op.create_index(
        "tracks_waiting",
        "tracks",
        ["party_id"],
        postgresql_where=sa.text("verdict IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("tracks_waiting", "tracks")
    for name in CHECKS:
        op.drop_constraint(name, "tracks")
    for column in ("sound_to", "sound_from", "loudness", "tries", "again_at"):
        op.drop_column("tracks", column)
    op.drop_column("tracks", "verdict")
