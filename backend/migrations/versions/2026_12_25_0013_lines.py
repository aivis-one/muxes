"""The lines a language model writes for the fly: how she speaks at a party, the lines
on their way to the screen, the journal of those that are paid for, the count of the
answers; and when what sounds was heard last.

Down: the journal is gone with the rest.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-25
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import SchemaItem

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OF_PARTY = ("edge", "pace", "asked", "asked_at")


def _moment(name: str, *, nullable: bool) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _usage() -> list[SchemaItem]:
    return [
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_cached", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("cost", sa.Numeric(), nullable=True),
    ]


def upgrade() -> None:
    for name in ("edge", "pace"):
        op.add_column(
            "parties",
            sa.Column(name, sa.String(), server_default="usual", nullable=False),
        )
    op.add_column(
        "parties", sa.Column("asked", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("parties", _moment("asked_at", nullable=True))
    op.add_column("playing", _moment("heard_at", nullable=True))
    op.create_table(
        "lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "party_id",
            sa.Uuid(),
            sa.ForeignKey("parties.id", ondelete="CASCADE", name="lines_party_id"),
            nullable=False,
        ),
        sa.Column("play", sa.Uuid(), nullable=False),
        sa.Column("section", sa.String(), nullable=False),
        sa.Column("edge", sa.String(), nullable=False),
        sa.Column("bold", sa.Boolean(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        _moment("asked_at", nullable=False),
        _moment("shown_at", nullable=True),
        sa.Column("text", sa.String(), nullable=True),
        *_usage(),
        sa.CheckConstraint(
            "stage IN ('asked', 'ready', 'shown', 'lost')", name="lines_stage"
        ),
        sa.CheckConstraint(
            "(stage IN ('asked', 'lost')) = (text IS NULL)", name="lines_text"
        ),
        sa.CheckConstraint(
            "(stage = 'shown') = (shown_at IS NOT NULL)", name="lines_at"
        ),
    )
    op.create_index("lines_of_party", "lines", ["party_id"])
    op.create_table(
        "interactives",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", name="interactives_owner_id"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        *_usage(),
        _moment("at", nullable=False),
        sa.CheckConstraint("price >= 0", name="interactives_price"),
    )
    op.create_index("interactives_of_party", "interactives", ["party_id"])
    op.create_index("interactives_of_owner", "interactives", ["owner_id"])
    op.create_table(
        "outcomes",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("what", sa.String(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    for table in ("outcomes", "interactives", "lines"):
        op.drop_table(table)
    op.drop_column("playing", "heard_at")
    for name in OF_PARTY:
        op.drop_column("parties", name)
