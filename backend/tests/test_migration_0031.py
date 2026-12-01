"""0031 adds task_cards.agentic_execution, true for existing and new cards (execução agêntica por card, D2)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _id() -> str:
    return uuid.uuid4().hex


def _card(conn: sqlite3.Connection, project: str, board: str, number: int) -> str:
    cid = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, board_id, number, title, description, \"column\", position, "
        "status, is_archived, requirement_refs, decision_keys) "
        "VALUES (?, ?, ?, ?, 'C', '', 'backlog', 0, 'idle', 0, '[]', '[]')",
        (cid, project, board, number),
    )
    return cid


def test_upgrade_defaults_existing_and_new_cards_to_true(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0030")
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
        existing = _card(conn, project, board, 1)
        conn.commit()

    command.upgrade(cfg, "0031")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert columns["agentic_execution"][3] == 1  # NOT NULL
        # Existing cards keep running agents.
        assert conn.execute("SELECT agentic_execution FROM task_cards WHERE id = ?", (existing,)).fetchone() == (1,)
        # New cards that omit the column get the server default too.
        new = _card(conn, project, board, 2)
        assert conn.execute("SELECT agentic_execution FROM task_cards WHERE id = ?", (new,)).fetchone() == (1,)

    command.downgrade(cfg, "0030")
    with sqlite3.connect(db) as conn:
        assert "agentic_execution" not in {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}

    command.upgrade(cfg, "0031")
