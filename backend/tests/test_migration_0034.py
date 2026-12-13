"""0034 adds task_cards.type, `task` for existing and new cards (tipos de card no Kanban, D1)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _id() -> str:
    return uuid.uuid4().hex


def _card(conn: sqlite3.Connection, project: str, board: str, number: int, title: str = "C") -> str:
    cid = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, board_id, number, title, description, \"column\", position, "
        "status, is_archived, requirement_refs, decision_keys) "
        "VALUES (?, ?, ?, ?, ?, 'desc', 'backlog', 0, 'idle', 0, '[]', '[]')",
        (cid, project, board, number, title),
    )
    return cid


def test_upgrade_defaults_every_card_to_task_and_downgrade_drops_the_column(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        project, board = _id(), _id()
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
            (project,),
        )
        conn.execute(
            "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
            "VALUES (?, ?, 'P', 'P', 1, 10, 0)",
            (board, project),
        )
        existing = _card(conn, project, board, 1, "Antigo")
        conn.commit()
        before = conn.execute(
            "SELECT title, description, \"column\", position, status FROM task_cards WHERE id = ?", (existing,)
        ).fetchone()

    command.upgrade(cfg, "0034")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert columns["type"][2] == "VARCHAR(32)"
        assert columns["type"][3] == 1  # NOT NULL
        # The preexisting card becomes Tarefa and no other field changes.
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (existing,)).fetchone() == ("task",)
        assert (
            conn.execute(
                "SELECT title, description, \"column\", position, status FROM task_cards WHERE id = ?", (existing,)
            ).fetchone()
            == before
        )
        # Direct inserts that omit the column get the server default too.
        new = _card(conn, project, board, 2)
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (new,)).fetchone() == ("task",)
        # No index and no CHECK constraint is created for the type.
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(task_cards)")}
        assert "ix_task_cards_type" not in indexes
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'task_cards'").fetchone()[0]
        assert "CHECK" not in schema

    command.downgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        assert "type" not in {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}
        # The other data survives the downgrade.
        assert conn.execute("SELECT title, status FROM task_cards WHERE id = ?", (existing,)).fetchone() == (
            "Antigo",
            "idle",
        )

    command.upgrade(cfg, "0034")
