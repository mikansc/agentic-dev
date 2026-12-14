"""epic control cards: convert ready_for_merge, deduplicate, unique index and backfill (D8, RF-10, RNF-01, US-05)

1. Converts epics in `ready_for_merge` to `executing` and clears residual `finalize_pr` / `check_pr`
   `job_action` and `job_id`.
2. Deduplicates legacy `task_cards` with `type='epic'` per `epic_id`, keeping the oldest
   non-archived card (or oldest card if all are archived) as `epic` and converting extras to `task`.
3. Creates the partial unique index `uq_task_cards_epic_controller` on `task_cards (epic_id)`
   where `type = 'epic' AND epic_id IS NOT NULL`.
4. Backfills a `type='epic'` controller card in `backlog` for every active (`archived_at IS NULL`
   and `status != 'completed'`) epic that does not have one yet, allocating `number` from
   `kanban_boards.next_card_number` and setting `epics.target_board_id` when null.

Downgrade drops only `uq_task_cards_epic_controller`, keeping migrated data and backfilled cards.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-14
"""

from collections.abc import Sequence
from datetime import UTC, datetime
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
EPIC_CONTROLLER_WHERE = sa.text("type = 'epic' AND epic_id IS NOT NULL")

epics_table = sa.table(
    "epics",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("title", sa.String(300)),
    sa.column("objective", sa.Text()),
    sa.column("status", sa.String(32)),
    sa.column("target_board_id", sa.Uuid()),
    sa.column("job_action", sa.String(20)),
    sa.column("job_id", sa.Uuid()),
    sa.column("archived_at", sa.DateTime(timezone=True)),
    sa.column("created_at", sa.DateTime(timezone=True)),
)

kanban_boards_table = sa.table(
    "kanban_boards",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("is_default", sa.Boolean()),
    sa.column("next_card_number", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)

task_cards_table = sa.table(
    "task_cards",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("epic_id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("number", sa.Integer()),
    sa.column("type", sa.String(32)),
    sa.column("title", sa.String(300)),
    sa.column("description", sa.Text()),
    sa.column("column", sa.String(40)),
    sa.column("position", sa.Integer()),
    sa.column("status", sa.String(32)),
    sa.column("agentic_execution", sa.Boolean()),
    sa.column("is_archived", sa.Boolean()),
    sa.column("requirement_refs", JSON_TYPE),
    sa.column("decision_keys", JSON_TYPE),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def _convert_ready_for_merge(conn: sa.Connection) -> None:
    conn.execute(
        sa.update(epics_table)
        .where(epics_table.c.status == "ready_for_merge")
        .values(status="executing")
    )
    conn.execute(
        sa.update(epics_table)
        .where(epics_table.c.job_action.in_(["finalize_pr", "check_pr"]))
        .values(job_action=None, job_id=None)
    )


def _deduplicate_epic_cards(conn: sa.Connection) -> None:
    dup_epic_ids = conn.execute(
        sa.select(task_cards_table.c.epic_id)
        .where(
            task_cards_table.c.type == "epic",
            task_cards_table.c.epic_id.is_not(None),
        )
        .group_by(task_cards_table.c.epic_id)
        .having(sa.func.count(task_cards_table.c.id) > 1)
    ).scalars().all()

    for epic_id in dup_epic_ids:
        card_ids = conn.execute(
            sa.select(task_cards_table.c.id)
            .where(
                task_cards_table.c.epic_id == epic_id,
                task_cards_table.c.type == "epic",
            )
            .order_by(
                task_cards_table.c.is_archived.asc(),
                task_cards_table.c.created_at.asc(),
                task_cards_table.c.id.asc(),
            )
        ).scalars().all()
        if len(card_ids) > 1:
            conn.execute(
                sa.update(task_cards_table)
                .where(task_cards_table.c.id.in_(card_ids[1:]))
                .values(type="task")
            )


def _resolve_target_board(
    conn: sa.Connection, project_id: uuid.UUID, target_board_id: uuid.UUID | None
) -> uuid.UUID | None:
    if target_board_id is not None:
        existing = conn.execute(
            sa.select(kanban_boards_table.c.id).where(kanban_boards_table.c.id == target_board_id)
        ).scalar()
        if existing is not None:
            return existing

    default_board = conn.execute(
        sa.select(kanban_boards_table.c.id)
        .where(
            kanban_boards_table.c.project_id == project_id,
            kanban_boards_table.c.is_default.is_(True),
        )
        .limit(1)
    ).scalar()
    if default_board is not None:
        return default_board

    return conn.execute(
        sa.select(kanban_boards_table.c.id)
        .where(kanban_boards_table.c.project_id == project_id)
        .order_by(kanban_boards_table.c.created_at.asc(), kanban_boards_table.c.id.asc())
        .limit(1)
    ).scalar()


def _allocate_card_number(conn: sa.Connection, board_id: uuid.UUID) -> int:
    current = conn.execute(
        sa.select(kanban_boards_table.c.next_card_number).where(kanban_boards_table.c.id == board_id)
    ).scalar()
    assert current is not None
    conn.execute(
        sa.update(kanban_boards_table)
        .where(kanban_boards_table.c.id == board_id)
        .values(next_card_number=int(current) + 1)
    )
    return int(current)


def _next_backlog_position(conn: sa.Connection, board_id: uuid.UUID) -> int:
    current = conn.execute(
        sa.select(sa.func.max(task_cards_table.c.position)).where(
            task_cards_table.c.board_id == board_id,
            task_cards_table.c.column == "backlog",
            task_cards_table.c.is_archived.is_(False),
        )
    ).scalar()
    return 0 if current is None else int(current) + 1


def _backfill_epic_cards(conn: sa.Connection) -> None:
    has_controller = sa.exists().where(
        task_cards_table.c.epic_id == epics_table.c.id,
        task_cards_table.c.type == "epic",
    )
    epics = conn.execute(
        sa.select(
            epics_table.c.id,
            epics_table.c.project_id,
            epics_table.c.title,
            epics_table.c.objective,
            epics_table.c.target_board_id,
        )
        .where(
            epics_table.c.archived_at.is_(None),
            epics_table.c.status != "completed",
            ~has_controller,
        )
        .order_by(epics_table.c.created_at.asc(), epics_table.c.id.asc())
    ).all()

    now = datetime.now(UTC)
    for epic in epics:
        board_id = _resolve_target_board(conn, epic.project_id, epic.target_board_id)
        if board_id is None:
            continue

        if epic.target_board_id is None or epic.target_board_id != board_id:
            conn.execute(
                sa.update(epics_table)
                .where(epics_table.c.id == epic.id)
                .values(target_board_id=board_id)
            )

        number = _allocate_card_number(conn, board_id)
        position = _next_backlog_position(conn, board_id)

        conn.execute(
            sa.insert(task_cards_table).values(
                id=uuid.uuid4(),
                project_id=epic.project_id,
                epic_id=epic.id,
                board_id=board_id,
                number=number,
                type="epic",
                title=epic.title,
                description=epic.objective or "",
                column="backlog",
                position=position,
                status="idle",
                agentic_execution=False,
                is_archived=False,
                requirement_refs=[],
                decision_keys=[],
                created_at=now,
                updated_at=now,
            )
        )


def upgrade() -> None:
    conn = op.get_bind()
    _convert_ready_for_merge(conn)
    _deduplicate_epic_cards(conn)
    op.create_index(
        "uq_task_cards_epic_controller",
        "task_cards",
        ["epic_id"],
        unique=True,
        sqlite_where=EPIC_CONTROLLER_WHERE,
        postgresql_where=EPIC_CONTROLLER_WHERE,
    )
    _backfill_epic_cards(conn)


def downgrade() -> None:
    op.drop_index("uq_task_cards_epic_controller", table_name="task_cards")
