"""0050 keys clone_requests and runner_repo_stats by repository_id and adds batch_id (D12)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-20 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_and_downgrade_0050(tmp_path: Path) -> None:
    db = tmp_path / "m0050.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0049")

    project_id, runner_id, clone_req_id, owner_id, token_id = _id(), _id(), _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, 'P', ?, ?)", (project_id, NOW, NOW))
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, position, created_at, updated_at) "
            "VALUES (?, ?, 'https://github.com/acme/demo', 'acme/demo', 'main', 'docs/adr', 0, ?, ?)",
            (project_id, project_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO runners (id, owner_id, token_id, name, online, max_parallel, system_info, created_at, updated_at) "
            "VALUES (?, ?, ?, 'r1', 1, 2, '{}', ?, ?)",
            (runner_id, owner_id, token_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO clone_requests (id, project_id, runner_id, status, attempt, created_at, updated_at) "
            "VALUES (?, ?, ?, 'pending', 1, ?, ?)",
            (clone_req_id, project_id, runner_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO runner_repo_stats (runner_id, project_id, size_bytes) VALUES (?, ?, 12345)",
            (runner_id, project_id),
        )
        conn.commit()

    command.upgrade(cfg, "0050")

    assert {"repository_id", "batch_id"} <= _columns(db, "clone_requests")
    stat_cols = _columns(db, "runner_repo_stats")
    assert "repository_id" in stat_cols and "project_id" not in stat_cols
    with sqlite3.connect(db) as conn:
        req = conn.execute("SELECT repository_id, batch_id FROM clone_requests WHERE id = ?", (clone_req_id,)).fetchone()
        assert req == (project_id, None)
        stat = conn.execute("SELECT repository_id, size_bytes FROM runner_repo_stats WHERE runner_id = ?", (runner_id,)).fetchone()
        assert stat == (project_id, 12345)

    command.downgrade(cfg, "0049")

    assert "repository_id" not in _columns(db, "clone_requests")
    assert "project_id" in _columns(db, "runner_repo_stats")
    with sqlite3.connect(db) as conn:
        stat = conn.execute("SELECT project_id, size_bytes FROM runner_repo_stats WHERE runner_id = ?", (runner_id,)).fetchone()
        assert stat == (project_id, 12345)
