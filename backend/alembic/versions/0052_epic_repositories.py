"""epic_repositories: the epic's preparation state and feature PR per affected repository (epic 1e9a218d, D11, D12).

Creates `epic_repositories` (unique per epic and repository link) and `epics.job_repository_id`. The feature PR
(`epics.feature_pr_url`, `feature_pr_state`) moves to the row of the project's legacy link, the first link by the
order 0049–0051 use (the active one first), and leaves `epics`. Epics with a feature branch, a feature PR, or a
preparation queued, running or failed get that row, with the state their preparation had:

- branch and no pending ADR update: `done/prepare`, `prepared_revision` = the approved revision;
- branch and an `update_adrs` job: `pending`, `running` or `failed` with `update_adrs`;
- no branch and a `prepare` job (or a failed preparation without one): `pending`, `running` or `failed/prepare`.

A queued or running `prepare`/`update_adrs` job points `job_repository_id` at that link. The downgrade puts the
first feature PR (by position) back on `epics` and drops the table.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-21
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREPARE_ACTIONS = ("prepare", "update_adrs")

epic_repositories = sa.table(
    "epic_repositories",
    sa.column("id", sa.Uuid()),
    sa.column("epic_id", sa.Uuid()),
    sa.column("repository_id", sa.Uuid()),
    sa.column("position", sa.Integer()),
    sa.column("prepare_status", sa.String(32)),
    sa.column("prepare_action", sa.String(32)),
    sa.column("prepare_error", sa.Text()),
    sa.column("prepared_revision", sa.Integer()),
    sa.column("feature_pr_url", sa.Text()),
    sa.column("feature_pr_state", sa.String(32)),
    sa.column("attempts", sa.Integer()),
    sa.column("failures", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
epics = sa.table(
    "epics",
    sa.column("id", sa.Uuid()),
    sa.column("job_repository_id", sa.Uuid()),
    sa.column("feature_pr_url", sa.Text()),
    sa.column("feature_pr_state", sa.String(32)),
)


def _uuid(value: object) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _status(epic: sa.RowMapping) -> str:
    if epic["status"] == "prepare_failed":
        return "failed"
    return "running" if epic["job_id"] is not None else "pending"


def _row(epic: sa.RowMapping) -> dict[str, object] | None:
    """The legacy link's row for `epic`, or None when the epic never reached a preparation."""
    action = epic["job_action"]
    preparing = epic["status"] in ("preparing", "prepare_failed")
    if epic["feature_branch"] is not None:
        if preparing and action == "update_adrs":
            status, row_action = _status(epic), "update_adrs"
        else:
            status, row_action = "done", "prepare"
        revision = epic["approved_revision"] if epic["approved_revision"] is not None else epic["technical_revision"]
    elif preparing and (action == "prepare" or (action is None and epic["status"] == "prepare_failed")):
        status, row_action, revision = _status(epic), "prepare", None
    elif epic["feature_pr_url"] is not None:
        status, row_action, revision = "done", "prepare", None
    else:
        return None
    return {
        "prepare_status": status,
        "prepare_action": row_action,
        "prepare_error": epic["prepare_error"] if status == "failed" else None,
        "prepared_revision": revision,
        "feature_pr_url": epic["feature_pr_url"],
        "feature_pr_state": epic["feature_pr_state"],
        "attempts": 1 if status in ("running", "failed", "done") else 0,
        "failures": 1 if status == "failed" else 0,
    }


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "epic_repositories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("epic_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("prepare_status", sa.String(32), nullable=False),
        sa.Column("prepare_action", sa.String(32), nullable=False),
        sa.Column("prepare_error", sa.Text(), nullable=True),
        sa.Column("prepared_revision", sa.Integer(), nullable=True),
        sa.Column("feature_pr_url", sa.Text(), nullable=True),
        sa.Column("feature_pr_state", sa.String(32), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["epic_id"], ["epics.id"], name=op.f("fk_epic_repositories_epic_id_epics"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["project_repositories.id"],
            name=op.f("fk_epic_repositories_repository_id_project_repositories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_epic_repositories")),
    )
    op.create_index(op.f("ix_epic_repositories_epic_id"), "epic_repositories", ["epic_id"])
    op.create_index(op.f("ix_epic_repositories_repository_id"), "epic_repositories", ["repository_id"])
    op.create_index(
        "uq_epic_repositories_epic_repository", "epic_repositories", ["epic_id", "repository_id"], unique=True
    )
    with op.batch_alter_table("epics") as batch_op:
        batch_op.add_column(sa.Column("job_repository_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            op.f("fk_epics_job_repository_id_project_repositories"),
            "project_repositories",
            ["job_repository_id"],
            ["id"],
            ondelete="SET NULL",
        )

    links = bind.execute(
        sa.text(
            "SELECT id, project_id, position FROM project_repositories "
            "ORDER BY project_id, CASE WHEN unlinked_at IS NULL THEN 0 ELSE 1 END, position, created_at, id"
        )
    ).mappings().all()
    legacy: dict[uuid.UUID, sa.RowMapping] = {}
    for link in links:
        legacy.setdefault(_uuid(link["project_id"]), link)

    rows = bind.execute(
        sa.text(
            "SELECT id, project_id, status, feature_branch, feature_pr_url, feature_pr_state, prepare_error, "
            "job_action, job_id, approved_revision, technical_revision FROM epics"
        )
    ).mappings().all()
    now = datetime.now(UTC)
    inserts = []
    for epic in rows:
        link = legacy.get(_uuid(epic["project_id"]))
        values = _row(epic)
        if link is None or values is None:
            continue
        inserts.append(
            {
                "id": uuid.uuid4(),
                "epic_id": _uuid(epic["id"]),
                "repository_id": _uuid(link["id"]),
                "position": link["position"],
                "created_at": now,
                "updated_at": now,
                **values,
            }
        )
        if epic["job_action"] in PREPARE_ACTIONS and epic["status"] in ("preparing", "prepare_failed"):
            bind.execute(
                epics.update().where(epics.c.id == _uuid(epic["id"])).values(job_repository_id=_uuid(link["id"]))
            )
    if inserts:
        op.bulk_insert(epic_repositories, inserts)

    with op.batch_alter_table("epics") as batch_op:
        batch_op.drop_column("feature_pr_url")
        batch_op.drop_column("feature_pr_state")


def downgrade() -> None:
    bind = op.get_bind()
    with op.batch_alter_table("epics") as batch_op:
        batch_op.add_column(sa.Column("feature_pr_url", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("feature_pr_state", sa.String(32), nullable=True))
    rows = bind.execute(
        sa.text(
            "SELECT epic_id, feature_pr_url, feature_pr_state FROM epic_repositories "
            "WHERE feature_pr_url IS NOT NULL ORDER BY epic_id, position, created_at, id"
        )
    ).mappings().all()
    seen: set[uuid.UUID] = set()
    for row in rows:
        epic_id = _uuid(row["epic_id"])
        if epic_id in seen:
            continue
        seen.add(epic_id)
        bind.execute(
            epics.update()
            .where(epics.c.id == epic_id)
            .values(feature_pr_url=row["feature_pr_url"], feature_pr_state=row["feature_pr_state"])
        )
    with op.batch_alter_table("epics") as batch_op:
        batch_op.drop_constraint(op.f("fk_epics_job_repository_id_project_repositories"), type_="foreignkey")
        batch_op.drop_column("job_repository_id")
    op.drop_index("uq_epic_repositories_epic_repository", table_name="epic_repositories")
    op.drop_index(op.f("ix_epic_repositories_repository_id"), table_name="epic_repositories")
    op.drop_index(op.f("ix_epic_repositories_epic_id"), table_name="epic_repositories")
    op.drop_table("epic_repositories")
