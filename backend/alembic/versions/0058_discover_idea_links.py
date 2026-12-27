"""discover_idea_links: reference links attached to an awaiting idea as context (epic a3d8de89, D2/D5).

Additive, without backfill: ideas that predate it keep an empty list of links.

`url` is the address as typed (stripped) and `url_key` the same address with scheme and host in lower case, unique
per idea. Downgrade drops the table, and the links with it.

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "discover_idea_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("url_key", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["idea_id"], ["discover_ideas.id"], name=op.f("fk_discover_idea_links_idea_id_discover_ideas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_discover_idea_links_created_by_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_idea_links")),
        sa.UniqueConstraint("idea_id", "url_key"),
    )
    op.create_index(op.f("ix_discover_idea_links_idea_id"), "discover_idea_links", ["idea_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_discover_idea_links_idea_id"), table_name="discover_idea_links")
    op.drop_table("discover_idea_links")
