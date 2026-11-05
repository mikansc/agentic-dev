"""0019 imports the free-text `agents.model` values into the model catalog and links the agents by `model_id`."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _project(conn: sqlite3.Connection) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _agent(conn: sqlite3.Connection, pid: str, name: str, model: str | None, version: int = 3) -> str:
    aid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model, prompt, skills, command, can_write, version)"
        " VALUES (?, ?, ?, '', ?, 'p', '[]', NULL, 0, ?)",
        (aid, pid, name, model, version),
    )
    return aid


def test_distinct_models_become_catalog_entries_and_agents_are_linked(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        first, second = _project(conn), _project(conn)
        a1 = _agent(conn, first, "A1", "sonnet")
        a2 = _agent(conn, first, "A2", "  sonnet ")
        a3 = _agent(conn, second, "A3", "sonnet")
        a4 = _agent(conn, second, "A4", "opus")
        blank = _agent(conn, second, "Blank", "   ")
        none = _agent(conn, second, "None", None)
        conn.commit()

    command.upgrade(cfg, "0019")
    with sqlite3.connect(db) as conn:
        entries = conn.execute("SELECT id, title, identifier, harness FROM model_catalog ORDER BY identifier").fetchall()
        assert [(t, i, h) for _, t, i, h in entries] == [("opus", "opus", "claude"), ("sonnet", "sonnet", "claude")]
        ids = {identifier: entry_id for entry_id, _, identifier, _ in entries}
        linked = dict(conn.execute("SELECT id, model_id FROM agents").fetchall())
        assert linked[a1] == linked[a2] == linked[a3] == ids["sonnet"]
        assert linked[a4] == ids["opus"]
        assert linked[blank] is None and linked[none] is None
        # Nothing the runner executes changed: the versions stay.
        assert {v for (v,) in conn.execute("SELECT version FROM agents")} == {3}
        assert "model" not in {row[1] for row in conn.execute("PRAGMA table_info(agents)")}


def test_catalog_stays_empty_without_models(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        _agent(conn, _project(conn), "A", None)
        conn.commit()
    command.upgrade(cfg, "0019")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM model_catalog").fetchone() == (0,)


def test_downgrade_restores_the_identifier_on_the_agents(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        with_model = _agent(conn, pid, "A", " opus ")
        without = _agent(conn, pid, "B", None)
        conn.commit()
    command.upgrade(cfg, "0019")
    command.downgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        models = dict(conn.execute("SELECT id, model FROM agents").fetchall())
        assert models == {with_model: "opus", without: None}
        tables = {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "model_catalog" not in tables
    command.upgrade(cfg, "0019")
