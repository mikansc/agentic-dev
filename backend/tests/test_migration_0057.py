"""0057 creates discover_idea_files, unique per idea and name, deleted with the idea (epic a3d8de89, D2)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-23 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _insert_file(conn: sqlite3.Connection, idea: str, name: str, key: str) -> None:
    conn.execute(
        "INSERT INTO discover_idea_files (id, idea_id, name, name_key, content, char_count, byte_size, created_at) "
        "VALUES (?, ?, ?, ?, 'texto', 5, 5, ?)",
        (_id(), idea, name, key, NOW),
    )


def test_upgrade_and_downgrade_0057(tmp_path: Path) -> None:
    db = tmp_path / "m0057.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0056")

    with sqlite3.connect(db) as conn:
        project, idea = _id(), _id()
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        conn.execute(
            "INSERT INTO discover_ideas (id, project_id, kind, title, initial_text, status, created_at, updated_at) "
            "VALUES (?, ?, 'product', 'Ideia', 'Texto', 'awaiting', ?, ?)",
            (idea, project, NOW, NOW),
        )
        conn.commit()

    command.upgrade(cfg, "0057")

    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(discover_idea_files)")}
        assert set(columns) == {
            "id", "idea_id", "name", "name_key", "content", "char_count", "byte_size", "created_by_id", "created_at"
        }
        assert columns["created_by_id"][3] == 0  # nullable
        assert all(columns[name][3] == 1 for name in ("idea_id", "name", "name_key", "content", "char_count"))
        fks = {row[3]: (row[2], row[6]) for row in conn.execute("PRAGMA foreign_key_list(discover_idea_files)")}
        assert fks == {"idea_id": ("discover_ideas", "CASCADE"), "created_by_id": ("users", "SET NULL")}

        _insert_file(conn, idea, "Notas.md", "notas.md")
        _insert_file(conn, idea, "outro.md", "outro.md")
        with pytest.raises(sqlite3.IntegrityError):  # same name_key on the same idea
            _insert_file(conn, idea, "NOTAS.md", "notas.md")
        conn.execute("DELETE FROM discover_ideas WHERE id = ?", (idea,))
        assert conn.execute("SELECT count(*) FROM discover_idea_files").fetchone() == (0,)
        conn.commit()

    command.downgrade(cfg, "0056")

    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "discover_idea_files" not in tables

    command.upgrade(cfg, "0057")
