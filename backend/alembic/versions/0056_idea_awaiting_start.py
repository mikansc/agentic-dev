"""idea awaiting start: discover_ideas.started_at, started_by_id, context_revision (epic a3d8de89, D1/D6).

Additive, without backfill. `status` is a VARCHAR, so the new `awaiting` value needs no DDL.

1. `discover_ideas.started_at` (nullable DateTime): null until the refinement starts.
2. `discover_ideas.started_by_id` (nullable FK -> users.id, ON DELETE SET NULL).
3. `discover_ideas.context_revision` (Integer, NOT NULL, server_default 0).

Existing ideas keep `started_at` NULL, which tells them apart from the ones created after this migration.
On downgrade, `awaiting` ideas would have an unknown status for the old code: they are moved to `refining`.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STARTED_BY_FK = op.f("fk_discover_ideas_started_by_id_users")


def upgrade() -> None:
    with op.batch_alter_table("discover_ideas") as batch:
        batch.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("started_by_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("context_revision", sa.Integer(), nullable=False, server_default="0"))
        batch.create_foreign_key(STARTED_BY_FK, "users", ["started_by_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.execute("UPDATE discover_ideas SET status = 'refining' WHERE status = 'awaiting'")
    with op.batch_alter_table("discover_ideas") as batch:
        batch.drop_constraint(STARTED_BY_FK, type_="foreignkey")
        batch.drop_column("context_revision")
        batch.drop_column("started_by_id")
        batch.drop_column("started_at")
