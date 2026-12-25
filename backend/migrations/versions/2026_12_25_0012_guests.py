"""The guests: the code of a party, who came by it, what they offer, what the bot is to
write to them, and how far the feed of comms is read.

Down: the guests and what they offered are gone. comms knows them still, and sends to
nobody by itself.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CODE = (
    "substr(translate(encode(sha256(gen_random_uuid()::text::bytea), 'base64'), "
    "'+/=', 'xyz'), 1, 12)"
)


def _moment(name: str, **more: object) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), **more)  # type: ignore[arg-type]


def upgrade() -> None:
    # Every party there is gets a code of its own: the default is asked for each row.
    op.add_column(
        "parties",
        sa.Column(
            "guest_code", sa.String(), server_default=sa.text(CODE), nullable=False
        ),
    )
    op.create_unique_constraint("parties_guest_code", "parties", ["guest_code"])
    op.create_table(
        "guests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(), nullable=True),
        _moment("came_at", nullable=True),
        _moment("seen_at", nullable=False),
        sa.Column("said", JSONB(), server_default="[]", nullable=False),
        sa.UniqueConstraint("telegram_id", name="guests_telegram_id"),
        sa.CheckConstraint("char_length(name) <= 20", name="guests_name"),
    )
    op.create_table(
        "offers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "party_id",
            sa.Uuid(),
            sa.ForeignKey("parties.id", name="offers_party_id"),
            nullable=False,
        ),
        sa.Column(
            "guest_id",
            sa.Uuid(),
            sa.ForeignKey("guests.id", name="offers_guest_id"),
            nullable=False,
        ),
        sa.Column("file", sa.String(), nullable=False),
        sa.Column("file_unique", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("artist", sa.String(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("why", sa.String(), nullable=True),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("copy_key", sa.String(), nullable=True),
        sa.Column("copies", sa.Integer(), server_default="0", nullable=False),
        _moment("again_at", nullable=True),
        sa.Column("track_id", sa.Uuid(), nullable=True),
        _moment("created_at", server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("copy_key", name="offers_copy_key"),
        sa.CheckConstraint(
            "status IN ('waiting', 'asking', 'copying', 'landed', 'taken', 'failed')",
            name="offers_status",
        ),
        sa.CheckConstraint(
            "status NOT IN ('asking', 'copying', 'landed') "
            "OR (file_id IS NOT NULL AND copy_key IS NOT NULL)",
            name="offers_under_way",
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (why IS NOT NULL)", name="offers_why"
        ),
    )
    op.create_index("offers_of_party", "offers", ["party_id"])
    op.create_index("offers_of_guest", "offers", ["guest_id"])
    # The same file is offered to a party once, while the first has not failed.
    op.create_index(
        "offers_once",
        "offers",
        ["party_id", "file_unique"],
        unique=True,
        postgresql_where=sa.text("status <> 'failed'"),
    )
    op.create_index(
        "offers_under_way",
        "offers",
        ["again_at"],
        postgresql_where=sa.text("status IN ('asking', 'copying', 'landed')"),
    )
    op.create_table(
        "letters",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        _moment("until", nullable=True),
    )
    feed = op.create_table(
        "feed",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("cursor", sa.String(), nullable=True),
        sa.CheckConstraint("id = 1", name="feed_one"),
    )
    op.bulk_insert(feed, [{"id": 1, "cursor": None}])
    op.create_table(
        "events_seen",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        _moment("at", server_default=sa.func.now(), nullable=False),
    )
    op.create_index("events_seen_at", "events_seen", ["at"])


def downgrade() -> None:
    for table in ("events_seen", "feed", "letters", "offers", "guests"):
        op.drop_table(table)
    op.drop_constraint("parties_guest_code", "parties")
    op.drop_column("parties", "guest_code")
