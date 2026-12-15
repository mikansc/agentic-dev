"""0039 creates the notes table, indexes, and foreign keys (ADR bc12fa44-D1)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _id() -> str:
    return uuid.uuid4().hex


def _insert_user(conn: sqlite3.Connection, login: str = "alice") -> str:
    uid = _id()
    conn.execute(
        "INSERT INTO users (id, email, github_login, role, status, is_root) VALUES (?, ?, ?, 'member', 'active', 0)",
        (uid, f"{login}@example.com", login),
    )
    return uid


def _insert_project(conn: sqlite3.Connection, name: str = "Proj") -> str:
    pid = _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, ?, 'https://github.com/a/b', 'main')",
        (pid, name),
    )
    return pid


def test_upgrade_creates_notes_and_downgrade_removes_it(tmp_path: Path) -> None:
    db = tmp_path / "m0039.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0038")

    with sqlite3.connect(db) as conn:
        user_id = _insert_user(conn)
        project_id = _insert_project(conn)

    command.upgrade(cfg, "0039")

    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
        assert columns == {
            "id",
            "user_id",
            "project_id",
            "text",
            "status",
            "archived_at",
            "created_at",
            "updated_at",
        }
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(notes)")}
        assert "ix_notes_user_status_updated" in indexes
        assert "ix_notes_user_project_updated" in indexes

        note_id = _id()
        conn.execute(
            "INSERT INTO notes (id, user_id, project_id, text) VALUES (?, ?, ?, ?)",
            (note_id, user_id, project_id, "Remember to refactor"),
        )
        row = conn.execute("SELECT status, archived_at FROM notes WHERE id = ?", (note_id,)).fetchone()
        assert row == ("active", None)

        # Deleting the project preserves the note with project_id set to NULL (ON DELETE SET NULL).
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        row_after = conn.execute("SELECT project_id FROM notes WHERE id = ?", (note_id,)).fetchone()
        assert row_after == (None,)

    command.downgrade(cfg, "0038")

    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "notes" not in tables
