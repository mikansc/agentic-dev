"""card_repository: each card targets one repository link, a board may have a default one (epic 1e9a218d, D7, D8).

Adds `task_cards.repository_id` (FK without cascade) and `kanban_boards.default_repository_id`. Every existing
card but the epic's controller (`type = 'epic'`) gets the project's legacy link: the first link by the order
0050 uses, the active one first. A CHECK then refuses a card without a repository unless it is the controller.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CARD_REPOSITORY_CHECK = "type = 'epic' OR repository_id IS NOT NULL"


def upgrade() -> None:
    bind = op.get_bind()

    with op.batch_alter_table("task_cards") as batch_op:
        batch_op.add_column(sa.Column("repository_id", sa.Uuid(), nullable=True))
    with op.batch_alter_table("kanban_boards") as batch_op:
        batch_op.add_column(sa.Column("default_repository_id", sa.Uuid(), nullable=True))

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
                "UPDATE task_cards SET repository_id = :repo_id WHERE project_id = :project_id AND type <> 'epic'"
            ),
            {"repo_id": repo_id, "project_id": project_id},
        )
    # Every project got a link in 0049; a card still without one has no project link to point to (D19) and
    # would break the CHECK. It becomes visible in the logs instead of failing the whole upgrade silently.
    orphans = bind.execute(
        sa.text("SELECT count(*) FROM task_cards WHERE repository_id IS NULL AND type <> 'epic'")
    ).scalar_one()
    if orphans:
        raise RuntimeError(
            f"{orphans} card(s) belong to projects without a repository link; link a repository before upgrading"
        )

    with op.batch_alter_table("task_cards") as batch_op:
        batch_op.create_foreign_key(
            op.f("fk_task_cards_repository_id_project_repositories"),
            "project_repositories",
            ["repository_id"],
            ["id"],
        )
        batch_op.create_index(op.f("ix_task_cards_repository_id"), ["repository_id"])
        batch_op.create_check_constraint(op.f("ck_task_cards_repository_unless_epic"), CARD_REPOSITORY_CHECK)
    with op.batch_alter_table("kanban_boards") as batch_op:
        batch_op.create_foreign_key(
            op.f("fk_kanban_boards_default_repository_id_project_repositories"),
            "project_repositories",
            ["default_repository_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("kanban_boards") as batch_op:
        batch_op.drop_constraint(
            op.f("fk_kanban_boards_default_repository_id_project_repositories"), type_="foreignkey"
        )
        batch_op.drop_column("default_repository_id")
    with op.batch_alter_table("task_cards") as batch_op:
        batch_op.drop_constraint(op.f("ck_task_cards_repository_unless_epic"), type_="check")
        batch_op.drop_index(op.f("ix_task_cards_repository_id"))
        batch_op.drop_constraint(op.f("fk_task_cards_repository_id_project_repositories"), type_="foreignkey")
        batch_op.drop_column("repository_id")
