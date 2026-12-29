"""agent_tags: global tag catalog and agent links (epic b88e5fc2, D1)

Creates `agent_tags` (instance-wide, no `project_id`; `name_key` is unique) and `agent_tag_links` (composite primary
key `(agent_id, tag_id)`, both foreign keys `ON DELETE CASCADE`, index on `tag_id`). Existing agents and presets
start without tags; nothing is backfilled and the execution fields and versions of the agents are untouched.

Downgrade drops both tables and the tags are lost.

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_tags",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("name_key", sa.String(40), nullable=False),
        sa.Column("color", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("name_key", name="uq_agent_tags_name_key"),
    )
    op.create_table(
        "agent_tag_links",
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.Uuid(), sa.ForeignKey("agent_tags.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_agent_tag_links_tag_id", "agent_tag_links", ["tag_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_tag_links_tag_id", table_name="agent_tag_links")
    op.drop_table("agent_tag_links")
    op.drop_table("agent_tags")
