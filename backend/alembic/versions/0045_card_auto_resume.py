"""task_cards: automatic resume after a runner disconnection

A card that lost its machine records when it happened (`runner_disconnected_at`) and how many automatic
resumes it already took (`auto_resume_attempts`), with the window that caps them
(`auto_resume_window_started_at`). `auto_resume_pending` marks a card requeued by an automatic resume
until its dispatch, so the drained job links the new runs as a retry of the interrupted ones. Existing
cards start with no disconnect time, zero attempts and no pending resume.
Downgrade drops the columns; the information is only useful while the feature runs.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "task_cards", sa.Column("runner_disconnected_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "task_cards",
        sa.Column("auto_resume_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "task_cards", sa.Column("auto_resume_window_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "task_cards",
        sa.Column("auto_resume_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("task_cards", "auto_resume_pending")
    op.drop_column("task_cards", "auto_resume_window_started_at")
    op.drop_column("task_cards", "auto_resume_attempts")
    op.drop_column("task_cards", "runner_disconnected_at")
