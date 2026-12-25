"""The queue knows which in turn a track sounded, and not only that it did.

A party that goes on is not disturbed: the turns, their numbers and their places stay as
they are. Before this those heard stood by the time they sounded, unless they were
shuffled since, so the place tells it.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("turns", sa.Column("nth", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE turns SET nth = counted.nth FROM ("
        "SELECT track_id, row_number() OVER (PARTITION BY party_id ORDER BY place) nth "
        "FROM turns WHERE heard) counted WHERE turns.track_id = counted.track_id"
    )


def downgrade() -> None:
    op.drop_column("turns", "nth")
