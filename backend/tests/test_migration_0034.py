"""0034 adds model_catalog.available_efforts and agents.effort without backfill (epic f075e931, D2)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-12 00:00:00"


def _insert_project(conn: sqlite3.Connection) -> str:
    project = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (project,),
    )
    return project


def _insert_model(conn: sqlite3.Connection, title: str, identifier: str) -> str:
    model = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO model_catalog (id, title, identifier, harness, instructor_mode, created_at, updated_at) "
        "VALUES (?, ?, ?, 'claude', 'auto', ?, ?)",
        (model, title, identifier, NOW, NOW),
    )
    return model


def _insert_agent(conn: sqlite3.Connection, project: str, model: str | None, name: str = "Dev") -> str:
    agent = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model_id, prompt, skills, command, can_write, "
        "version, created_at, updated_at) VALUES (?, ?, ?, '', ?, 'p', '[]', NULL, 0, 1, ?, ?)",
        (agent, project, name, model, NOW, NOW),
    )
    return agent


def test_upgrade_leaves_existing_models_without_efforts_and_agents_without_effort(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        project = _insert_project(conn)
        model = _insert_model(conn, "Sonnet", "claude-sonnet-4")
        agent = _insert_agent(conn, project, model)
        conn.commit()

    command.upgrade(cfg, "0034")
    with sqlite3.connect(db) as conn:
        model_columns = {row[1]: row for row in conn.execute("PRAGMA table_info(model_catalog)")}
        agent_columns = {row[1]: row for row in conn.execute("PRAGMA table_info(agents)")}
        # NOT NULL with a default, so existing and new models read [] and the feature starts disabled.
        assert model_columns["available_efforts"][3] == 1
        assert conn.execute("SELECT available_efforts FROM model_catalog WHERE id = ?", (model,)).fetchone() == ("[]",)
        # Nullable: existing agents keep no effort.
        assert agent_columns["effort"][3] == 0
        assert agent_columns["effort"][2] == "VARCHAR(20)"
        assert conn.execute("SELECT effort FROM agents WHERE id = ?", (agent,)).fetchone() == (None,)

        # A model inserted without the column also gets the server default.
        new_model = _insert_model(conn, "Opus", "claude-opus-4")
        assert conn.execute("SELECT available_efforts FROM model_catalog WHERE id = ?", (new_model,)).fetchone() == (
            "[]",
        )

    command.downgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        assert "available_efforts" not in {row[1] for row in conn.execute("PRAGMA table_info(model_catalog)")}
        assert "effort" not in {row[1] for row in conn.execute("PRAGMA table_info(agents)")}

    command.upgrade(cfg, "0034")
