"""0056 adds discover_ideas.started_at, started_by_id and context_revision without touching existing ideas
(epic a3d8de89, D1/D6)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-23 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _insert_idea(conn: sqlite3.Connection, project: str, status: str) -> str:
    idea = _id()
    conn.execute(
        "INSERT INTO discover_ideas (id, project_id, kind, title, initial_text, status, created_at, updated_at) "
        "VALUES (?, ?, 'product', 'Ideia', 'Texto', ?, ?, ?)",
        (idea, project, status, NOW, NOW),
    )
    return idea


def test_upgrade_and_downgrade_0056(tmp_path: Path) -> None:
    db = tmp_path / "m0056.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0055")

    with sqlite3.connect(db) as conn:
        project = _id()
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        refining = _insert_idea(conn, project, "refining")
        closed = _insert_idea(conn, project, "closed")
        conn.commit()

    command.upgrade(cfg, "0056")

    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(discover_ideas)")}
        assert columns["started_at"][3] == 0 and columns["started_by_id"][3] == 0  # nullable
        assert columns["context_revision"][3] == 1  # NOT NULL
        # No backfill: ideas that predate the migration are not marked as started.
        for idea in (refining, closed):
            assert conn.execute(
                "SELECT started_at, started_by_id, context_revision FROM discover_ideas WHERE id = ?", (idea,)
            ).fetchone() == (None, None, 0)
        assert conn.execute("SELECT status FROM discover_ideas WHERE id = ?", (closed,)).fetchone() == ("closed",)
        started_fks = [
            row for row in conn.execute("PRAGMA foreign_key_list(discover_ideas)") if row[3] == "started_by_id"
        ]
        assert [(row[2], row[6]) for row in started_fks] == [("users", "SET NULL")]
        awaiting = _insert_idea(conn, project, "awaiting")
        conn.commit()

    command.downgrade(cfg, "0055")

    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(discover_ideas)")}
        assert not ({"started_at", "started_by_id", "context_revision"} & columns)
        assert conn.execute("SELECT status FROM discover_ideas WHERE id = ?", (awaiting,)).fetchone() == ("refining",)
        assert conn.execute("SELECT status FROM discover_ideas WHERE id = ?", (closed,)).fetchone() == ("closed",)

    command.upgrade(cfg, "0056")
