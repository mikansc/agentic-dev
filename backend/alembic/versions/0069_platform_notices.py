"""platform_notices: pending platform instructions of a card (epic 04edd5a0, D8)

Additive and nullable with backfill: `task_cards.platform_notices` holds `[{kind, text}]` while a merge conflict is
open. Existing cards with `merge_conflict_at IS NOT NULL` outside `production` receive the merge-conflict notice
(frozen copy of `conflict_notice`). Downgrade drops the column.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
FINAL_KEY = "production"

task_cards = sa.table(
    "task_cards",
    sa.column("id", sa.Uuid()),
    sa.column("epic_id", sa.Uuid()),
    sa.column("repository_id", sa.Uuid()),
    sa.column("column", sa.String()),
    sa.column("merge_conflict_at", sa.DateTime(timezone=True)),
    sa.column("platform_notices", JSON_TYPE),
)
epics = sa.table(
    "epics",
    sa.column("id", sa.Uuid()),
    sa.column("feature_branch", sa.String()),
)
project_repositories = sa.table(
    "project_repositories",
    sa.column("id", sa.Uuid()),
    sa.column("alias", sa.String()),
    sa.column("repo_slug", sa.String()),
)


def _conflict_notice(branch: str, repository: str | None) -> dict[str, str]:
    where = f"`{branch}` de {repository}" if repository else f"`{branch}`"
    return {
        "kind": "merge_conflict",
        "text": (
            f"O merge do PR deste card na feature branch {where} teve conflito. "
            "Resolva o conflito: atualize o branch do card a partir dela."
        ),
    }


def _backfill_conflicts(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.select(
            task_cards.c.id,
            epics.c.feature_branch,
            project_repositories.c.alias,
            project_repositories.c.repo_slug,
        )
        .select_from(
            task_cards.outerjoin(epics, task_cards.c.epic_id == epics.c.id).outerjoin(
                project_repositories, task_cards.c.repository_id == project_repositories.c.id
            )
        )
        .where(
            task_cards.c.merge_conflict_at.is_not(None),
            task_cards.c.column != FINAL_KEY,
            task_cards.c.platform_notices.is_(None),
        )
    ).all()
    for card_id, feature_branch, alias, repo_slug in rows:
        branch = feature_branch or "da feature"
        repository = alias or repo_slug
        conn.execute(
            sa.update(task_cards)
            .where(task_cards.c.id == card_id)
            .values(platform_notices=[_conflict_notice(branch, repository)])
        )


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("platform_notices", JSON_TYPE, nullable=True))
    _backfill_conflicts(op.get_bind())


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("platform_notices")
