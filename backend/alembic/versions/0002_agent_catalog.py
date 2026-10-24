"""agent catalog: agents, pipeline_steps, agent_runs

Moves the agents defined inline in `stage_configs.agents` / `column_configs.agents` into a
per-project catalog referenced by `pipeline_steps`, then drops the inline storage.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-24
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

PHASES = ("discovery", "technical_studies", "technical_decisions", "task_breakdown", "execution")
COLUMNS = ("backlog", "todo", "doing", "review", "staging", "production")


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


projects = sa.table("projects", sa.column("id", sa.Uuid()))
stage_configs = sa.table(
    "stage_configs",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("phase", sa.String()),
    sa.column("agents", JSON_TYPE),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
column_configs = sa.table(
    "column_configs",
    sa.column("project_id", sa.Uuid()),
    sa.column("column", sa.String()),
    sa.column("agents", JSON_TYPE),
)
agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("description", sa.Text()),
    sa.column("model", sa.String()),
    sa.column("prompt", sa.Text()),
    sa.column("skills", JSON_TYPE),
    sa.column("command", sa.Text()),
    sa.column("can_write", sa.Boolean()),
    sa.column("version", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
pipeline_steps = sa.table(
    "pipeline_steps",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("scope", sa.String()),
    sa.column("target", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("chain_previous", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def _agent_key(spec: dict[str, Any]) -> tuple[Any, ...]:
    return (
        spec.get("name") or "",
        spec.get("model") or None,
        spec.get("prompt") or "",
        tuple(sorted(spec.get("skills") or [])),
        spec.get("command") or None,
    )


def _unique_name(name: str, taken: set[str]) -> str:
    candidate, n = name, 2
    while candidate in taken:
        candidate = f"{name} ({n})"
        n += 1
    return candidate


def plan_catalog(
    pipelines: list[tuple[str, str, list[dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Builds the catalog of one project from its inline pipelines `(scope, target, agents)`.

    Identical definitions merge into one agent; same name with different content gets a " (n)" suffix;
    agents used by any Kanban column keep write access (they implement code today).
    Returns `(agents, steps)` where each step references its agent by list index.
    """
    catalog: list[dict[str, Any]] = []
    by_key: dict[tuple[Any, ...], int] = {}
    taken: set[str] = set()
    steps: list[dict[str, Any]] = []
    for scope, target, specs in pipelines:
        for position, spec in enumerate(specs):
            key = _agent_key(spec)
            if key not in by_key:
                name = _unique_name((spec.get("name") or "Agent").strip()[:190] or "Agent", taken)
                taken.add(name)
                by_key[key] = len(catalog)
                catalog.append(
                    {
                        "name": name,
                        "model": key[1],
                        "prompt": key[2] or f"You are {name}.",
                        "skills": list(spec.get("skills") or []),
                        "command": key[4],
                        "can_write": False,
                    }
                )
            index = by_key[key]
            if scope == "column":
                catalog[index]["can_write"] = True
            steps.append(
                {
                    "scope": scope,
                    "target": target,
                    "position": position,
                    "agent": index,
                    "chain_previous": scope == "phase" and position > 0,
                }
            )
    return catalog, steps


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("model", sa.String(200), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("skills", JSON_TYPE, nullable=False),
        sa.Column("command", sa.Text(), nullable=True),
        sa.Column("can_write", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_agents_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agents")),
        sa.UniqueConstraint("project_id", "name", name=op.f("uq_agents_project_id")),
    )
    op.create_index(op.f("ix_agents_project_id"), "agents", ["project_id"])

    op.create_table(
        "pipeline_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("target", sa.String(40), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("chain_previous", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_pipeline_steps_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_pipeline_steps_agent_id_agents"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pipeline_steps")),
        sa.UniqueConstraint("project_id", "scope", "target", "position", name=op.f("uq_pipeline_steps_project_id")),
    )
    op.create_index(op.f("ix_pipeline_steps_project_id"), "pipeline_steps", ["project_id"])
    op.create_index(op.f("ix_pipeline_steps_agent_id"), "pipeline_steps", ["agent_id"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("card_id", sa.Uuid(), nullable=True),
        sa.Column("delivery_id", sa.Uuid(), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("target", sa.String(40), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("agent_snapshot", JSON_TYPE, nullable=False),
        sa.Column("chained_input", sa.Text(), nullable=True),
        sa.Column("output", sa.Text(), nullable=False),
        sa.Column("skills_called", JSON_TYPE, nullable=False),
        sa.Column("warnings", JSON_TYPE, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "(card_id IS NULL) <> (delivery_id IS NULL)", name=op.f("ck_agent_runs_card_xor_delivery")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_agent_runs_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["card_id"], ["task_cards.id"], name=op.f("fk_agent_runs_card_id_task_cards"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["delivery_id"], ["deliveries.id"], name=op.f("fk_agent_runs_delivery_id_deliveries"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_agent_runs_agent_id_agents"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_runs")),
    )
    op.create_index(op.f("ix_agent_runs_project_id"), "agent_runs", ["project_id"])
    op.create_index(op.f("ix_agent_runs_job_id"), "agent_runs", ["job_id"])
    op.create_index(op.f("ix_agent_runs_card_id"), "agent_runs", ["card_id"])
    op.create_index(op.f("ix_agent_runs_delivery_id"), "agent_runs", ["delivery_id"])

    _migrate_inline_agents()

    with op.batch_alter_table("column_configs") as batch:
        batch.drop_column("agents")
    op.drop_index(op.f("ix_stage_configs_project_id"), table_name="stage_configs")
    op.drop_table("stage_configs")


def _migrate_inline_agents() -> None:
    conn = op.get_bind()
    per_project: dict[uuid.UUID, list[tuple[str, str, list[dict[str, Any]]]]] = {}
    # Phases before columns, each in lifecycle order, so name suffixes are deterministic.
    stage_rows = conn.execute(sa.select(stage_configs.c.project_id, stage_configs.c.phase, stage_configs.c.agents))
    column_rows = conn.execute(
        sa.select(column_configs.c.project_id, column_configs.c.column, column_configs.c.agents)
    )
    stages = sorted(stage_rows, key=lambda r: PHASES.index(r[1]) if r[1] in PHASES else len(PHASES))
    cols = sorted(column_rows, key=lambda r: COLUMNS.index(r[1]) if r[1] in COLUMNS else len(COLUMNS))
    for project_id, phase, specs in stages:
        per_project.setdefault(project_id, []).append(("phase", phase, list(specs or [])))
    for project_id, column, specs in cols:
        per_project.setdefault(project_id, []).append(("column", column, list(specs or [])))

    now = datetime.now(UTC)
    for project_id, pipelines in per_project.items():
        catalog, steps = plan_catalog(pipelines)
        ids = [uuid.uuid4() for _ in catalog]
        if catalog:
            op.bulk_insert(
                agents,
                [
                    {**a, "id": ids[i], "project_id": project_id, "description": "", "version": 1,
                     "created_at": now, "updated_at": now}
                    for i, a in enumerate(catalog)
                ],
            )
        if steps:
            op.bulk_insert(
                pipeline_steps,
                [
                    {"id": uuid.uuid4(), "project_id": project_id, "scope": s["scope"], "target": s["target"],
                     "position": s["position"], "agent_id": ids[s["agent"]], "chain_previous": s["chain_previous"],
                     "created_at": now, "updated_at": now}
                    for s in steps
                ],
            )


def downgrade() -> None:
    op.create_table(
        "stage_configs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("agents", JSON_TYPE, nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_stage_configs_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stage_configs")),
        sa.UniqueConstraint("project_id", "phase", name=op.f("uq_stage_configs_project_id")),
    )
    op.create_index(op.f("ix_stage_configs_project_id"), "stage_configs", ["project_id"])
    with op.batch_alter_table("column_configs") as batch:
        batch.add_column(sa.Column("agents", JSON_TYPE, nullable=False, server_default="[]"))

    conn = op.get_bind()
    rows = conn.execute(
        sa.select(
            pipeline_steps.c.project_id, pipeline_steps.c.scope, pipeline_steps.c.target,
            agents.c.name, agents.c.model, agents.c.prompt, agents.c.skills, agents.c.command,
        )
        .select_from(pipeline_steps.join(agents, pipeline_steps.c.agent_id == agents.c.id))
        .order_by(pipeline_steps.c.position)
    )
    inline: dict[tuple[uuid.UUID, str, str], list[dict[str, Any]]] = {}
    for project_id, scope, target, name, model, prompt, skills, command in rows:
        spec: dict[str, Any] = {"name": name, "model": model, "prompt": prompt, "skills": list(skills or [])}
        if command:
            spec["command"] = command
        inline.setdefault((project_id, scope, target), []).append(spec)

    now = datetime.now(UTC)
    project_ids = [r[0] for r in conn.execute(sa.select(projects.c.id))]
    op.bulk_insert(
        stage_configs,
        [
            {"id": uuid.uuid4(), "project_id": pid, "phase": phase,
             "agents": inline.get((pid, "phase", phase), []), "created_at": now, "updated_at": now}
            for pid in project_ids
            for phase in PHASES
        ],
    )
    for (pid, scope, target), specs in inline.items():
        if scope == "column":
            conn.execute(
                column_configs.update()
                .where(column_configs.c.project_id == pid, column_configs.c.column == target)
                .values(agents=specs)
            )

    op.drop_table("agent_runs")
    op.drop_table("pipeline_steps")
    op.drop_table("agents")
