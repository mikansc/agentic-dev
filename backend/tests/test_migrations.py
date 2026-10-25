import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from tests.test_migration_0002_data import alembic_config

BACKEND = Path(__file__).resolve().parents[1]


def test_migration_matches_models(tmp_path: Path) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{tmp_path / 'm.db'}")
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if models drifted from the migrations
    command.downgrade(cfg, "base")


def test_0005_creates_the_single_app_settings_row(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0005")
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT id, instance_name, new_project_auto_advance FROM app_settings").fetchall()
        assert rows == [(1, None, "{}")]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO app_settings (id, new_project_auto_advance) VALUES (2, '{}')")

    command.downgrade(cfg, "0004")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "app_settings" not in tables


def test_0006_creates_personal_access_tokens_with_indexes(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0006")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(personal_access_tokens)")}
        assert columns == {
            "id",
            "owner_username",
            "name",
            "scope",
            "token_hash",
            "token_prefix",
            "expires_at",
            "last_used_at",
            "revoked_at",
            "created_at",
            "updated_at",
        }
        indexes = {row[1]: row[2] for row in conn.execute("PRAGMA index_list(personal_access_tokens)")}
        unique_columns = {
            conn.execute(f"PRAGMA index_info({name!r})").fetchone()[2] for name, unique in indexes.items() if unique
        }
        assert "token_hash" in unique_columns
        assert "ix_personal_access_tokens_owner_username" in indexes

    command.downgrade(cfg, "0005")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "personal_access_tokens" not in tables
