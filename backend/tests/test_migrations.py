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
