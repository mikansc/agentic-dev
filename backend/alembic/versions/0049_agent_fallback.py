"""agent fallback schema: agents.fallback_*, agent_runs.fallback_*, usage_records.attempt_index (epic f80aaa16, D1/D5).

1. Adds `agents.fallback_model_id` (nullable FK -> model_catalog.id, ON DELETE RESTRICT, indexed) and
   `agents.fallback_effort` (nullable String(20)). Existing agents stay with NULL in both columns.
2. Adds `agent_runs.fallback_info` (nullable JSON) and `agent_runs.fallback_primary_logs` (nullable Text).
3. Adds `usage_records.attempt_index` (Integer, NOT NULL, server_default 1) and replaces
   `uq_usage_records_agent_run_id` with `uq_usage_records_agent_run_attempt (agent_run_id, attempt_index)`.

On downgrade, rows with `attempt_index > 1` are unlinked (`agent_run_id = NULL`) before restoring
`uq_usage_records_agent_run_id` so consumption history is preserved.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

AGENTS_FALLBACK_FK = op.f("fk_agents_fallback_model_id_model_catalog")
AGENTS_FALLBACK_IX = "ix_agents_fallback_model_id"
USAGE_OLD_UQ = op.f("uq_usage_records_agent_run_id")
USAGE_NEW_UQ = "uq_usage_records_agent_run_attempt"


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("fallback_model_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("fallback_effort", sa.String(length=20), nullable=True))
        batch.create_foreign_key(
            AGENTS_FALLBACK_FK, "model_catalog", ["fallback_model_id"], ["id"], ondelete="RESTRICT"
        )
        batch.create_index(AGENTS_FALLBACK_IX, ["fallback_model_id"])

    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("fallback_info", JSON_TYPE, nullable=True))
        batch.add_column(sa.Column("fallback_primary_logs", sa.Text(), nullable=True))

    with op.batch_alter_table("usage_records") as batch:
        batch.add_column(sa.Column("attempt_index", sa.Integer(), nullable=False, server_default="1"))
        batch.drop_constraint(USAGE_OLD_UQ, type_="unique")
        batch.create_unique_constraint(USAGE_NEW_UQ, ["agent_run_id", "attempt_index"])


def downgrade() -> None:
    # Unlink fallback attempts before restoring the 1:1 unique constraint on agent_run_id.
    op.execute("UPDATE usage_records SET agent_run_id = NULL WHERE attempt_index > 1")
    with op.batch_alter_table("usage_records") as batch:
        batch.drop_constraint(USAGE_NEW_UQ, type_="unique")
        batch.create_unique_constraint(USAGE_OLD_UQ, ["agent_run_id"])
        batch.drop_column("attempt_index")

    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("fallback_primary_logs")
        batch.drop_column("fallback_info")

    with op.batch_alter_table("agents") as batch:
        batch.drop_index(AGENTS_FALLBACK_IX)
        batch.drop_constraint(AGENTS_FALLBACK_FK, type_="foreignkey")
        batch.drop_column("fallback_effort")
        batch.drop_column("fallback_model_id")
