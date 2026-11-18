"""clone confirmation: cards waiting for a clone (epic 3a00a718, D2, D4)

1. The partial unique index of `clone_requests` also covers `awaiting_confirmation`: a request opened by a
   dispatch without the clone is active from its creation, so the items that follow share it (RF-21).
2. `task_cards.status` is a VARCHAR (no native enum): `waiting_clone` needs no schema change.

Downgrade: requests still waiting for a confirmation become `refused` and cards in `waiting_clone` go back
to `queued`, the statuses the previous revision knows.

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_CLONE = sa.text("status IN ('awaiting_confirmation', 'pending', 'cloning')")
PREVIOUS_ACTIVE_CLONE = sa.text("status IN ('pending', 'cloning')")


def _recreate_index(where: sa.TextClause) -> None:
    op.drop_index("uq_clone_requests_active", table_name="clone_requests")
    op.create_index(
        "uq_clone_requests_active",
        "clone_requests",
        ["project_id", "runner_id"],
        unique=True,
        sqlite_where=where,
        postgresql_where=where,
    )


def upgrade() -> None:
    _recreate_index(ACTIVE_CLONE)


def downgrade() -> None:
    op.execute("UPDATE clone_requests SET status = 'refused' WHERE status = 'awaiting_confirmation'")
    op.execute("UPDATE task_cards SET status = 'queued' WHERE status = 'waiting_clone'")
    _recreate_index(PREVIOUS_ACTIVE_CLONE)
