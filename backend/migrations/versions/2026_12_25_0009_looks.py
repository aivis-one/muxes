"""How a party looks on the screen: a new one's is what the show begins with.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name, first in (("look", "new-year"), ("light", "show")):
        op.add_column(
            "parties",
            sa.Column(name, sa.String(), server_default=first, nullable=False),
        )


def downgrade() -> None:
    op.drop_column("parties", "light")
    op.drop_column("parties", "look")
