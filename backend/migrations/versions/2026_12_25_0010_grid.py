"""The beat grid of a track, and another file in the place of its first.

Down: the code before looks for a file under the number of its track. A file of the
starter set comes back by itself from its package; a track of a host whose file was
replaced has none there any more: it is told as lost, and is uploaded anew.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SET = "f3b1c0de-5e7a-4c11-9a5d-0d15c0ba11ad"
MEASURED = ("tracks", "starter_files")


def _size(most: int) -> None:
    op.drop_constraint("tracks_size", "tracks")
    op.create_check_constraint("tracks_size", "tracks", f"size BETWEEN 1 AND {most}")


def upgrade() -> None:
    for table in MEASURED:
        op.add_column(table, sa.Column("grid", JSONB(), nullable=True))
        op.add_column(table, sa.Column("grid_version", sa.Integer(), nullable=True))
        op.add_column(
            table,
            sa.Column("grid_again_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            table,
            sa.Column("grid_tries", sa.Integer(), server_default="0", nullable=False),
        )
        op.add_column(table, sa.Column("file_id", sa.Uuid(), nullable=True))
        op.add_column(table, sa.Column("exact", sa.Boolean(), nullable=True))
    _size(62914560)
    op.add_column("leftovers", sa.Column("was", sa.Uuid(), nullable=True))
    op.create_index(
        "leftovers_was",
        "leftovers",
        ["was"],
        postgresql_where=sa.text("was IS NOT NULL"),
    )
    said = op.create_table(
        "grid_words",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("said", sa.ARRAY(sa.String()), nullable=False),
        sa.CheckConstraint("id = 1", name="grid_words_one"),
    )
    op.bulk_insert(said, [{"id": 1, "said": []}])


def downgrade() -> None:
    op.execute(
        "INSERT INTO leftovers (track_id, party_id, not_before) "
        "SELECT file_id, party_id, now() FROM tracks WHERE file_id IS NOT NULL"
    )
    op.execute(
        "INSERT INTO leftovers (track_id, party_id, not_before) "  # noqa: S608
        f"SELECT file_id, '{SET}', now() FROM starter_files WHERE file_id IS NOT NULL"
    )
    # The package's own files come back under the first names: nothing deletes them.
    op.execute("DELETE FROM leftovers WHERE track_id IN (SELECT id FROM starter_files)")
    op.execute(
        "DELETE FROM turns WHERE track_id IN "
        "(SELECT id FROM tracks WHERE file_id IS NOT NULL)"
    )
    op.execute("UPDATE tracks SET verdict = 'lost' WHERE file_id IS NOT NULL")
    op.execute("UPDATE tracks SET size = least(size, 52428800)")
    op.drop_table("grid_words")
    op.drop_index("leftovers_was", "leftovers")
    op.drop_column("leftovers", "was")
    _size(52428800)
    for table in MEASURED:
        for column in (
            *("exact", "file_id", "grid_tries"),
            *("grid_again_at", "grid_version", "grid"),
        ):
            op.drop_column(table, column)
