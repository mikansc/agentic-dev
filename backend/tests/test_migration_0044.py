"""0044 turns user_github_pats.scopes into TEXT so long scope lists are stored whole (issue #333)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

LONG_SCOPES = ",".join(f"scope-{index:03d}" for index in range(30))


def _scopes_type(db: Path) -> str:
    with sqlite3.connect(db) as conn:
        column = next(row for row in conn.execute("PRAGMA table_info(user_github_pats)") if row[1] == "scopes")
    return column[2]


def _scopes(db: Path, user_id: str) -> str | None:
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT scopes FROM user_github_pats WHERE user_id = ?", (user_id,)).fetchone()[0]


def test_upgrade_keeps_the_whole_scope_list_and_downgrade_truncates_it(tmp_path: Path) -> None:
    db = tmp_path / "m0044.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0043")

    user_id = uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO user_github_pats (user_id, token_encrypted, scopes) VALUES (?, ?, ?)",
            (user_id, "encrypted", LONG_SCOPES),
        )
        conn.commit()

    assert _scopes_type(db).upper() == "VARCHAR(200)"

    command.upgrade(cfg, "0044")

    assert _scopes_type(db).upper() == "TEXT"
    # Existing values are preserved: the migration does not rewrite them.
    assert _scopes(db, user_id) == LONG_SCOPES

    command.downgrade(cfg, "0043")

    assert _scopes_type(db).upper() == "VARCHAR(200)"
    assert _scopes(db, user_id) == LONG_SCOPES[:200]
