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
    # Only complete scopes survive: VARCHAR(200) cannot hold the list whole, and a cut mid-scope would
    # restore the corrupted value this revision exists to prevent.
    kept = LONG_SCOPES[:200].rsplit(",", 1)[0]
    assert _scopes(db, user_id) == kept
    assert kept == ",".join(f"scope-{index:03d}" for index in range(20))


def test_downgrade_drops_a_single_scope_that_does_not_fit(tmp_path: Path) -> None:
    db = tmp_path / "m0044_oversized.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0044")

    user_id = uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO user_github_pats (user_id, token_encrypted, scopes) VALUES (?, ?, ?)",
            (user_id, "encrypted", "scope-" + "x" * 240),
        )
        conn.commit()

    command.downgrade(cfg, "0043")

    # Nothing complete fits in VARCHAR(200), so no partial scope is kept.
    assert _scopes(db, user_id) is None
