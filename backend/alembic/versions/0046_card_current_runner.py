"""task_cards: machine and protocol that own the current job (v15 reconnect grace across restarts)

Persists the machine and protocol of the in-flight job so startup recovery only keeps v15 jobs in the
reconnect grace and expires the kept records when that machine reconnects without claiming them. Both
columns are nullable and have no backfill: a running job left by an older backend has unknown owner and
protocol and fails immediately, as before v15.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("task_cards", sa.Column("current_runner_id", sa.Uuid(), nullable=True))
    op.add_column("task_cards", sa.Column("current_runner_protocol_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("task_cards", "current_runner_protocol_version")
    op.drop_column("task_cards", "current_runner_id")
