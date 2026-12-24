"""0059 adds the origin of each step and the per-origin counters of a call, changing no existing row (epic f8e061c6, D4)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-24 00:00:00"
COUNTERS = {
    f"{side}_{name}"
    for side in ("main", "subagent")
    for name in ("steps", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
}


def _id() -> str:
    return uuid.uuid4().hex


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, tuple[int, ...]]:
    return {row[1]: row for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_and_downgrade_0059_keep_the_existing_rows(tmp_path: Path) -> None:
    db = tmp_path / "m0059.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0058")

    project, record, step = _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        conn.execute(
            "INSERT INTO usage_records (id, project_id, source, agent_name, run_status, occurred_at, state, "
            "input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, steps_reported, steps_count, "
            "created_at, updated_at) "
            "VALUES (?, ?, 'card', 'Dev', 'success', ?, 'complete', 1, 2, 3, 4, 1, 1, ?, ?)",
            (record, project, NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO usage_record_steps (id, usage_record_id, position, model, input_tokens, output_tokens, "
            "cache_read_tokens, cache_write_tokens, text_chars, tools) VALUES (?, ?, 1, 'm', 1, 2, 3, 4, 5, '[]')",
            (step, record),
        )
        conn.commit()
        before_record = conn.execute("SELECT * FROM usage_records").fetchall()
        before_step = conn.execute("SELECT * FROM usage_record_steps").fetchall()

    command.upgrade(cfg, "0059")

    with sqlite3.connect(db) as conn:
        record_columns, step_columns = _columns(conn, "usage_records"), _columns(conn, "usage_record_steps")
        assert {"origin_reported", *COUNTERS} <= set(record_columns)
        assert "origin" in step_columns
        # NOT NULL with a false default for the flag; everything else is nullable.
        assert (record_columns["origin_reported"][3], record_columns["origin_reported"][4]) == (1, "0")
        assert all(record_columns[name][3] == 0 for name in COUNTERS) and step_columns["origin"][3] == 0
        # Nothing already recorded is changed: the old columns are intact and the new ones are empty.
        after_record = conn.execute("SELECT * FROM usage_records").fetchone()
        after_step = conn.execute("SELECT * FROM usage_record_steps").fetchone()
        assert after_record[: len(before_record[0])] == before_record[0]
        assert after_step[: len(before_step[0])] == before_step[0]
        new = dict(zip(record_columns, after_record, strict=True))
        assert new["origin_reported"] == 0 and all(new[name] is None for name in COUNTERS)
        assert dict(zip(step_columns, after_step, strict=True))["origin"] is None

    command.downgrade(cfg, "0058")

    with sqlite3.connect(db) as conn:
        assert not ({"origin_reported", *COUNTERS} & set(_columns(conn, "usage_records")))
        assert "origin" not in _columns(conn, "usage_record_steps")
        assert conn.execute("SELECT count(*) FROM usage_records").fetchone() == (1,)

    command.upgrade(cfg, "0059")
