"""usage_records (project_id, occurred_at) index, for the call groups of a project in a period
(registro de chamadas de agente, D8)

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-05
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_usage_records_project_id_occurred_at", "usage_records", ["project_id", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_usage_records_project_id_occurred_at", table_name="usage_records")
