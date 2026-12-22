"""0051 gives every card but the epic's controller its project's legacy repository link (D7, D8)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-21 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _insert_card(conn: sqlite3.Connection, card_id: str, project_id: str, board_id: str, number: int, type_: str) -> None:
    conn.execute(
        "INSERT INTO task_cards (id, project_id, board_id, number, type, title, description, \"column\", position, "
        "status, agentic_execution, requirement_refs, decision_keys, is_archived, auto_resume_attempts, "
        "auto_resume_pending, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'T', '', 'backlog', 0, 'idle', 1, '[]', '[]', 0, 0, 0, ?, ?)",
        (card_id, project_id, board_id, number, type_, NOW, NOW),
    )


def _seed_project(conn: sqlite3.Connection, project_id: str, board_id: str) -> None:
    conn.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, 'P', ?, ?)", (project_id, NOW, NOW))
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version, "
        "created_at, updated_at) VALUES (?, ?, 'SPEC', 'Kanban', 1, 3, 0, ?, ?)",
        (board_id, project_id, NOW, NOW),
    )


def test_upgrade_and_downgrade_0051(tmp_path: Path) -> None:
    db = tmp_path / "m0051.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0050")

    project_id, board_id, task_id, epic_card_id, later_link = _id(), _id(), _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        _seed_project(conn, project_id, board_id)
        for link_id, slug, position in ((project_id, "acme/demo", 0), (later_link, "acme/web", 1)):
            conn.execute(
                "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, "
                "position, created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', ?, ?, ?)",
                (link_id, project_id, f"https://github.com/{slug}", slug, position, NOW, NOW),
            )
        _insert_card(conn, task_id, project_id, board_id, 1, "task")
        _insert_card(conn, epic_card_id, project_id, board_id, 2, "epic")
        conn.commit()

    command.upgrade(cfg, "0051")

    assert "repository_id" in _columns(db, "task_cards")
    assert "default_repository_id" in _columns(db, "kanban_boards")
    with sqlite3.connect(db) as conn:
        rows = dict(conn.execute("SELECT id, repository_id FROM task_cards").fetchall())
        assert rows == {task_id: project_id, epic_card_id: None}
        assert conn.execute("SELECT default_repository_id FROM kanban_boards").fetchone() == (None,)
        # Only the controller may stay without a repository.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE task_cards SET repository_id = NULL WHERE id = ?", (task_id,))
        conn.execute("UPDATE task_cards SET repository_id = ? WHERE id = ?", (later_link, epic_card_id))

    command.downgrade(cfg, "0050")

    assert "repository_id" not in _columns(db, "task_cards")
    assert "default_repository_id" not in _columns(db, "kanban_boards")


def test_0051_refuses_cards_of_a_project_without_repository_link(tmp_path: Path) -> None:
    db = tmp_path / "m0051_orphan.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0050")
    project_id, board_id = _id(), _id()
    with sqlite3.connect(db) as conn:
        _seed_project(conn, project_id, board_id)
        _insert_card(conn, _id(), project_id, board_id, 1, "task")
        conn.commit()

    with pytest.raises(RuntimeError, match="without a repository link"):
        command.upgrade(cfg, "0051")
