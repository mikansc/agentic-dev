"""0060 creates usage_record_prompt_parts: one row per call, deleted with it, changing no existing row (epic f8e061c6, D8)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-24 00:00:00"
PARTS = ("agent", "card", "epic", "instructions", "handoff", "chained")


def _id() -> str:
    return uuid.uuid4().hex


def _insert_record(conn: sqlite3.Connection, project: str) -> str:
    record = _id()
    conn.execute(
        "INSERT INTO usage_records (id, project_id, source, agent_name, run_status, occurred_at, state, "
        "input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, created_at, updated_at) "
        "VALUES (?, ?, 'card', 'Dev', 'success', ?, 'complete', 1, 2, 3, 4, ?, ?)",
        (record, project, NOW, NOW, NOW),
    )
    return record


def _insert_parts(conn: sqlite3.Connection, record: str) -> None:
    conn.execute(
        "INSERT INTO usage_record_prompt_parts (usage_record_id, scheme, agent_chars, card_chars, epic_chars, "
        "instructions_chars, handoff_chars, chained_chars) VALUES (?, 1, 10, 20, 0, 400, 5, 7)",
        (record,),
    )


def test_upgrade_and_downgrade_0060(tmp_path: Path) -> None:
    db = tmp_path / "m0060.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0059")

    project = _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        old = _insert_record(conn, project)
        conn.commit()
        before = conn.execute("SELECT * FROM usage_records").fetchall()

    command.upgrade(cfg, "0060")

    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(usage_record_prompt_parts)")}
        assert set(columns) == {"usage_record_id", "scheme", *(f"{part}_chars" for part in PARTS)}
        assert all(row[3] == 1 for row in columns.values())  # NOT NULL
        assert columns["usage_record_id"][5] == 1  # primary key
        fks = {row[3]: (row[2], row[6]) for row in conn.execute("PRAGMA foreign_key_list(usage_record_prompt_parts)")}
        assert fks == {"usage_record_id": ("usage_records", "CASCADE")}

        # No backfill: the call recorded before has no row and is untouched.
        assert conn.execute("SELECT count(*) FROM usage_record_prompt_parts").fetchone() == (0,)
        assert conn.execute("SELECT * FROM usage_records").fetchall() == before

        record = _insert_record(conn, project)
        _insert_parts(conn, record)
        with pytest.raises(sqlite3.IntegrityError):  # one row per call
            _insert_parts(conn, record)
        with pytest.raises(sqlite3.IntegrityError):  # the call must exist
            _insert_parts(conn, _id())
        conn.execute("DELETE FROM usage_records WHERE id = ?", (record,))
        assert conn.execute("SELECT count(*) FROM usage_record_prompt_parts").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM usage_records WHERE id = ?", (old,)).fetchone() == (1,)
        conn.commit()

    command.downgrade(cfg, "0059")

    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "usage_record_prompt_parts" not in tables
        assert conn.execute("SELECT count(*) FROM usage_records").fetchone() == (1,)

    command.upgrade(cfg, "0060")
