"""usage_repository: the repository link of each usage record (epic 1e9a218d, D18).

Adds `usage_records.repository_id` (FK SET NULL) and the index `(project_id, repository_id)`. Card executions
(`source = 'card'`) get their card's repository when the run and the card still exist, else the project's legacy
link: the first link by the order 0050–0053 use (the active one first). Discover, technical, card generation,
epic and backend records stay NULL: the project level (planning).

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    with op.batch_alter_table("usage_records") as batch_op:
        batch_op.add_column(sa.Column("repository_id", sa.Uuid(), nullable=True))

    bind.execute(
        sa.text(
            "UPDATE usage_records SET repository_id = ("
            "  SELECT tc.repository_id FROM agent_runs ar JOIN task_cards tc ON tc.id = ar.card_id"
            "  WHERE ar.id = usage_records.agent_run_id"
            ") WHERE source = 'card'"
        )
    )
    links = bind.execute(
        sa.text(
            "SELECT id, project_id FROM project_repositories "
            "ORDER BY project_id, CASE WHEN unlinked_at IS NULL THEN 0 ELSE 1 END, position, created_at, id"
        )
    ).mappings().all()
    legacy_by_project: dict[object, object] = {}
    for row in links:
        legacy_by_project.setdefault(row["project_id"], row["id"])
    for project_id, repo_id in legacy_by_project.items():
        bind.execute(
            sa.text(
                "UPDATE usage_records SET repository_id = :repo_id "
                "WHERE project_id = :project_id AND source = 'card' AND repository_id IS NULL"
            ),
            {"repo_id": repo_id, "project_id": project_id},
        )

    with op.batch_alter_table("usage_records") as batch_op:
        batch_op.create_foreign_key(
            op.f("fk_usage_records_repository_id_project_repositories"),
            "project_repositories",
            ["repository_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_usage_records_project_id_repository_id", ["project_id", "repository_id"])


def downgrade() -> None:
    with op.batch_alter_table("usage_records") as batch_op:
        batch_op.drop_index("ix_usage_records_project_id_repository_id")
        batch_op.drop_constraint(op.f("fk_usage_records_repository_id_project_repositories"), type_="foreignkey")
        batch_op.drop_column("repository_id")
