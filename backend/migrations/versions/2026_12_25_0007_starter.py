"""The starter set: its files, what is said of it, and the tracks taken of it.

Down: the tracks of the set go from the parties, and its files are left over: the
worker of the code before deletes them.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SET = "f3b1c0de-5e7a-4c11-9a5d-0d15c0ba11ad"


def upgrade() -> None:
    op.create_table(
        "starter_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("artist", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("license", sa.String(), nullable=False),
        sa.Column("license_url", sa.String(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.Column("loudness", sa.Float(), nullable=False),
        sa.Column("sound_from", sa.Float(), nullable=False),
        sa.Column("sound_to", sa.Float(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=True),
        sa.UniqueConstraint("sha256", name="starter_files_once"),
        sa.CheckConstraint(
            "source LIKE 'https://%' AND license_url LIKE 'https://%'",
            name="starter_files_addresses",
        ),
        sa.CheckConstraint(
            "title <> '' AND artist <> '' AND license <> ''",
            name="starter_files_texts",
        ),
    )
    said = op.create_table(
        "starter",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("said", sa.ARRAY(sa.String()), nullable=False),
        sa.CheckConstraint("id = 1", name="starter_one"),
    )
    op.bulk_insert(said, [{"id": 1, "said": []}])
    op.add_column("tracks", sa.Column("starter_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "tracks_starter_id", "tracks", "starter_files", ["starter_id"], ["id"]
    )
    op.create_check_constraint(
        "tracks_starter",
        "tracks",
        "starter_id IS NULL OR "
        "(until IS NULL AND coalesce(verdict IN ('ok', 'unplayable'), false))",
    )
    op.create_index(
        "tracks_of_starter",
        "tracks",
        ["starter_id"],
        postgresql_where=sa.text("starter_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM tracks WHERE starter_id IS NOT NULL")
    op.execute(
        "INSERT INTO leftovers (track_id, party_id, not_before) "  # noqa: S608
        f"SELECT id, '{SET}', now() FROM starter_files"
    )
    op.drop_index("tracks_of_starter", "tracks")
    op.drop_constraint("tracks_starter", "tracks")
    op.drop_constraint("tracks_starter_id", "tracks")
    op.drop_column("tracks", "starter_id")
    op.drop_table("starter")
    op.drop_table("starter_files")
