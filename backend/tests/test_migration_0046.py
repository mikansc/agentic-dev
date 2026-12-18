"""0046 adds the machine and protocol owning a card's in-flight job (v15 reconnect grace across restarts)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NEW_COLUMNS = {"current_runner_id", "current_runner_protocol_version"}
NOW = "2026-12-18 00:00:00"


def _columns(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}


def test_upgrade_adds_nullable_columns_without_backfill_and_downgrade_drops_them(tmp_path: Path) -> None:
    db = tmp_path / "m0046.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0045")

    card_id = uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, number, type, title, description, \"column\", "
            "position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, updated_at) "
            "VALUES (?, 'p1', 'b1', 1, 'task', 'Existing', '', 'doing', 0, 'running', 1, 0, '[]', '[]', ?, ?)",
            (card_id, NOW, NOW),
        )
        conn.commit()

    assert not (_columns(db) & NEW_COLUMNS)

    command.upgrade(cfg, "0046")

    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert columns["current_runner_id"][3] == 0  # nullable
        assert columns["current_runner_protocol_version"][3] == 0
        # Existing running jobs were dispatched by a backend that did not record the owner: no backfill.
        assert conn.execute(
            "SELECT current_runner_id, current_runner_protocol_version FROM task_cards WHERE id = ?",
            (card_id,),
        ).fetchone() == (None, None)
        conn.execute(
            "UPDATE task_cards SET current_runner_id = ?, current_runner_protocol_version = 15 WHERE id = ?",
            (uuid.uuid4().hex, card_id),
        )
        conn.commit()

    command.downgrade(cfg, "0045")

    assert not (_columns(db) & NEW_COLUMNS)
