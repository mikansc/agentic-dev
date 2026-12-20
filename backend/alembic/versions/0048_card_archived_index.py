"""task_cards partial index for the finalized-cards listing (D6, RNF-03).

The listing filters project_id + is_archived and orders by archived_at DESC, id DESC. A partial
index on (project_id, archived_at, id) WHERE is_archived serves the page and the date range without
an extra sort step. It also reads naturally in SQLite, which does not accept DESC NULLS LAST in an
index definition.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAME = "ix_task_cards_project_archived"


def upgrade() -> None:
    op.create_index(
        INDEX_NAME,
        "task_cards",
        ["project_id", "archived_at", "id"],
        unique=False,
        sqlite_where=sa.text("is_archived"),
        postgresql_where=sa.text("is_archived"),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="task_cards")
