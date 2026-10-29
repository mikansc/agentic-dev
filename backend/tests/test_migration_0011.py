"""0011 creates the usage tables (feature 020, ADR-0013); downgrade drops them."""

import sqlite3
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

USAGE_TABLES = {"usage_records", "usage_record_models"}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_upgrade_creates_usage_tables_and_downgrade_drops_them(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0011")
    with sqlite3.connect(db) as conn:
        assert USAGE_TABLES <= _tables(conn)
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'usage_records'").fetchone()[0]
        assert "run_xor_turn" in schema and "cost_only_when_complete" in schema
        # Deleting a project drops its usage (Q12); deleting an agent keeps it (Q11).
        assert 'REFERENCES projects (id) ON DELETE CASCADE' in schema
        assert 'REFERENCES agents (id) ON DELETE SET NULL' in schema
        assert 'REFERENCES agent_runs (id) ON DELETE CASCADE' in schema
    command.downgrade(cfg, "0010")
    with sqlite3.connect(db) as conn:
        assert not USAGE_TABLES & _tables(conn)
