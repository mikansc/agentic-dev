"""optional_project_adrs: projects.write_adrs, epics.write_adrs and epic_repositories.adr_comment_* (epic 3d2480e6, D1)

1. Adds `projects.write_adrs` (Boolean, NOT NULL, server_default=true).
2. Adds `epics.write_adrs` (Boolean, nullable, default NULL) and backfills TRUE only on epics that already
   went through approval or preparation, keeping NULL on epics still in initial planning.
3. Adds nullable `adr_comment_status` (String(32)), `adr_comment_error` (Text), `adr_comment_id` (BigInteger)
   and `adr_comment_url` (Text) on `epic_repositories`.

Downgrade drops all added columns.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("write_adrs", sa.Boolean(), nullable=False, server_default=sa.true()))

    with op.batch_alter_table("epics") as batch:
        batch.add_column(sa.Column("write_adrs", sa.Boolean(), nullable=True))

    with op.batch_alter_table("epic_repositories") as batch:
        batch.add_column(sa.Column("adr_comment_status", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("adr_comment_error", sa.Text(), nullable=True))
        batch.add_column(sa.Column("adr_comment_id", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("adr_comment_url", sa.Text(), nullable=True))

    op.execute(
        sa.text(
            "UPDATE epics SET write_adrs = TRUE "
            "WHERE approved_at IS NOT NULL "
            "OR approved_revision IS NOT NULL "
            "OR status != 'planning' "
            "OR feature_branch IS NOT NULL "
            "OR cards_generated_revision IS NOT NULL "
            "OR EXISTS (SELECT 1 FROM epic_repositories WHERE epic_id = epics.id)"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("epic_repositories") as batch:
        batch.drop_column("adr_comment_url")
        batch.drop_column("adr_comment_id")
        batch.drop_column("adr_comment_error")
        batch.drop_column("adr_comment_status")

    with op.batch_alter_table("epics") as batch:
        batch.drop_column("write_adrs")

    with op.batch_alter_table("projects") as batch:
        batch.drop_column("write_adrs")
