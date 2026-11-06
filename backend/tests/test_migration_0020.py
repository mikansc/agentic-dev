"""0020 adds the agent call columns, usage_record_steps, usage_triages and agent_runs.retry_of_run_id
(registro de chamadas de agente, D1/D6/D9); downgrade removes them and keeps the older usage."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

CALL_COLUMNS = {
    "stage_kind", "stage_key", "stage_label", "output_chars", "output_kind", "tool_signature",
    "retry_of_run_id", "steps_reported", "steps_count", "mechanical_steps", "tool_call_count",
}  # fmt: skip
NOW = "2026-11-05 10:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _project(conn: sqlite3.Connection) -> str:
    pid = _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _agent(conn: sqlite3.Connection, pid: str, name: str = "Dev") -> str:
    aid = _id()
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, prompt, skills, can_write, version) "
        "VALUES (?, ?, ?, '', '', '[]', 0, 1)",
        (aid, pid, name),
    )
    return aid


def _card(conn: sqlite3.Connection, pid: str) -> str:
    board, card = _id(), _id()
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
        "VALUES (?, ?, ?, 'Board', 0, 2, 1)",
        (board, pid, board[:4]),
    )
    conn.execute(
        'INSERT INTO task_cards (id, project_id, title, description, "column", position, status, is_archived, '
        "board_id, number, requirement_refs, decision_keys) VALUES (?, ?, 'T', '', 'doing', 0, 'idle', 0, ?, 1, '[]', '[]')",
        (card, pid, board),
    )
    return card


def _run(conn: sqlite3.Connection, pid: str, retry_of: str | None = None) -> str:
    rid = _id()
    columns = {
        "id": rid, "project_id": pid, "job_id": _id(), "card_id": _card(conn, pid), "scope": "column",
        "target": "doing", "step_index": 0, "agent_snapshot": "{}", "output": "", "skills_called": "[]",
        "warnings": "[]", "status": "succeeded",
    }  # fmt: skip
    if "retry_of_run_id" in _columns(conn, "agent_runs"):
        columns["retry_of_run_id"] = retry_of
    conn.execute(
        f"INSERT INTO agent_runs ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        tuple(columns.values()),
    )
    return rid


def _record(conn: sqlite3.Connection, pid: str, run: str | None, agent: str | None, **extra: object) -> str:
    rec = _id()
    columns = {
        "id": rec, "agent_run_id": run, "discover_turn_id": None, "project_id": pid, "source": "card",
        "agent_id": agent, "agent_name": "Dev", "run_status": "succeeded", "occurred_at": NOW,
        "state": "none", "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
        "cache_write_tokens": 0, "created_at": NOW, "updated_at": NOW, **extra,
    }  # fmt: skip
    conn.execute(
        f"INSERT INTO usage_records ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        tuple(columns.values()),
    )
    return rec


def _step(conn: sqlite3.Connection, record: str, position: int) -> None:
    conn.execute(
        "INSERT INTO usage_record_steps (id, usage_record_id, position, input_tokens, output_tokens, "
        "cache_read_tokens, cache_write_tokens, tools) VALUES (?, ?, ?, 1, 1, 0, 0, '[]')",
        (_id(), record, position),
    )


def _triage(conn: sqlite3.Connection, pid: str, agent: str | None, name: str = "Dev", key: str = "doing") -> None:
    conn.execute(
        "INSERT INTO usage_triages (id, project_id, stage_kind, stage_key, agent_id, agent_name, decision, "
        "decided_at, created_at, updated_at) VALUES (?, ?, 'column', ?, ?, ?, 'keep', ?, ?, ?)",
        (_id(), pid, key, agent, name, NOW, NOW, NOW),
    )


def _count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])


def test_upgrade_adds_the_schema_and_downgrade_removes_it(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0020")
    with sqlite3.connect(db) as conn:
        assert CALL_COLUMNS <= _columns(conn, "usage_records")
        assert "retry_of_run_id" in _columns(conn, "agent_runs")
        assert {"usage_record_steps", "usage_triages"} <= _tables(conn)
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'usage_records'").fetchone()[0]
        assert "REFERENCES agent_runs (id) ON DELETE SET NULL" in schema
    command.downgrade(cfg, "0019")
    with sqlite3.connect(db) as conn:
        assert not CALL_COLUMNS & _columns(conn, "usage_records")
        assert "retry_of_run_id" not in _columns(conn, "agent_runs")
        assert not {"usage_record_steps", "usage_triages"} & _tables(conn)
        assert "usage_records" in _tables(conn)


def test_existing_calls_stay_valid_with_new_fields_null(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0019")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        record = _record(conn, pid, _run(conn, pid), None)
        conn.commit()
    command.upgrade(cfg, "0020")
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            f"SELECT steps_reported, {', '.join(sorted(CALL_COLUMNS - {'steps_reported'}))} "
            "FROM usage_records WHERE id = ?",
            (record,),
        ).fetchone()
        assert row[0] == 0
        assert all(value is None for value in row[1:])
    command.downgrade(cfg, "0019")
    with sqlite3.connect(db) as conn:
        assert _count(conn, "usage_records") == 1


def test_step_position_is_unique_per_call(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0020")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        first = _record(conn, pid, _run(conn, pid), None)
        second = _record(conn, pid, _run(conn, pid), None)
        _step(conn, first, 0)
        _step(conn, first, 1)
        _step(conn, second, 0)
        with pytest.raises(sqlite3.IntegrityError):
            _step(conn, first, 1)


def test_one_triage_per_group_for_existing_and_deleted_agents(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0020")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        dev, other = _agent(conn, pid, "Dev"), _agent(conn, pid, "Other")
        _triage(conn, pid, dev)
        with pytest.raises(sqlite3.IntegrityError):
            _triage(conn, pid, dev)
        _triage(conn, pid, other)  # another agent, same stage
        _triage(conn, pid, dev, key="review")  # same agent, another stage
        _triage(conn, pid, None, name="Gone")
        with pytest.raises(sqlite3.IntegrityError):
            _triage(conn, pid, None, name="Gone")
        _triage(conn, pid, None, name="Gone too")


def test_deleting_the_project_removes_calls_steps_and_triages(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0020")
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        pid, keep = _project(conn), _project(conn)
        agent = _agent(conn, pid)
        record = _record(conn, pid, _run(conn, pid), agent)
        _step(conn, record, 0)
        _triage(conn, pid, agent)
        kept = _record(conn, keep, _run(conn, keep), None)
        _step(conn, kept, 0)
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
        assert [_count(conn, t) for t in ("usage_records", "usage_record_steps", "usage_triages")] == [1, 1, 0]
        assert conn.execute("SELECT id FROM usage_records").fetchone()[0] == kept


def test_deleting_the_agent_keeps_the_call_and_its_text(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0020")
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        pid = _project(conn)
        agent = _agent(conn, pid)
        record = _record(
            conn, pid, _run(conn, pid), agent, agent_version=3, stage_kind="column", stage_key="doing", stage_label="Doing"
        )
        _triage(conn, pid, agent)
        conn.execute("DELETE FROM agents WHERE id = ?", (agent,))
        row = conn.execute(
            "SELECT agent_id, agent_name, agent_version, stage_kind, stage_key, stage_label FROM usage_records WHERE id = ?",
            (record,),
        ).fetchone()
        assert row == (None, "Dev", 3, "column", "doing", "Doing")
        assert conn.execute("SELECT agent_id, agent_name FROM usage_triages").fetchone() == (None, "Dev")


def test_deleting_the_original_run_clears_retry_of_run_id(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0020")
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        pid = _project(conn)
        original = _run(conn, pid)
        retry = _run(conn, pid, retry_of=original)
        record = _record(conn, pid, retry, None, retry_of_run_id=original)
        conn.execute("DELETE FROM agent_runs WHERE id = ?", (original,))
        assert conn.execute("SELECT retry_of_run_id FROM agent_runs WHERE id = ?", (retry,)).fetchone()[0] is None
        assert conn.execute("SELECT retry_of_run_id FROM usage_records WHERE id = ?", (record,)).fetchone()[0] is None
