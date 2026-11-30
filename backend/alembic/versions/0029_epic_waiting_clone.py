"""epics waiting for the project's clone (epic 3a00a718, D2, D15)

Adds `epics.waiting_clone_at` (null while the epic's job is not waiting for a clone): a job queued for a
project none of the requester's machines has cloned is marked here and kept out of the slot queue, while
`job_queued_at` stays as it is, so the epic keeps its place in the FIFO.

`discover_turns.status` is a VARCHAR with the enum value: `waiting_clone` needs no schema change (D5).

Downgrade drops the column; the waiting epics keep their `job_queued_at` and go back to `queued` in the
previous revision.

Revision ID: 0029
Revises: 0028
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("epics") as batch:
        batch.add_column(sa.Column("waiting_clone_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("epics") as batch:
        batch.drop_column("waiting_clone_at")
