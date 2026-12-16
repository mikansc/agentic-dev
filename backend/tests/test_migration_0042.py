"""0042 adds agent_runs.outcome / outcome_reason, nullable and without backfill (feature 039)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-16 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _insert_project(conn: sqlite3.Connection) -> str:
    pid = _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'Proj', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _insert_board(conn: sqlite3.Connection, project_id: str) -> str:
    bid = _id()
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
        "VALUES (?, ?, 'B', 'Board', 1, 1, 0)",
        (bid, project_id),
    )
    return bid


def _insert_card(conn: sqlite3.Connection, project_id: str, board_id: str) -> str:
    cid = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, epic_id, board_id, number, type, title, description, \"column\", "
        "position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, updated_at) "
        "VALUES (?, ?, NULL, ?, 1, 'task', 'Card', '', 'doing', 0, 'idle', 1, 0, '[]', '[]', ?, ?)",
        (cid, project_id, board_id, NOW, NOW),
    )
    return cid


def _insert_run(conn: sqlite3.Connection, project_id: str, card_id: str) -> str:
    rid = _id()
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, card_id, job_id, scope, target, step_index, agent_snapshot, output, "
        "skills_called, warnings, status) VALUES (?, ?, ?, ?, 'column', 'doing', 0, '{}', '', '[]', '[]', 'success')",
        (rid, project_id, card_id, _id()),
    )
    return rid


def _columns(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute("PRAGMA table_info(agent_runs)")}


def test_upgrade_adds_nullable_columns_and_downgrade_drops_them(tmp_path: Path) -> None:
    db = tmp_path / "m0042.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0041")

    with sqlite3.connect(db) as conn:
        project = _insert_project(conn)
        board = _insert_board(conn, project)
        card = _insert_card(conn, project, board)
        run = _insert_run(conn, project, card)
        conn.commit()

    assert "outcome" not in _columns(db)

    command.upgrade(cfg, "0042")

    with sqlite3.connect(db) as conn:
        assert {"outcome", "outcome_reason"} <= _columns(db)
        # Old rows stay NULL (no backfill).
        assert conn.execute("SELECT outcome, outcome_reason FROM agent_runs WHERE id = ?", (run,)).fetchone() == (
            None,
            None,
        )
        conn.execute("UPDATE agent_runs SET outcome = 'error', outcome_reason = 'x' WHERE id = ?", (run,))
        conn.commit()
        assert conn.execute("SELECT outcome, outcome_reason FROM agent_runs WHERE id = ?", (run,)).fetchone() == (
            "error",
            "x",
        )

    command.downgrade(cfg, "0041")

    columns = _columns(db)
    assert "outcome" not in columns and "outcome_reason" not in columns
