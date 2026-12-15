"""0038 makes agents.project_id nullable and replaces uq_agents_project_id with partial unique indexes."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config


def _id() -> str:
    return uuid.uuid4().hex


def _insert_project(conn: sqlite3.Connection, name: str = "Proj") -> str:
    pid = _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, ?, 'https://github.com/a/b', 'main')",
        (pid, name),
    )
    return pid


def _insert_agent(conn: sqlite3.Connection, project_id: str | None, name: str) -> str:
    aid = _id()
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, prompt, skills, can_write, version) "
        "VALUES (?, ?, ?, '', 'p', '[]', 0, 1)",
        (aid, project_id, name),
    )
    return aid


def test_upgrade_enforces_partial_uniqueness_and_downgrade_guards_globals(tmp_path: Path) -> None:
    db = tmp_path / "m0038.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0037")

    with sqlite3.connect(db) as conn:
        proj_a = _insert_project(conn, "A")
        proj_b = _insert_project(conn, "B")
        _insert_agent(conn, proj_a, "Reviewer")

    command.upgrade(cfg, "0038")

    with sqlite3.connect(db) as conn:
        # Global agent allowed; same name as local agent allowed; duplicate global rejected.
        _insert_agent(conn, None, "Reviewer")
        with pytest.raises(sqlite3.IntegrityError):
            _insert_agent(conn, None, "Reviewer")
        # Duplicate local in same project rejected; same name in another project allowed.
        with pytest.raises(sqlite3.IntegrityError):
            _insert_agent(conn, proj_a, "Reviewer")
        _insert_agent(conn, proj_b, "Reviewer")

    # Downgrade refuses while global agents exist.
    with pytest.raises(RuntimeError, match="Cannot downgrade migration 0038"):
        command.downgrade(cfg, "0037")

    # Removing global agents lets downgrade restore NOT NULL and uq_agents_project_id.
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM agents WHERE project_id IS NULL")
    command.downgrade(cfg, "0037")

    with sqlite3.connect(db) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            _insert_agent(conn, None, "GlobalRejected")
