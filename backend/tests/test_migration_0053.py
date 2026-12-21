"""0053 charges card executions to their card's repository (or the legacy link) and leaves the project level NULL (D18)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config
from tests.test_migration_0050 import _seed_project

NOW = "2026-12-21 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _link(conn: sqlite3.Connection, project_id: str, slug: str, position: int) -> str:
    link_id = _id()
    conn.execute(
        "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, position, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', ?, ?, ?)",
        (link_id, project_id, f"https://github.com/{slug}", slug, position, NOW, NOW),
    )
    return link_id


def _run(conn: sqlite3.Connection, project_id: str, card_id: str) -> str:
    run_id = _id()
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, card_id, job_id, scope, target, step_index, agent_snapshot, output, "
        "skills_called, warnings, status) VALUES (?, ?, ?, ?, 'column', 'doing', 0, '{}', '', '[]', '[]', 'success')",
        (run_id, project_id, card_id, _id()),
    )
    return run_id


def _record(conn: sqlite3.Connection, project_id: str, source: str, run_id: str | None = None) -> str:
    record_id = _id()
    conn.execute(
        "INSERT INTO usage_records (id, agent_run_id, project_id, source, agent_name, run_status, occurred_at, state, "
        "input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'Dev', 'success', ?, 'none', 0, 0, 0, 0, ?, ?)",
        (record_id, run_id, project_id, source, NOW, NOW, NOW),
    )
    return record_id


def test_upgrade_and_downgrade_0053(tmp_path: Path) -> None:
    db = tmp_path / "m0053.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0052")

    project_id, board_id, card_id = _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        _seed_project(conn, project_id, board_id)
        legacy = _link(conn, project_id, "acme/api", 0)
        web = _link(conn, project_id, "acme/web", 1)
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, repository_id, number, type, title, description, "
            "\"column\", position, status, agentic_execution, requirement_refs, decision_keys, is_archived, "
            "auto_resume_attempts, auto_resume_pending, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 1, 'task', 'T', '', 'backlog', 0, 'idle', 1, '[]', '[]', 0, 0, 0, ?, ?)",
            (card_id, project_id, board_id, web, NOW, NOW),
        )
        with_card = _record(conn, project_id, "card", _run(conn, project_id, card_id))
        # The run (and its card) is gone: the record falls back to the legacy link.
        orphan = _record(conn, project_id, "card")
        planning = {source: _record(conn, project_id, source) for source in ("discover", "epic", "backend")}
        conn.commit()

    command.upgrade(cfg, "0053")

    assert "repository_id" in _columns(db, "usage_records")
    with sqlite3.connect(db) as conn:
        rows = dict(conn.execute("SELECT id, repository_id FROM usage_records").fetchall())
        assert rows[with_card] == web
        assert rows[orphan] == legacy
        assert [rows[record] for record in planning.values()] == [None, None, None]
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(usage_records)")}
        assert "ix_usage_records_project_id_repository_id" in indexes

    command.downgrade(cfg, "0052")

    assert "repository_id" not in _columns(db, "usage_records")
