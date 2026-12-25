"""agent_actions: agents.actions and agents.rollout_summary (epic 1cc2aba3, D4/D12/D13)

1. Adds `agents.actions` (JSON, NOT NULL, default `[]`): the MCP operations the agent selected. Existing
   agents start with an empty selection.
2. Adds `agents.rollout_summary` (JSON, nullable): the outcome of the rollout that fills the selection, read only.

There is no backfill. Downgrade drops both columns and their values are lost.

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("actions", JSON_TYPE, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("rollout_summary", JSON_TYPE, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.drop_column("rollout_summary")
        batch.drop_column("actions")
