"""0014 adds the handoff tables and flags (feature 027, ADR-0017); downgrade removes them."""

import sqlite3
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_adds_handoff_schema_and_downgrade_removes_it(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0014")
    with sqlite3.connect(db) as conn:
        assert {"handoff_produces", "handoff_consumes"} <= _columns(conn, "board_columns")
        assert {"produced_handoff", "consumed_handoff_id"} <= _columns(conn, "agent_runs")
        # Existing columns keep their behaviour: both flags off.
        on = conn.execute(
            "SELECT count(*) FROM board_columns WHERE handoff_produces OR handoff_consumes"
        ).fetchone()[0]
        assert on == 0
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'card_handoffs'").fetchone()[0]
        assert "uq_card_handoffs_card_column_version" in schema
        assert "REFERENCES task_cards (id) ON DELETE CASCADE" in schema
        assert "REFERENCES agent_runs (id) ON DELETE SET NULL" in schema
    command.downgrade(cfg, "0013")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "card_handoffs" not in tables
        assert "handoff_produces" not in _columns(conn, "board_columns")
        assert "produced_handoff" not in _columns(conn, "agent_runs")
