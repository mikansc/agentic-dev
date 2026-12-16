"""Add user_github_pats.token_type (PAT card, D2)

Migration 0039 created `user_github_pats` for the templates card. The PAT card adds the token type
(classic or fine-grained), which is not derivable from the other columns for every valid token.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_github_pats",
        sa.Column("token_type", sa.String(length=20), nullable=False, server_default="classic"),
    )


def downgrade() -> None:
    with op.batch_alter_table("user_github_pats") as batch:
        batch.drop_column("token_type")
