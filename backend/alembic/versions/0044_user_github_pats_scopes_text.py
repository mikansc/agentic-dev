"""user_github_pats.scopes: TEXT instead of VARCHAR(200)

The Classic token scopes were stored as a comma-joined list truncated to 200 characters, which could cut
a scope in half and make the GET return corrupted scopes. The column becomes TEXT and the service stores
the complete list; existing values are preserved as they are. Downgrade truncates values above 200
characters before restoring VARCHAR(200), because the shorter type cannot hold them.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("user_github_pats") as batch:
        batch.alter_column(
            "scopes",
            existing_type=sa.String(length=200),
            type_=sa.Text(),
            existing_nullable=True,
        )


def downgrade() -> None:
    # Lossy on purpose: VARCHAR(200) cannot hold longer lists, and PostgreSQL refuses the cast. Keep only
    # the complete scopes that fit; cutting mid-scope would store the corrupted list this revision fixes.
    # A single scope longer than the limit has no complete item to keep, so the value becomes NULL.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT user_id, scopes FROM user_github_pats WHERE length(scopes) > 200")
    ).fetchall()
    for user_id, scopes in rows:
        head = scopes[:200]
        cut = head.rfind(",")
        kept = head[:cut] if cut > 0 else None
        bind.execute(
            sa.text("UPDATE user_github_pats SET scopes = :scopes WHERE user_id = :user_id"),
            {"scopes": kept, "user_id": user_id},
        )
    with op.batch_alter_table("user_github_pats") as batch:
        batch.alter_column(
            "scopes",
            existing_type=sa.Text(),
            type_=sa.String(length=200),
            existing_nullable=True,
        )
