"""runner_repo_stats.clone_path: real folder of the clone on the machine (issue #256)

Adds a nullable column. The runner reports the folder it measured in REPO_STATS, which may differ from
`<root>/<repo>` when the user renamed it; rows written before this migration keep NULL and the API falls back
to the path computed from the root folder. No backfill.

Downgrade drops the column; its values are lost.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.add_column(sa.Column("clone_path", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.drop_column("clone_path")
