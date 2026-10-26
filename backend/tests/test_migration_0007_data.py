"""0007 adds user accounts: old tokens are dropped and old authorship becomes legacy (research R11)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_tokens_are_dropped_and_authorship_is_kept_as_legacy(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0006")
    project, delivery = uuid.uuid4().hex, uuid.uuid4().hex
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO personal_access_tokens (id, owner_username, name, scope, token_hash, token_prefix)"
            " VALUES (?, 'admin', 'laptop', 'write', 'h', 'agd_pat_x')",
            (uuid.uuid4().hex,),
        )
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
            (project,),
        )
        conn.execute(
            "INSERT INTO deliveries (id, project_id, title, objective, phase, archived_at, archived_by, archive_reason)"
            " VALUES (?, ?, 'D', '', 'discovery', '2026-10-24 10:00:00', 'admin', 'done')",
            (delivery, project),
        )
        conn.execute(
            "INSERT INTO delivery_archive_events (id, delivery_id, action, actor, phase, created_at)"
            " VALUES (?, ?, 'archive', 'admin', 'discovery', '2026-10-24 10:00:00')",
            (uuid.uuid4().hex, delivery),
        )
        conn.execute(
            "INSERT INTO delivery_deletions (id, delivery_id, project_id, title, deleted_by, deleted_at)"
            " VALUES (?, ?, ?, 'Gone', 'local', '2026-10-24 10:00:00')",
            (uuid.uuid4().hex, uuid.uuid4().hex, project),
        )
        conn.commit()

    command.upgrade(cfg, "0007")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"users", "sessions", "github_authorizations", "audit_events"} <= tables
        assert conn.execute("SELECT COUNT(*) FROM personal_access_tokens").fetchone() == (0,)
        assert "owner_id" in _columns(conn, "personal_access_tokens")
        assert "owner_username" not in _columns(conn, "personal_access_tokens")
        assert conn.execute("SELECT archived_by, archived_by_id FROM deliveries").fetchall() == [("admin", None)]
        assert conn.execute("SELECT actor, actor_id FROM delivery_archive_events").fetchall() == [("admin", None)]
        assert conn.execute("SELECT deleted_by, deleted_by_id FROM delivery_deletions").fetchall() == [("local", None)]
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone() == (0,)

    command.downgrade(cfg, "0006")
    with sqlite3.connect(db) as conn:
        assert "owner_username" in _columns(conn, "personal_access_tokens")
        assert "archived_by_id" not in _columns(conn, "deliveries")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "users" not in tables


def test_only_one_root_admin(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0007")
    insert = "INSERT INTO users (id, email, role, status, is_root) VALUES (?, ?, 'admin', 'pending', ?)"
    with sqlite3.connect(db) as conn:
        conn.execute(insert, (uuid.uuid4().hex, "a@x.com", True))
        conn.execute(insert, (uuid.uuid4().hex, "b@x.com", False))
        conn.execute(insert, (uuid.uuid4().hex, "c@x.com", False))
        try:
            conn.execute(insert, (uuid.uuid4().hex, "d@x.com", True))
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover
            raise AssertionError("a second root was accepted")
