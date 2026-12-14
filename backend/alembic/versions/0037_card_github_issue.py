"""task_cards.github_issue_number: optional GitHub issue number on cards (ADR ebeccf26-D1, RF-01, RNF-01)

Adds nullable `github_issue_number` (Integer, NULL for all existing cards) to `task_cards` using
`batch_alter_table`. No index and no CHECK constraint; positive-integer validation lives in the
Pydantic REST schemas. Downgrade drops the column.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("github_issue_number", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("github_issue_number")
