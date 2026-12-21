"""tech_decision_repositories: impacted repository IDs per decision version (epic 1e9a218d, D9, D10).

Adds `tech_decision_versions.repository_ids` (JSON list, default `[]`, immutable per version) and backfills
existing versions with the project's legacy repository link using the same ordering as 0049/0050.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-21
"""

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")


def _canonical_uuid(value: object) -> str:
    return str(uuid.UUID(str(value)))


def upgrade() -> None:
    bind = op.get_bind()

    with op.batch_alter_table("tech_decision_versions") as batch_op:
        batch_op.add_column(
            sa.Column("repository_ids", _JSON_TYPE, nullable=False, server_default="[]")
        )

    links = bind.execute(
        sa.text(
            "SELECT id, project_id FROM project_repositories "
            "ORDER BY project_id, CASE WHEN unlinked_at IS NULL THEN 0 ELSE 1 END, position, created_at, id"
        )
    ).mappings().all()
    legacy_by_project: dict[object, str] = {}
    for row in links:
        legacy_by_project.setdefault(row["project_id"], _canonical_uuid(row["id"]))

    for project_id, repo_id in legacy_by_project.items():
        bind.execute(
            sa.text(
                "UPDATE tech_decision_versions "
                "SET repository_ids = :repo_ids "
                "WHERE decision_id IN ("
                "  SELECT td.id FROM tech_decisions td "
                "  JOIN epics e ON e.id = td.epic_id "
                "  WHERE e.project_id = :project_id"
                ")"
            ),
            {"repo_ids": json.dumps([repo_id]), "project_id": project_id},
        )


def downgrade() -> None:
    with op.batch_alter_table("tech_decision_versions") as batch_op:
        batch_op.drop_column("repository_ids")
