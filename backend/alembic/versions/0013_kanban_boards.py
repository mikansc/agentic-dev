"""kanban boards: kanban_boards, board_columns; board_id + number on cards, board_id on steps, runs
and logs; drops column_configs (feature 026, ADR-0016, research R19)

Every project gets one default board, "Kanban - <project name>", with the six columns it had, their
agents and auto-advance, and all its cards numbered by creation order.

Revision ID: 0013
Revises: 0012
Create Date: 2026-10-29
"""
import re
import string
import unicodedata
import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of app.models.enums.DEFAULT_COLUMNS and of the prefix suggestion
# (app.services.board_prefix) at the time of this migration.
DEFAULT_COLUMNS = (
    ("backlog", "Backlog"),
    ("todo", "To Do"),
    ("doing", "Doing"),
    ("review", "Review"),
    ("staging", "Staging"),
    ("production", "Production"),
)
PREFIX_MIN, PREFIX_MAX, FALLBACK_PREFIX = 2, 10, "KB"
BOARD_NAME_MAX = 60


def _prefix_candidates(name: str) -> Iterator[str]:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    words = re.findall(r"[A-Z]+", ascii_name)
    letters = "".join(words)
    base = "".join(word[0] for word in words)
    if len(base) < PREFIX_MIN:
        base = letters[:PREFIX_MIN]
    if len(base) < PREFIX_MIN:
        base = FALLBACK_PREFIX
    base = base[:PREFIX_MAX]

    def fit(suffix: str) -> str:
        return base[: PREFIX_MAX - len(suffix)] + suffix

    yield base
    for letter in letters:
        yield fit(letter)
    for letter in string.ascii_uppercase:
        yield fit(letter)
    for first in string.ascii_uppercase:
        for second in string.ascii_uppercase:
            yield fit(first + second)


projects = sa.table("projects", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
column_configs = sa.table(
    "column_configs",
    sa.column("project_id", sa.Uuid()),
    sa.column("column", sa.String()),
    sa.column("auto_advance", sa.Boolean()),
)
kanban_boards = sa.table(
    "kanban_boards",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("prefix", sa.String()),
    sa.column("name", sa.String()),
    sa.column("is_default", sa.Boolean()),
    sa.column("next_card_number", sa.Integer()),
    sa.column("columns_version", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
board_columns = sa.table(
    "board_columns",
    sa.column("id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("name", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("role", sa.String()),
    sa.column("auto_advance", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
task_cards = sa.table(
    "task_cards",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("number", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
pipeline_steps = sa.table(
    "pipeline_steps",
    sa.column("project_id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("scope", sa.String()),
)
agent_runs = sa.table("agent_runs", sa.column("card_id", sa.Uuid()), sa.column("board_id", sa.Uuid()))
agent_run_logs = sa.table("agent_run_logs", sa.column("card_id", sa.Uuid()), sa.column("board_id", sa.Uuid()))


def _create_tables() -> None:
    op.create_table(
        "kanban_boards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("prefix", sa.String(10), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(160), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("next_card_number", sa.Integer(), nullable=False),
        sa.Column("columns_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_kanban_boards_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kanban_boards")),
        sa.UniqueConstraint("project_id", "prefix", name=op.f("uq_kanban_boards_project_prefix")),
    )
    op.create_index(op.f("ix_kanban_boards_project_id"), "kanban_boards", ["project_id"])
    op.create_index(
        "uq_kanban_boards_default",
        "kanban_boards",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
        sqlite_where=sa.text("is_default"),
    )
    op.create_table(
        "board_columns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(80), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("auto_advance", sa.Boolean(), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["board_id"], ["kanban_boards.id"], name=op.f("fk_board_columns_board_id_kanban_boards"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_board_columns")),
        sa.UniqueConstraint("board_id", "key", name=op.f("uq_board_columns_board_key")),
    )
    op.create_index(op.f("ix_board_columns_board_id"), "board_columns", ["board_id"])


def _seed_boards(conn: sa.Connection) -> dict[uuid.UUID, uuid.UUID]:
    """One default board per project, with its six columns; returns project id → board id."""
    now = datetime.now(UTC)
    auto = {(row[0], row[1]): bool(row[2]) for row in conn.execute(sa.select(column_configs))}
    boards, columns, default_board = [], [], {}
    for project_id, name in conn.execute(sa.select(projects.c.id, projects.c.name)):
        board_id = uuid.uuid4()
        default_board[project_id] = board_id
        prefix = next(_prefix_candidates(name or ""))
        boards.append(
            {"id": board_id, "project_id": project_id, "prefix": prefix,
             "name": f"Kanban - {name}"[:BOARD_NAME_MAX], "is_default": True, "next_card_number": 1,
             "columns_version": 0, "created_at": now, "updated_at": now}
        )
        last = len(DEFAULT_COLUMNS) - 1
        for position, (key, col_name) in enumerate(DEFAULT_COLUMNS):
            role = "initial" if position == 0 else "final" if position == last else "free"
            columns.append(
                {"id": uuid.uuid4(), "board_id": board_id, "key": key, "name": col_name, "position": position,
                 "role": role, "auto_advance": auto.get((project_id, key), False) and role != "final",
                 "created_at": now, "updated_at": now}
            )
    if boards:
        op.bulk_insert(kanban_boards, boards)
        op.bulk_insert(board_columns, columns)
    return default_board


def _number_cards(conn: sa.Connection, default_board: dict[uuid.UUID, uuid.UUID]) -> None:
    """Cards join their project's default board, numbered 1..n by creation order."""
    rows = conn.execute(
        sa.select(task_cards.c.id, task_cards.c.project_id).order_by(
            task_cards.c.project_id, task_cards.c.created_at, task_cards.c.id
        )
    ).all()
    counters: dict[uuid.UUID, int] = {}
    for card_id, project_id in rows:
        counters[project_id] = counters.get(project_id, 0) + 1
        conn.execute(
            sa.update(task_cards)
            .where(task_cards.c.id == card_id)
            .values(board_id=default_board[project_id], number=counters[project_id])
        )
    for project_id, last in counters.items():
        conn.execute(
            sa.update(kanban_boards).where(kanban_boards.c.id == default_board[project_id]).values(next_card_number=last + 1)
        )


def upgrade() -> None:
    _create_tables()
    conn = op.get_bind()
    default_board = _seed_boards(conn)

    # Cards: board and number, filled before they become NOT NULL.
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("board_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("number", sa.Integer(), nullable=True))
        batch.alter_column("column", type_=sa.String(40), existing_type=sa.String(32), existing_nullable=False)
    _number_cards(conn, default_board)
    with op.batch_alter_table("task_cards") as batch:
        batch.alter_column("board_id", existing_type=sa.Uuid(), nullable=False)
        batch.alter_column("number", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            op.f("fk_task_cards_board_id_kanban_boards"), "kanban_boards", ["board_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_unique_constraint(op.f("uq_task_cards_board_number"), ["board_id", "number"])
        batch.create_index(op.f("ix_task_cards_board_id"), ["board_id"])

    # Column steps belong to the default board; phase and discover steps keep board_id NULL.
    with op.batch_alter_table("pipeline_steps") as batch:
        batch.add_column(sa.Column("board_id", sa.Uuid(), nullable=True))
    for project_id, board_id in default_board.items():
        conn.execute(
            sa.update(pipeline_steps)
            .where(pipeline_steps.c.project_id == project_id, pipeline_steps.c.scope == "column")
            .values(board_id=board_id)
        )
    with op.batch_alter_table("pipeline_steps") as batch:
        batch.drop_constraint("uq_pipeline_steps_project_id", type_="unique")
        batch.create_foreign_key(
            op.f("fk_pipeline_steps_board_id_kanban_boards"), "kanban_boards", ["board_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_check_constraint(op.f("ck_pipeline_steps_column_steps_have_board"), "(scope = 'column') = (board_id IS NOT NULL)")
        batch.create_index(op.f("ix_pipeline_steps_board_id"), ["board_id"])
    op.create_index(
        "uq_pipeline_steps_project_target",
        "pipeline_steps",
        ["project_id", "scope", "target", "position"],
        unique=True,
        postgresql_where=sa.text("board_id IS NULL"),
        sqlite_where=sa.text("board_id IS NULL"),
    )
    op.create_index(
        "uq_pipeline_steps_board_target",
        "pipeline_steps",
        ["board_id", "target", "position"],
        unique=True,
        postgresql_where=sa.text("board_id IS NOT NULL"),
        sqlite_where=sa.text("board_id IS NOT NULL"),
    )

    # Card runs and logs record the card's board.
    card_board = sa.select(task_cards.c.board_id).where(task_cards.c.id == agent_runs.c.card_id).scalar_subquery()
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("board_id", sa.Uuid(), nullable=True))
    conn.execute(sa.update(agent_runs).where(agent_runs.c.card_id.is_not(None)).values(board_id=card_board))
    with op.batch_alter_table("agent_runs") as batch:
        batch.create_foreign_key(
            op.f("fk_agent_runs_board_id_kanban_boards"), "kanban_boards", ["board_id"], ["id"], ondelete="SET NULL"
        )

    log_board = sa.select(task_cards.c.board_id).where(task_cards.c.id == agent_run_logs.c.card_id).scalar_subquery()
    with op.batch_alter_table("agent_run_logs") as batch:
        batch.add_column(sa.Column("board_id", sa.Uuid(), nullable=True))
        batch.alter_column("column", type_=sa.String(40), existing_type=sa.String(32), existing_nullable=False)
    conn.execute(sa.update(agent_run_logs).values(board_id=log_board))
    with op.batch_alter_table("agent_run_logs") as batch:
        batch.alter_column("board_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(
            op.f("fk_agent_run_logs_board_id_kanban_boards"), "kanban_boards", ["board_id"], ["id"],
            ondelete="CASCADE",
        )
        batch.create_index(op.f("ix_agent_run_logs_board_id"), ["board_id"])

    op.drop_index(op.f("ix_column_configs_project_id"), table_name="column_configs")
    op.drop_table("column_configs")


def downgrade() -> None:
    """Keeps only each project's default board: extra boards, their cards and custom columns are lost."""
    op.create_table(
        "column_configs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("column", sa.String(32), nullable=False),
        sa.Column("auto_advance", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_column_configs_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_column_configs")),
        sa.UniqueConstraint("project_id", "column", name=op.f("uq_column_configs_project_id")),
    )
    op.create_index(op.f("ix_column_configs_project_id"), "column_configs", ["project_id"])
    conn = op.get_bind()
    now = datetime.now(UTC)
    defaults = conn.execute(
        sa.text(
            "SELECT b.project_id, c.key, c.auto_advance FROM board_columns c JOIN kanban_boards b ON b.id = c.board_id "
            "WHERE b.is_default AND c.removed_at IS NULL"
        ).columns(project_id=sa.Uuid(), key=sa.String(), auto_advance=sa.Boolean())
    ).all()
    keys = {key for key, _ in DEFAULT_COLUMNS}
    rows = [
        {"id": uuid.uuid4(), "project_id": pid, "column": key, "auto_advance": bool(auto),
         "created_at": now, "updated_at": now}
        for pid, key, auto in defaults
        if key in keys
    ]
    if rows:
        op.bulk_insert(
            sa.table(
                "column_configs",
                sa.column("id", sa.Uuid()), sa.column("project_id", sa.Uuid()), sa.column("column", sa.String()),
                sa.column("auto_advance", sa.Boolean()), sa.column("created_at", sa.DateTime(timezone=True)),
                sa.column("updated_at", sa.DateTime(timezone=True)),
            ),
            rows,
        )
    # Everything outside the default boards, and on custom columns, goes (documented in ADR-0016).
    extra = "SELECT id FROM kanban_boards WHERE NOT is_default"
    conn.execute(sa.text(f"DELETE FROM agent_run_logs WHERE board_id IN ({extra})"))
    conn.execute(sa.text(f"DELETE FROM pipeline_steps WHERE board_id IN ({extra})"))
    conn.execute(sa.text(f"DELETE FROM agent_runs WHERE card_id IN (SELECT id FROM task_cards WHERE board_id IN ({extra}))"))
    conn.execute(sa.text(f"DELETE FROM task_cards WHERE board_id IN ({extra})"))
    standard = ", ".join(f"'{key}'" for key in keys)
    conn.execute(sa.text(f"DELETE FROM pipeline_steps WHERE scope = 'column' AND target NOT IN ({standard})"))
    conn.execute(sa.text(f"UPDATE task_cards SET \"column\" = 'backlog' WHERE \"column\" NOT IN ({standard})"))

    with op.batch_alter_table("agent_run_logs") as batch:
        batch.drop_index(op.f("ix_agent_run_logs_board_id"))
        batch.drop_constraint(op.f("fk_agent_run_logs_board_id_kanban_boards"), type_="foreignkey")
        batch.drop_column("board_id")
        batch.alter_column("column", type_=sa.String(32), existing_type=sa.String(40), existing_nullable=False)
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_constraint(op.f("fk_agent_runs_board_id_kanban_boards"), type_="foreignkey")
        batch.drop_column("board_id")
    op.drop_index("uq_pipeline_steps_board_target", table_name="pipeline_steps")
    op.drop_index("uq_pipeline_steps_project_target", table_name="pipeline_steps")
    with op.batch_alter_table("pipeline_steps") as batch:
        batch.drop_index(op.f("ix_pipeline_steps_board_id"))
        batch.drop_constraint(op.f("ck_pipeline_steps_column_steps_have_board"), type_="check")
        batch.drop_constraint(op.f("fk_pipeline_steps_board_id_kanban_boards"), type_="foreignkey")
        batch.drop_column("board_id")
        batch.create_unique_constraint(
            op.f("uq_pipeline_steps_project_id"), ["project_id", "scope", "target", "position"]
        )
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_index(op.f("ix_task_cards_board_id"))
        batch.drop_constraint(op.f("uq_task_cards_board_number"), type_="unique")
        batch.drop_constraint(op.f("fk_task_cards_board_id_kanban_boards"), type_="foreignkey")
        batch.drop_column("number")
        batch.drop_column("board_id")
        batch.alter_column("column", type_=sa.String(32), existing_type=sa.String(40), existing_nullable=False)
    op.drop_table("board_columns")
    op.drop_index("uq_kanban_boards_default", table_name="kanban_boards")
    op.drop_table("kanban_boards")
