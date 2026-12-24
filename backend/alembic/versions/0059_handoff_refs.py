"""handoff refs: card_handoffs.refs/agent_refs_status and agent_runs.consumed_handoff_chars (epic 3d19367b, D1).

Additive, without backfill: every new column is nullable, so handoffs and runs that predate it read as NULL.

1. `card_handoffs.refs` (nullable JSON): pointers to files, commits, PR and checks, outside `content`.
2. `card_handoffs.agent_refs_status` (nullable String(32)): `accepted` | `discarded` | `absent` | `recovered`.
3. `agent_runs.consumed_handoff_chars` (nullable Integer): size of the handoff the run consumed.

Downgrade drops the three columns, and the data in them.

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
    with op.batch_alter_table("card_handoffs") as batch:
        batch.add_column(sa.Column("refs", JSON_TYPE, nullable=True))
        batch.add_column(sa.Column("agent_refs_status", sa.String(length=32), nullable=True))
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("consumed_handoff_chars", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("consumed_handoff_chars")
    with op.batch_alter_table("card_handoffs") as batch:
        batch.drop_column("agent_refs_status")
        batch.drop_column("refs")
