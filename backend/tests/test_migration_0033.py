"""0033 adds the external removal and clone lifecycle columns to runner_repo_stats (epic 2866c246, D6)."""

import sqlite3
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

COLUMNS = {"runner_id", "project_id", "size_bytes", "measured_at", "dirty", "branch"}
NEW_COLUMNS = {"removed_externally_at", "removal_reason", "worktrees_size_bytes", "last_used_at"}


def test_0033_adds_the_lifecycle_columns_as_nullable(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0032")
    with sqlite3.connect(db) as conn:
        assert {row[1] for row in conn.execute("PRAGMA table_info(runner_repo_stats)")} == COLUMNS

    command.upgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(runner_repo_stats)")}
        assert set(columns) == COLUMNS | NEW_COLUMNS
        # Existing measurements keep their size and stay without a removal warning.
        assert all(columns[name][3] == 0 for name in NEW_COLUMNS)  # nullable

    command.downgrade(cfg, "0032")
    with sqlite3.connect(db) as conn:
        assert {row[1] for row in conn.execute("PRAGMA table_info(runner_repo_stats)")} == COLUMNS

    command.upgrade(cfg, "0033")
