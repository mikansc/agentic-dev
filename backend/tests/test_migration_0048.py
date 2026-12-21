"""0048 adds the partial index used by the finalized-cards listing (D6, RNF-03)."""

import sqlite3
from pathlib import Path

from alembic import command

from app.models import TaskCard
from tests.test_migration_0002_data import alembic_config

INDEX = "ix_task_cards_project_archived"


def _index_sql(db: Path) -> str | None:
    with sqlite3.connect(db) as conn:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (INDEX,)).fetchone()
        return row[0] if row is not None else None


def test_upgrade_creates_the_partial_index_and_downgrade_drops_it(tmp_path: Path) -> None:
    db = tmp_path / "m0048.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0047")
    assert _index_sql(db) is None

    command.upgrade(cfg, "0048")

    sql = _index_sql(db)
    assert sql is not None
    assert "CREATE INDEX" in sql and INDEX in sql
    assert "(project_id, archived_at, id)" in sql
    assert "WHERE is_archived" in sql
    with sqlite3.connect(db) as conn:
        columns = [row[2] for row in conn.execute(f"PRAGMA index_info({INDEX!r})")]
    assert columns == ["project_id", "archived_at", "id"]

    command.downgrade(cfg, "0047")
    assert _index_sql(db) is None


def test_model_declares_the_same_partial_index() -> None:
    table_index = next(index for index in TaskCard.__table__.indexes if index.name == INDEX)
    assert [column.name for column in table_index.expressions] == ["project_id", "archived_at", "id"]
    assert table_index.dialect_options["sqlite"]["where"].text == "is_archived"
    assert table_index.dialect_options["postgresql"]["where"].text == "is_archived"
