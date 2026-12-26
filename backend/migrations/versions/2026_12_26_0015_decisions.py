"""The host decides on what the guests offer: the message about each offer, the order
the host said yes in, and whether the bot may write to the host.

Down: a decision that was made is not known any more. An offer the host declined or that
is in the queue is as one that came to nothing, and one that waits says no reason.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = "'waiting', 'asking', 'copying', 'landed', 'taken', 'failed'"


def _moment(name: str, **more: object) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), **more)  # type: ignore[arg-type]


def _rules(statuses: str, why: str) -> None:
    op.drop_constraint("offers_status", "offers")
    op.drop_constraint("offers_why", "offers")
    op.create_check_constraint("offers_status", "offers", f"status IN ({statuses})")
    op.create_check_constraint("offers_why", "offers", why)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("bot_lost", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "parties",
        sa.Column("takes_offers", sa.Boolean(), server_default="true", nullable=False),
    )
    op.add_column("turns", sa.Column("asked", sa.Integer(), nullable=True))
    op.add_column("offers", sa.Column("asked", sa.Integer(), nullable=True))
    _rules(
        f"{BEFORE}, 'queued', 'declined'",
        "CASE status WHEN 'failed' THEN why IS NOT NULL "
        "WHEN 'waiting' THEN true ELSE why IS NULL END",
    )
    op.create_index("offers_of_track", "offers", ["track_id"])
    op.create_table(
        "asks",
        sa.Column("offer_id", sa.Uuid(), primary_key=True),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column(
            "host_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", name="asks_host_id"),
            nullable=False,
        ),
        sa.Column("what", sa.String(), nullable=False),
        sa.Column("about", JSONB(), nullable=False),
        sa.Column("file", sa.String(), nullable=True),
        sa.Column("wanted", sa.Integer(), nullable=False),
        sa.Column("sent", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=True),
        sa.Column("looks", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(), nullable=True),
        _moment("again_at", nullable=True),
        _moment("until", nullable=True),
    )
    op.create_index("asks_of_party", "asks", ["party_id"])
    op.create_index("asks_due", "asks", ["again_at"])


def downgrade() -> None:
    op.drop_table("asks")
    op.drop_index("offers_of_track", "offers")
    op.execute("UPDATE offers SET why = NULL WHERE status = 'waiting'")
    op.execute(
        "UPDATE offers SET why = status, status = 'failed' "
        "WHERE status IN ('queued', 'declined')"
    )
    _rules(BEFORE, "(status = 'failed') = (why IS NOT NULL)")
    op.drop_column("offers", "asked")
    op.drop_column("turns", "asked")
    op.drop_column("parties", "takes_offers")
    op.drop_column("users", "bot_lost")
