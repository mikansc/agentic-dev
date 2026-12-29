"""discover_turns fallback columns and per-attempt uniqueness on usage_records (epic 3d2a411e, D5).

1. Adds `discover_turns.fallback_info` (nullable JSON/JSONB) and `discover_turns.fallback_primary_logs`
   (nullable Text). Existing turns stay with NULL in both columns.
2. Replaces `uq_usage_records_discover_turn_id` with
   `uq_usage_records_discover_turn_attempt (discover_turn_id, attempt_index)`.

On downgrade, rows with `discover_turn_id IS NOT NULL AND attempt_index > 1` are unlinked
(`discover_turn_id = NULL`) before restoring `uq_usage_records_discover_turn_id` so consumption
history is preserved.

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

USAGE_OLD_UQ_NAME = "uq_usage_records_discover_turn_id"
USAGE_NEW_UQ = "uq_usage_records_discover_turn_attempt"


def upgrade() -> None:
    with op.batch_alter_table("discover_turns") as batch:
        batch.add_column(sa.Column("fallback_info", JSON_TYPE, nullable=True))
        batch.add_column(sa.Column("fallback_primary_logs", sa.Text(), nullable=True))

    with op.batch_alter_table("usage_records") as batch:
        batch.drop_constraint(op.f(USAGE_OLD_UQ_NAME), type_="unique")
        batch.create_unique_constraint(USAGE_NEW_UQ, ["discover_turn_id", "attempt_index"])


def downgrade() -> None:
    # Unlink fallback attempts before restoring the 1:1 unique constraint on discover_turn_id.
    op.execute("UPDATE usage_records SET discover_turn_id = NULL WHERE discover_turn_id IS NOT NULL AND attempt_index > 1")
    with op.batch_alter_table("usage_records") as batch:
        batch.drop_constraint(USAGE_NEW_UQ, type_="unique")
        batch.create_unique_constraint(op.f(USAGE_OLD_UQ_NAME), ["discover_turn_id"])

    with op.batch_alter_table("discover_turns") as batch:
        batch.drop_column("fallback_primary_logs")
        batch.drop_column("fallback_info")
