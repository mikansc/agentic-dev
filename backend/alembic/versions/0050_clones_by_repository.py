"""clones_by_repository: key clone_requests and runner_repo_stats by repository_id (epic 1e9a218d, D5/D12).

Adds `repository_id` and `batch_id` to `clone_requests` with partial unique index `(repository_id, runner_id)`,
and recreates `runner_repo_stats` with primary key `(runner_id, repository_id)`.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_CLONE = sa.text("status IN ('awaiting_confirmation', 'pending', 'cloning')")


def upgrade() -> None:
    bind = op.get_bind()

    # 1. clone_requests: add repository_id and batch_id, backfill from project_repositories, swap unique index.
    with op.batch_alter_table("clone_requests") as batch_op:
        batch_op.add_column(sa.Column("repository_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("batch_id", sa.Uuid(), nullable=True))

    first_links = bind.execute(
        sa.text(
            "SELECT id, project_id FROM project_repositories "
            "ORDER BY project_id, CASE WHEN unlinked_at IS NULL THEN 0 ELSE 1 END, position, created_at, id"
        )
    ).mappings().all()
    repo_by_project: dict[object, object] = {}
    for row in first_links:
        repo_by_project.setdefault(row["project_id"], row["id"])

    for project_id, repo_id in repo_by_project.items():
        bind.execute(
            sa.text("UPDATE clone_requests SET repository_id = :repo_id WHERE project_id = :project_id"),
            {"repo_id": repo_id, "project_id": project_id},
        )
    # Any orphaned rows without a repository link cannot satisfy NOT NULL; delete them cleanly.
    bind.execute(sa.text("DELETE FROM clone_requests WHERE repository_id IS NULL"))

    op.drop_index("uq_clone_requests_active", table_name="clone_requests")
    with op.batch_alter_table("clone_requests") as batch_op:
        batch_op.alter_column("repository_id", nullable=False)
        batch_op.create_foreign_key(
            op.f("fk_clone_requests_repository_id_project_repositories"),
            "project_repositories",
            ["repository_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index(op.f("ix_clone_requests_repository_id"), ["repository_id"])
        batch_op.create_index(op.f("ix_clone_requests_batch_id"), ["batch_id"])
    op.create_index(
        "uq_clone_requests_active",
        "clone_requests",
        ["repository_id", "runner_id"],
        unique=True,
        sqlite_where=ACTIVE_CLONE,
        postgresql_where=ACTIVE_CLONE,
    )

    # 2. runner_repo_stats: replace PK (runner_id, project_id) with (runner_id, repository_id).
    op.create_table(
        "runner_repo_stats_new",
        sa.Column("runner_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("worktrees_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dirty", sa.Boolean(), nullable=True),
        sa.Column("branch", sa.String(255), nullable=True),
        sa.Column("clone_path", sa.String(1000), nullable=True),
        sa.Column("removed_externally_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removal_reason", sa.String(40), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["runner_id"], ["runners.id"], name=op.f("fk_runner_repo_stats_runner_id_runners"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["project_repositories.id"],
            name=op.f("fk_runner_repo_stats_repository_id_project_repositories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("runner_id", "repository_id", name="pk_runner_repo_stats_new"),
    )
    old_stats = bind.execute(sa.text("SELECT * FROM runner_repo_stats")).mappings().all()
    for stat in old_stats:
        repo_id = repo_by_project.get(stat["project_id"])
        if repo_id is None:
            continue
        bind.execute(
            sa.text(
                "INSERT INTO runner_repo_stats_new "
                "(runner_id, repository_id, size_bytes, worktrees_size_bytes, measured_at, dirty, branch, "
                " clone_path, removed_externally_at, removal_reason, last_used_at) "
                "VALUES (:runner_id, :repository_id, :size_bytes, :worktrees_size_bytes, :measured_at, :dirty, "
                " :branch, :clone_path, :removed_externally_at, :removal_reason, :last_used_at)"
            ),
            {
                "runner_id": stat["runner_id"],
                "repository_id": repo_id,
                "size_bytes": stat["size_bytes"],
                "worktrees_size_bytes": stat["worktrees_size_bytes"],
                "measured_at": stat["measured_at"],
                "dirty": stat["dirty"],
                "branch": stat["branch"],
                "clone_path": stat["clone_path"],
                "removed_externally_at": stat["removed_externally_at"],
                "removal_reason": stat["removal_reason"],
                "last_used_at": stat["last_used_at"],
            },
        )
    op.drop_table("runner_repo_stats")
    op.rename_table("runner_repo_stats_new", "runner_repo_stats")
    # PostgreSQL scopes PK index names to the schema, so the temp table must use a distinct name until drop/rename.
    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE runner_repo_stats RENAME CONSTRAINT pk_runner_repo_stats_new TO pk_runner_repo_stats"
        )


def downgrade() -> None:
    bind = op.get_bind()

    links = bind.execute(sa.text("SELECT id, project_id FROM project_repositories")).mappings().all()
    project_by_repo = {row["id"]: row["project_id"] for row in links}

    op.create_table(
        "runner_repo_stats_old",
        sa.Column("runner_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("worktrees_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dirty", sa.Boolean(), nullable=True),
        sa.Column("branch", sa.String(255), nullable=True),
        sa.Column("clone_path", sa.String(1000), nullable=True),
        sa.Column("removed_externally_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removal_reason", sa.String(40), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["runner_id"], ["runners.id"], name=op.f("fk_runner_repo_stats_runner_id_runners"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_runner_repo_stats_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("runner_id", "project_id", name="pk_runner_repo_stats_old"),
    )
    stats = bind.execute(sa.text("SELECT * FROM runner_repo_stats")).mappings().all()
    seen: set[tuple[object, object]] = set()
    for stat in stats:
        project_id = project_by_repo.get(stat["repository_id"])
        if project_id is None or (stat["runner_id"], project_id) in seen:
            continue
        seen.add((stat["runner_id"], project_id))
        bind.execute(
            sa.text(
                "INSERT INTO runner_repo_stats_old "
                "(runner_id, project_id, size_bytes, worktrees_size_bytes, measured_at, dirty, branch, "
                " clone_path, removed_externally_at, removal_reason, last_used_at) "
                "VALUES (:runner_id, :project_id, :size_bytes, :worktrees_size_bytes, :measured_at, :dirty, "
                " :branch, :clone_path, :removed_externally_at, :removal_reason, :last_used_at)"
            ),
            {
                "runner_id": stat["runner_id"],
                "project_id": project_id,
                "size_bytes": stat["size_bytes"],
                "worktrees_size_bytes": stat["worktrees_size_bytes"],
                "measured_at": stat["measured_at"],
                "dirty": stat["dirty"],
                "branch": stat["branch"],
                "clone_path": stat["clone_path"],
                "removed_externally_at": stat["removed_externally_at"],
                "removal_reason": stat["removal_reason"],
                "last_used_at": stat["last_used_at"],
            },
        )
    op.drop_table("runner_repo_stats")
    op.rename_table("runner_repo_stats_old", "runner_repo_stats")
    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE runner_repo_stats RENAME CONSTRAINT pk_runner_repo_stats_old TO pk_runner_repo_stats"
        )

    # Deduplicate active clone_requests per (project_id, runner_id) before restoring old partial unique index.
    active_rows = bind.execute(
        sa.text(
            "SELECT id, project_id, runner_id FROM clone_requests "
            "WHERE status IN ('awaiting_confirmation', 'pending', 'cloning') "
            "ORDER BY created_at, id"
        )
    ).mappings().all()
    seen_active: set[tuple[object, object]] = set()
    for row in active_rows:
        key = (row["project_id"], row["runner_id"])
        if key in seen_active:
            bind.execute(
                sa.text("UPDATE clone_requests SET status = 'cancelled' WHERE id = :id"),
                {"id": row["id"]},
            )
        else:
            seen_active.add(key)

    op.drop_index("uq_clone_requests_active", table_name="clone_requests")
    with op.batch_alter_table("clone_requests") as batch_op:
        batch_op.drop_index(op.f("ix_clone_requests_batch_id"))
        batch_op.drop_index(op.f("ix_clone_requests_repository_id"))
        batch_op.drop_constraint(
            op.f("fk_clone_requests_repository_id_project_repositories"), type_="foreignkey"
        )
        batch_op.drop_column("batch_id")
        batch_op.drop_column("repository_id")
    op.create_index(
        "uq_clone_requests_active",
        "clone_requests",
        ["project_id", "runner_id"],
        unique=True,
        sqlite_where=ACTIVE_CLONE,
        postgresql_where=ACTIVE_CLONE,
    )
