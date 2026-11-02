"""0015 adds the slot limit, the setup command and queued_at (feature 028, ADR-0018); downgrade removes them."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _indexes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA index_list({table})")}


def test_upgrade_adds_worktree_schema_and_downgrade_removes_it(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0014")
    pid = uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
            (pid,),
        )
    command.upgrade(cfg, "0015")
    with sqlite3.connect(db) as conn:
        assert {"max_parallel", "worktree_setup_command"} <= _columns(conn, "projects")
        assert "queued_at" in _columns(conn, "task_cards")
        assert "queued_at" in _columns(conn, "delivery_stage_data")
        assert "ix_task_cards_project_queued" in _indexes(conn, "task_cards")
        # Existing projects get the default limit and no setup command.
        row = conn.execute("SELECT max_parallel, worktree_setup_command FROM projects WHERE id = ?", (pid,)).fetchone()
        assert row == (2, None)
        conn.execute("UPDATE projects SET max_parallel = 8 WHERE id = ?", (pid,))
        conn.execute("UPDATE projects SET max_parallel = 1 WHERE id = ?", (pid,))
        for invalid in (0, 9):
            with pytest.raises(sqlite3.IntegrityError, match="max_parallel"):
                conn.execute("UPDATE projects SET max_parallel = ? WHERE id = ?", (invalid, pid))
    command.downgrade(cfg, "0014")
    with sqlite3.connect(db) as conn:
        assert not {"max_parallel", "worktree_setup_command"} & _columns(conn, "projects")
        assert "queued_at" not in _columns(conn, "task_cards")
        assert "queued_at" not in _columns(conn, "delivery_stage_data")
        assert "ix_task_cards_project_queued" not in _indexes(conn, "task_cards")
