"""0062 adds agents.actions (NOT NULL, default []) and agents.rollout_summary (nullable) (epic 1cc2aba3, D4/D12/D13)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-24 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def test_upgrade_and_downgrade_0062(tmp_path: Path) -> None:
    db = tmp_path / "m0062.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0061")

    with sqlite3.connect(db) as conn:
        project, agent = _id(), _id()
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        conn.execute(
            "INSERT INTO agents (id, project_id, name, description, model_id, prompt, skills, command, can_write, "
            "version, created_at, updated_at) VALUES (?, ?, 'Dev', '', NULL, 'p', '[]', NULL, 0, 1, ?, ?)",
            (agent, project, NOW, NOW),
        )
        conn.commit()

    command.upgrade(cfg, "0062")

    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(agents)")}
        assert columns["actions"][3] == 1  # NOT NULL
        assert columns["rollout_summary"][3] == 0  # nullable
        assert conn.execute(
            "SELECT actions, rollout_summary FROM agents WHERE id = ?", (agent,)
        ).fetchone() == ("[]", None)
        # Partial unique indexes on agents must survive SQLite batch_alter_table recreation.
        global_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'uq_agents_global_name'"
        ).fetchone()
        project_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'uq_agents_project_name'"
        ).fetchone()
        assert global_sql is not None and "project_id IS NULL" in global_sql[0]
        assert project_sql is not None and "project_id IS NOT NULL" in project_sql[0]

    command.downgrade(cfg, "0061")

    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(agents)")}
        assert not ({"actions", "rollout_summary"} & set(columns))

    command.upgrade(cfg, "0062")
