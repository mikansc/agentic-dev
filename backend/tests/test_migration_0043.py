"""0043 adds runner_repo_stats.clone_path, nullable and without backfill (issue #256)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _columns(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute("PRAGMA table_info(runner_repo_stats)")}


def test_upgrade_adds_nullable_path_and_downgrade_drops_it(tmp_path: Path) -> None:
    db = tmp_path / "m0043.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0042")

    runner_id, project_id = uuid.uuid4().hex, uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO runner_repo_stats (runner_id, project_id, size_bytes) VALUES (?, ?, 10)",
            (runner_id, project_id),
        )
        conn.commit()

    assert "clone_path" not in _columns(db)

    command.upgrade(cfg, "0043")

    with sqlite3.connect(db) as conn:
        assert "clone_path" in _columns(db)
        # Old rows stay NULL (no backfill): the API falls back to `<root>/<repo>`.
        assert (
            conn.execute(
                "SELECT clone_path FROM runner_repo_stats WHERE runner_id = ? AND project_id = ?",
                (runner_id, project_id),
            ).fetchone()
            == (None,)
        )
        conn.execute(
            "UPDATE runner_repo_stats SET clone_path = '/home/dev/code/design-system' "
            "WHERE runner_id = ? AND project_id = ?",
            (runner_id, project_id),
        )
        conn.commit()
        assert conn.execute(
            "SELECT clone_path FROM runner_repo_stats WHERE runner_id = ? AND project_id = ?",
            (runner_id, project_id),
        ).fetchone() == ("/home/dev/code/design-system",)

    command.downgrade(cfg, "0042")

    assert "clone_path" not in _columns(db)
