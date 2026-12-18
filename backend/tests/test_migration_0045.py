"""0045 adds the automatic-resume state to task_cards, with defaults for existing cards."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NEW_COLUMNS = {
    "runner_disconnected_at",
    "auto_resume_attempts",
    "auto_resume_window_started_at",
    "auto_resume_pending",
}
NOW = "2026-12-18 00:00:00"


def _columns(db: Path) -> dict[str, tuple[object, ...]]:
    with sqlite3.connect(db) as conn:
        return {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}


def test_upgrade_defaults_existing_cards_and_downgrade_drops_the_columns(tmp_path: Path) -> None:
    db = tmp_path / "m0045.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0044")

    card_id = uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, number, type, title, description, \"column\", "
            "position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, updated_at) "
            "VALUES (?, 'p1', 'b1', 1, 'task', 'Existing', '', 'doing', 0, 'idle', 1, 0, '[]', '[]', ?, ?)",
            (card_id, NOW, NOW),
        )
        conn.commit()

    assert not (set(_columns(db)) & NEW_COLUMNS)

    command.upgrade(cfg, "0045")

    columns = _columns(db)
    assert set(columns) >= NEW_COLUMNS
    assert columns["runner_disconnected_at"][3] == 0  # nullable (PRAGMA notnull)
    assert columns["auto_resume_attempts"][3] == 1
    assert columns["auto_resume_window_started_at"][3] == 0
    assert columns["auto_resume_pending"][3] == 1
    assert str(columns["auto_resume_attempts"][4]) in ("0", "'0'")
    assert str(columns["auto_resume_pending"][4]) in ("0", "false", "'0'", "'false'")

    with sqlite3.connect(db) as conn:
        # Existing cards start with no disconnect, zero attempts and no pending automatic resume.
        row = conn.execute(
            "SELECT runner_disconnected_at, auto_resume_attempts, auto_resume_window_started_at, "
            "auto_resume_pending FROM task_cards WHERE id = ?",
            (card_id,),
        ).fetchone()
        assert row == (None, 0, None, 0)
        conn.execute(
            "UPDATE task_cards SET runner_disconnected_at = ?, auto_resume_attempts = 3, "
            "auto_resume_window_started_at = ?, auto_resume_pending = 1 WHERE id = ?",
            (NOW, NOW, card_id),
        )
        conn.commit()
        assert conn.execute(
            "SELECT runner_disconnected_at, auto_resume_attempts, auto_resume_window_started_at, "
            "auto_resume_pending FROM task_cards WHERE id = ?",
            (card_id,),
        ).fetchone() == (NOW, 3, NOW, 1)

    command.downgrade(cfg, "0044")

    assert not (set(_columns(db)) & NEW_COLUMNS)
