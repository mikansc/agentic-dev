"""epics replace deliveries: epics, epic_archive_events, epic_deletions, technical epic tables; epic_id on
cards, ideas and runs; drops the delivery phases (feature 029, ADR-0019, research R2/R13)

Each delivery becomes an epic with the same id:
- prd = content of its `discovery` phase;
- technical_summary = the other phases (except task_breakdown and execution), each under `## <name>`;
- prd_approved_at = closed_at of the idea it came from, else created_at;
- status = executing (active cards), completed (cards, all archived) or planning (no cards).
Agent runs of the phases keep their history (scope stays `phase`, see PipelineScope.LEGACY_PHASE);
usage records of the phases move from source `stage` to `epic`.

The downgrade recreates the phase structure empty (default phases per project, each delivery back on its
first phase with the PRD as discovery content): the content of the other phases is not restored.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-02
"""
import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ARCHIVE_FIELDS_TOGETHER = (
    "(archived_at IS NULL AND archived_by IS NULL AND archive_reason IS NULL)"
    " OR (archived_at IS NOT NULL AND archived_by IS NOT NULL AND archive_reason IS NOT NULL)"
)
SKIPPED_PHASES = ("discovery", "task_breakdown", "execution")
DEFAULT_PHASES = (
    ("discovery", "Discovery", "Requisitos, escopo e critérios de aceite"),
    ("technical_studies", "Estudos Técnicos", "Inspeção do código e provas de viabilidade"),
    ("technical_decisions", "Decisões Técnicas", "Decisões de arquitetura registradas em ADRs"),
    ("task_breakdown", "Lista de Tarefas", "Quebra em tarefas que viram cards no Kanban"),
    ("execution", "Execução", "Implementação das tarefas no Kanban"),
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _create_epic_tables() -> None:
    op.create_table(
        "epics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("prd", sa.Text(), nullable=False),
        sa.Column("prd_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prd_approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("technical_summary", sa.Text(), nullable=True),
        sa.Column("technical_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_revision", sa.Integer(), nullable=True),
        sa.Column("target_board_id", sa.Uuid(), nullable=True),
        sa.Column("feature_branch", sa.String(200), nullable=True),
        sa.Column("feature_pr_url", sa.Text(), nullable=True),
        sa.Column("feature_pr_state", sa.String(32), nullable=True),
        sa.Column("cards_generated_revision", sa.Integer(), nullable=True),
        sa.Column("prepare_error", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.String(200), nullable=True),
        sa.Column("archived_by_id", sa.Uuid(), nullable=True),
        sa.Column("archive_reason", sa.Text(), nullable=True),
        sa.Column("report_snapshot", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(ARCHIVE_FIELDS_TOGETHER, name=op.f("ck_epics_archive_fields_together")),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_epics_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["prd_approved_by_id"], ["users.id"], name=op.f("fk_epics_prd_approved_by_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_id"], ["users.id"], name=op.f("fk_epics_approved_by_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["target_board_id"], ["kanban_boards.id"], name=op.f("fk_epics_target_board_id_kanban_boards"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["archived_by_id"], ["users.id"], name=op.f("fk_epics_archived_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_epics")),
    )
    op.create_index(op.f("ix_epics_project_id"), "epics", ["project_id"])
    op.create_index(op.f("ix_epics_archived_at"), "epics", ["archived_at"])

    op.create_table(
        "epic_archive_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("epic_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(200), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["epic_id"], ["epics.id"], name=op.f("fk_epic_archive_events_epic_id_epics"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_epic_archive_events_actor_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_epic_archive_events")),
    )
    op.create_index(op.f("ix_epic_archive_events_epic_id"), "epic_archive_events", ["epic_id"])

    op.create_table(
        "epic_deletions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("epic_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("deleted_by", sa.String(200), nullable=False),
        sa.Column("deleted_by_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_epic_deletions_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["deleted_by_id"], ["users.id"], name=op.f("fk_epic_deletions_deleted_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_epic_deletions")),
    )
    op.create_index(op.f("ix_epic_deletions_project_id"), "epic_deletions", ["project_id"])

    op.create_table(
        "tech_rounds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("epic_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("scope", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column(
            "changed_outside_scope",
            sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_by_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["epic_id"], ["epics.id"], name=op.f("fk_tech_rounds_epic_id_epics"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["started_by_id"], ["users.id"], name=op.f("fk_tech_rounds_started_by_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tech_rounds")),
        sa.UniqueConstraint("epic_id", "seq", name="uq_tech_rounds_epic_seq"),
    )
    op.create_index(
        "ix_tech_rounds_one_open",
        "tech_rounds",
        ["epic_id"],
        unique=True,
        sqlite_where=sa.text("closed_at IS NULL"),
        postgresql_where=sa.text("closed_at IS NULL"),
    )

    op.create_table(
        "tech_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("epic_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(10), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("review_state", sa.String(32), nullable=False),
        sa.Column("review_comment", sa.Text(), nullable=True),
        sa.Column("changed_in_round_seq", sa.Integer(), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["epic_id"], ["epics.id"], name=op.f("fk_tech_decisions_epic_id_epics"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tech_decisions")),
        sa.UniqueConstraint("epic_id", "key", name="uq_tech_decisions_epic_key"),
    )
    op.create_index(op.f("ix_tech_decisions_epic_id"), "tech_decisions", ["epic_id"])

    op.create_table(
        "tech_decision_versions",
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("round_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "requirement_refs", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False
        ),
        sa.Column("cross_cutting", sa.Boolean(), nullable=False),
        sa.Column("tradeoffs", sa.Text(), nullable=False),
        sa.Column("impacts", sa.Text(), nullable=False),
        sa.Column("adr", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["tech_decisions.id"],
            name=op.f("fk_tech_decision_versions_decision_id_tech_decisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["round_id"], ["tech_rounds.id"], name=op.f("fk_tech_decision_versions_round_id_tech_rounds"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("decision_id", "version", name=op.f("pk_tech_decision_versions")),
    )
    op.create_index(op.f("ix_tech_decision_versions_round_id"), "tech_decision_versions", ["round_id"])


def _technical_text(phases: list[tuple[str, str]], contents: dict[str, str]) -> str | None:
    """The delivery's phases other than discovery/task_breakdown/execution, in phase order."""
    known = {key for key, _ in phases}
    ordered = [(key, name) for key, name in phases if key not in SKIPPED_PHASES]
    # Content of phases removed from the configuration still counts, after the configured ones.
    ordered += [(key, key) for key in sorted(contents) if key not in known and key not in SKIPPED_PHASES]
    sections = [f"## {name}\n\n{contents[key].strip()}" for key, name in ordered if contents.get(key, "").strip()]
    return "\n\n".join(sections) or None


def _copy_deliveries(conn: sa.Connection) -> None:
    phases_by_project: dict[str, list[tuple[str, str]]] = {}
    for project_id, key, name in conn.execute(
        sa.text('SELECT project_id, "key", name FROM delivery_phases ORDER BY project_id, position')
    ):
        phases_by_project.setdefault(str(project_id), []).append((key, name))
    phase_names = {
        (project_id, key): name for project_id, phases in phases_by_project.items() for key, name in phases
    }

    contents: dict[str, dict[str, str]] = {}
    for delivery_id, phase, content in conn.execute(sa.text("SELECT delivery_id, phase, content FROM delivery_stage_data")):
        contents.setdefault(str(delivery_id), {})[phase] = content or ""

    closed_at = {
        str(delivery_id): closed
        for delivery_id, closed in conn.execute(
            sa.text("SELECT delivery_id, closed_at FROM discover_ideas WHERE delivery_id IS NOT NULL")
        )
    }
    cards: dict[str, tuple[int, int]] = {}
    for delivery_id, total, archived in conn.execute(
        sa.text(
            "SELECT delivery_id, COUNT(*), SUM(CASE WHEN is_archived THEN 1 ELSE 0 END) FROM task_cards"
            " WHERE delivery_id IS NOT NULL GROUP BY delivery_id"
        )
    ):
        cards[str(delivery_id)] = (int(total), int(archived or 0))

    epics = sa.table(
        "epics",
        *(
            sa.column(name)
            for name in (
                "id",
                "project_id",
                "title",
                "objective",
                "status",
                "prd",
                "prd_approved_at",
                "technical_summary",
                "technical_revision",
                "archived_at",
                "archived_by",
                "archived_by_id",
                "archive_reason",
                "report_snapshot",
                "created_at",
                "updated_at",
            )
        ),
    )
    rows = conn.execute(
        sa.text(
            "SELECT id, project_id, title, objective, created_at, updated_at, archived_at, archived_by,"
            " archived_by_id, archive_reason, report_snapshot FROM deliveries"
        )
    ).mappings()
    report_type = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")
    for row in rows:
        delivery_id = str(row["id"])
        project_id = str(row["project_id"])
        own = contents.get(delivery_id, {})
        total, archived = cards.get(delivery_id, (0, 0))
        status = "planning" if total == 0 else ("completed" if archived == total else "executing")
        snapshot = row["report_snapshot"]
        if isinstance(snapshot, str):  # SQLite returns JSON as text through a raw select
            snapshot = json.loads(snapshot)
        conn.execute(
            sa.insert(epics).values(
                id=row["id"],
                project_id=row["project_id"],
                title=row["title"],
                objective=row["objective"],
                status=status,
                prd=own.get("discovery", ""),
                prd_approved_at=closed_at.get(delivery_id) or row["created_at"],
                technical_summary=_technical_text(phases_by_project.get(project_id, []), own),
                technical_revision=0,
                archived_at=row["archived_at"],
                archived_by=row["archived_by"],
                archived_by_id=row["archived_by_id"],
                archive_reason=row["archive_reason"],
                report_snapshot=sa.bindparam("snapshot", snapshot, type_=report_type),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )

    events = conn.execute(
        sa.text(
            "SELECT e.id, e.delivery_id, e.action, e.reason, e.actor, e.actor_id, e.phase, e.created_at, d.project_id"
            " FROM delivery_archive_events e JOIN deliveries d ON d.id = e.delivery_id"
        )
    ).mappings()
    archive_events = sa.table(
        "epic_archive_events",
        *(sa.column(n) for n in ("id", "epic_id", "action", "reason", "actor", "actor_id", "status", "created_at")),
    )
    for event in events:
        conn.execute(
            sa.insert(archive_events).values(
                id=event["id"],
                epic_id=event["delivery_id"],
                action=event["action"],
                reason=event["reason"],
                actor=event["actor"],
                actor_id=event["actor_id"],
                status=phase_names.get((str(event["project_id"]), event["phase"]), event["phase"]),
                created_at=event["created_at"],
            )
        )
    conn.execute(
        sa.text(
            "INSERT INTO epic_deletions (id, epic_id, project_id, title, deleted_by, deleted_by_id, deleted_at)"
            " SELECT id, delivery_id, project_id, title, deleted_by, deleted_by_id, deleted_at FROM delivery_deletions"
        )
    )


def _move_fk(table: str, *, ondelete: str, nullable_index: bool, unique: bool = False) -> None:
    """Replaces `<table>.delivery_id` (FK to deliveries) with `epic_id` (FK to epics), same values."""
    with op.batch_alter_table(table) as batch:
        batch.add_column(sa.Column("epic_id", sa.Uuid(), nullable=True))
    op.execute(f"UPDATE {table} SET epic_id = delivery_id")
    with op.batch_alter_table(table) as batch:
        if nullable_index:
            batch.drop_index(f"ix_{table}_delivery_id")
        if unique:
            batch.drop_constraint(f"uq_{table}_delivery_id", type_="unique")
        batch.drop_constraint(f"fk_{table}_delivery_id_deliveries", type_="foreignkey")
        batch.drop_column("delivery_id")
        batch.create_foreign_key(f"fk_{table}_epic_id_epics", "epics", ["epic_id"], ["id"], ondelete=ondelete)
        if nullable_index:
            batch.create_index(f"ix_{table}_epic_id", ["epic_id"])


def upgrade() -> None:
    _create_epic_tables()
    conn = op.get_bind()
    _copy_deliveries(conn)

    _move_fk("task_cards", ondelete="CASCADE", nullable_index=True)
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("requirement_refs", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True))
        batch.add_column(sa.Column("decision_keys", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True))
        batch.add_column(sa.Column("pr_url", sa.Text(), nullable=True))
        batch.add_column(sa.Column("pr_merged_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE task_cards SET requirement_refs = '[]', decision_keys = '[]'")
    with op.batch_alter_table("task_cards") as batch:
        batch.alter_column("requirement_refs", nullable=False)
        batch.alter_column("decision_keys", nullable=False)

    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_constraint(op.f("ck_agent_runs_card_xor_delivery"), type_="check")
    _move_fk("agent_runs", ondelete="CASCADE", nullable_index=True)
    with op.batch_alter_table("agent_runs") as batch:
        batch.create_check_constraint(op.f("ck_agent_runs_card_xor_epic"), "(card_id IS NULL) <> (epic_id IS NULL)")

    _move_fk("discover_ideas", ondelete="SET NULL", nullable_index=False, unique=True)
    with op.batch_alter_table("discover_ideas") as batch:
        batch.add_column(sa.Column("kind", sa.String(32), server_default="product", nullable=False))
        batch.create_unique_constraint("uq_discover_ideas_epic_kind", ["epic_id", "kind"])

    op.execute("UPDATE usage_records SET source = 'epic' WHERE source = 'stage'")
    op.execute("DELETE FROM pipeline_steps WHERE scope = 'phase'")

    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("adr_dir", sa.String(200), server_default="docs/adr", nullable=False))
        batch.drop_column("phases_version")

    op.drop_table("delivery_stage_data")
    op.drop_table("delivery_phases")
    op.drop_table("delivery_archive_events")
    op.drop_table("delivery_deletions")
    op.drop_table("deliveries")


def downgrade() -> None:
    op.create_table(
        "deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        *_timestamps(),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.String(200), nullable=True),
        sa.Column("archive_reason", sa.Text(), nullable=True),
        sa.Column("report_snapshot", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("archived_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(ARCHIVE_FIELDS_TOGETHER, name=op.f("ck_deliveries_archive_fields_together")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_deliveries_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["archived_by_id"], ["users.id"], name=op.f("fk_deliveries_archived_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deliveries")),
    )
    op.create_index(op.f("ix_deliveries_archived_at"), "deliveries", ["archived_at"])
    op.create_index(op.f("ix_deliveries_project_id"), "deliveries", ["project_id"])
    op.execute(
        "INSERT INTO deliveries (id, project_id, title, objective, phase, created_at, updated_at, archived_at,"
        " archived_by, archive_reason, report_snapshot, archived_by_id)"
        " SELECT id, project_id, title, objective, 'discovery', created_at, updated_at, archived_at, archived_by,"
        " archive_reason, report_snapshot, archived_by_id FROM epics"
    )

    op.create_table(
        "delivery_stage_data",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("artifacts", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        *_timestamps(),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["delivery_id"],
            ["deliveries.id"],
            name=op.f("fk_delivery_stage_data_delivery_id_deliveries"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_stage_data")),
        sa.UniqueConstraint("delivery_id", "phase", name=op.f("uq_delivery_stage_data_delivery_id")),
    )
    op.create_index(op.f("ix_delivery_stage_data_delivery_id"), "delivery_stage_data", ["delivery_id"])
    conn = op.get_bind()
    json_type = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")
    stages = sa.table(
        "delivery_stage_data",
        sa.column("id", sa.Uuid()),
        *(sa.column(n) for n in ("delivery_id", "phase", "status", "content")),
        sa.column("artifacts", json_type),
    )
    for epic_id, prd in conn.execute(sa.text("SELECT id, prd FROM epics")):
        conn.execute(
            sa.insert(stages).values(
                id=uuid.uuid4(), delivery_id=epic_id, phase="discovery", status="draft", content=prd or "", artifacts={}
            )
        )

    op.create_table(
        "delivery_phases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.Column("description", sa.String(80), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_delivery_phases_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_phases")),
        sa.UniqueConstraint("project_id", "key", name="uq_delivery_phases_project_key"),
        sa.UniqueConstraint("project_id", "position", name="uq_delivery_phases_project_position"),
    )
    op.create_index(op.f("ix_delivery_phases_project_id"), "delivery_phases", ["project_id"])
    phases = sa.table(
        "delivery_phases",
        sa.column("id", sa.Uuid()),
        *(sa.column(n) for n in ("project_id", "key", "name", "description", "position")),
    )
    for (project_id,) in conn.execute(sa.text("SELECT id FROM projects")):
        for position, (key, name, description) in enumerate(DEFAULT_PHASES):
            conn.execute(
                sa.insert(phases).values(
                    id=uuid.uuid4(), project_id=project_id, key=key, name=name, description=description, position=position
                )
            )

    op.create_table(
        "delivery_archive_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(200), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["delivery_id"],
            ["deliveries.id"],
            name=op.f("fk_delivery_archive_events_delivery_id_deliveries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_delivery_archive_events_actor_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_archive_events")),
    )
    op.create_index(op.f("ix_delivery_archive_events_delivery_id"), "delivery_archive_events", ["delivery_id"])
    op.execute(
        "INSERT INTO delivery_archive_events (id, delivery_id, action, reason, actor, phase, created_at, actor_id)"
        " SELECT id, epic_id, action, reason, actor, 'discovery', created_at, actor_id FROM epic_archive_events"
    )

    op.create_table(
        "delivery_deletions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("deleted_by", sa.String(200), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_by_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_delivery_deletions_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["deleted_by_id"], ["users.id"], name=op.f("fk_delivery_deletions_deleted_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_deletions")),
    )
    op.create_index(op.f("ix_delivery_deletions_project_id"), "delivery_deletions", ["project_id"])
    op.execute(
        "INSERT INTO delivery_deletions (id, delivery_id, project_id, title, deleted_by, deleted_at, deleted_by_id)"
        " SELECT id, epic_id, project_id, title, deleted_by, deleted_at, deleted_by_id FROM epic_deletions"
    )

    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("phases_version", sa.Integer(), server_default="0", nullable=False))
        batch.drop_column("adr_dir")

    op.execute("UPDATE usage_records SET source = 'stage' WHERE source = 'epic'")

    op.execute("DELETE FROM discover_ideas WHERE kind = 'technical'")
    with op.batch_alter_table("discover_ideas") as batch:
        batch.drop_constraint("uq_discover_ideas_epic_kind", type_="unique")
        batch.drop_column("kind")
    _restore_fk("discover_ideas", ondelete="SET NULL", nullable_index=False, unique=True)

    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_constraint(op.f("ck_agent_runs_card_xor_epic"), type_="check")
    _restore_fk("agent_runs", ondelete="CASCADE", nullable_index=True)
    with op.batch_alter_table("agent_runs") as batch:
        batch.create_check_constraint(op.f("ck_agent_runs_card_xor_delivery"), "(card_id IS NULL) <> (delivery_id IS NULL)")

    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("pr_merged_at")
        batch.drop_column("pr_url")
        batch.drop_column("decision_keys")
        batch.drop_column("requirement_refs")
    _restore_fk("task_cards", ondelete="CASCADE", nullable_index=True)

    op.drop_table("tech_decision_versions")
    op.drop_table("tech_decisions")
    op.drop_table("tech_rounds")
    op.drop_table("epic_deletions")
    op.drop_table("epic_archive_events")
    op.drop_table("epics")


def _restore_fk(table: str, *, ondelete: str, nullable_index: bool, unique: bool = False) -> None:
    with op.batch_alter_table(table) as batch:
        batch.add_column(sa.Column("delivery_id", sa.Uuid(), nullable=True))
    op.execute(f"UPDATE {table} SET delivery_id = epic_id")
    with op.batch_alter_table(table) as batch:
        if nullable_index:
            batch.drop_index(f"ix_{table}_epic_id")
        batch.drop_constraint(f"fk_{table}_epic_id_epics", type_="foreignkey")
        batch.drop_column("epic_id")
        batch.create_foreign_key(
            f"fk_{table}_delivery_id_deliveries", "deliveries", ["delivery_id"], ["id"], ondelete=ondelete
        )
        if nullable_index:
            batch.create_index(f"ix_{table}_delivery_id", ["delivery_id"])
        if unique:
            batch.create_unique_constraint(f"uq_{table}_delivery_id", ["delivery_id"])
