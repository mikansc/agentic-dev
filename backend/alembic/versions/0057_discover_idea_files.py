"""discover_idea_files: Markdown files attached to an awaiting idea as context (epic a3d8de89, D2/D4).

Additive, without backfill: ideas that predate it keep an empty context.

`name_key` is the casefolded name, unique per idea; `char_count` counts code points and `byte_size` UTF-8 bytes.
Downgrade drops the table, and the attachments with it.

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "discover_idea_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("name_key", sa.String(length=765), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["idea_id"], ["discover_ideas.id"], name=op.f("fk_discover_idea_files_idea_id_discover_ideas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_discover_idea_files_created_by_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_idea_files")),
        sa.UniqueConstraint("idea_id", "name_key"),
    )
    op.create_index(op.f("ix_discover_idea_files_idea_id"), "discover_idea_files", ["idea_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_discover_idea_files_idea_id"), table_name="discover_idea_files")
    op.drop_table("discover_idea_files")
