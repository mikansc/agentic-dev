"""project_repositories: repository links of a project (epic 1e9a218d, D1).

Each existing project becomes one active link with the same UUID, carrying its repository URL,
branch, setup command and ADR directory. The four repository columns leave `projects`.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-20
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GITHUB_URL_RE = re.compile(
    r"^(?:https://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)


def _slug(url: str) -> str:
    match = _GITHUB_URL_RE.match((url or "").strip())
    if match is not None:
        return f"{match.group(1)}/{match.group(2)}".lower()
    return (url or "").strip().lower()


def _columns(table: str) -> set[str]:
    return {row[1] for row in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    op.create_table(
        "project_repositories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repo_url", sa.String(500), nullable=False),
        sa.Column("repo_slug", sa.String(500), nullable=False),
        sa.Column("alias", sa.String(200), nullable=True),
        sa.Column("default_branch", sa.String(200), nullable=False, server_default="main"),
        sa.Column("worktree_setup_command", sa.Text(), nullable=True),
        sa.Column("adr_dir", sa.String(200), nullable=False, server_default="docs/adr"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unlinked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unlinked_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_project_repositories_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["unlinked_by_id"], ["users.id"], name=op.f("fk_project_repositories_unlinked_by_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_repositories")),
    )
    op.create_index(op.f("ix_project_repositories_project_id"), "project_repositories", ["project_id"])
    op.create_index(
        "uq_project_repositories_project_slug",
        "project_repositories",
        ["project_id", "repo_slug"],
        unique=True,
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_project_repositories_active_alias "
        "ON project_repositories (project_id, lower(alias)) "
        "WHERE unlinked_at IS NULL AND alias IS NOT NULL"
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, repo_url, default_branch, worktree_setup_command, adr_dir, created_at, updated_at "
            "FROM projects"
        )
    ).mappings().all()
    for row in rows:
        bind.execute(
            sa.text(
                "INSERT INTO project_repositories "
                "(id, project_id, repo_url, repo_slug, alias, default_branch, worktree_setup_command, adr_dir, "
                " position, unlinked_at, unlinked_by_id, created_at, updated_at) "
                "VALUES (:id, :project_id, :repo_url, :repo_slug, NULL, :default_branch, :setup, :adr_dir, "
                " 0, NULL, NULL, :created_at, :updated_at)"
            ),
            {
                "id": row["id"],
                "project_id": row["id"],
                "repo_url": row["repo_url"],
                "repo_slug": _slug(row["repo_url"]),
                "default_branch": row["default_branch"],
                "setup": row["worktree_setup_command"],
                "adr_dir": row["adr_dir"] or "docs/adr",
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            },
        )

    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_column("adr_dir")
        batch_op.drop_column("worktree_setup_command")
        batch_op.drop_column("default_branch")
        batch_op.drop_column("repo_url")


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(sa.Column("repo_url", sa.String(500), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("default_branch", sa.String(200), nullable=False, server_default="main"))
        batch_op.add_column(sa.Column("worktree_setup_command", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("adr_dir", sa.String(200), nullable=False, server_default="docs/adr"))

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT project_id, repo_url, default_branch, worktree_setup_command, adr_dir "
            "FROM project_repositories ORDER BY project_id, position, created_at, id"
        )
    ).mappings().all()
    restored: set[object] = set()
    for row in rows:
        if row["project_id"] in restored:
            continue
        restored.add(row["project_id"])
        bind.execute(
            sa.text(
                "UPDATE projects SET repo_url = :repo_url, default_branch = :default_branch, "
                "worktree_setup_command = :setup, adr_dir = :adr_dir WHERE id = :id"
            ),
            {
                "id": row["project_id"],
                "repo_url": row["repo_url"],
                "default_branch": row["default_branch"],
                "setup": row["worktree_setup_command"],
                "adr_dir": row["adr_dir"] or "docs/adr",
            },
        )

    op.drop_index("uq_project_repositories_active_alias", table_name="project_repositories")
    op.drop_index("uq_project_repositories_project_slug", table_name="project_repositories")
    op.drop_index(op.f("ix_project_repositories_project_id"), table_name="project_repositories")
    op.drop_table("project_repositories")
