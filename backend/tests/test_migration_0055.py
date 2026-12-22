"""0055 adds agent fallback columns, agent_runs fallback fields, and usage_records.attempt_index (epic f80aaa16, D1/D5)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-21 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _insert_project(conn: sqlite3.Connection, name: str = "P") -> str:
    project = _id()
    conn.execute("INSERT INTO projects (id, name) VALUES (?, ?)", (project, name))
    # Since 0049 the repository lives in project_repositories; the link reuses the project's id, as 0049 does.
    conn.execute(
        "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, position, "
        "created_at, updated_at) VALUES (?, ?, 'https://github.com/a/b', 'a/b', 'main', 'docs/adr', 0, ?, ?)",
        (project, project, NOW, NOW),
    )
    return project


def _insert_model(conn: sqlite3.Connection, title: str, identifier: str) -> str:
    model = _id()
    conn.execute(
        "INSERT INTO model_catalog (id, title, identifier, harness, instructor_mode, created_at, updated_at) "
        "VALUES (?, ?, ?, 'claude', 'auto', ?, ?)",
        (model, title, identifier, NOW, NOW),
    )
    return model


def _insert_agent(conn: sqlite3.Connection, project_id: str | None, name: str, model_id: str | None = None) -> str:
    agent = _id()
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model_id, prompt, skills, command, can_write, "
        "version, created_at, updated_at) VALUES (?, ?, ?, '', ?, 'p', '[]', NULL, 0, 1, ?, ?)",
        (agent, project_id, name, model_id, NOW, NOW),
    )
    return agent


def _insert_card(conn: sqlite3.Connection, project_id: str) -> str:
    board = _id()
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, name, prefix, is_default, next_card_number, columns_version, "
        "created_at, updated_at) VALUES (?, ?, 'Main', 'MN', 1, 2, 1, ?, ?)",
        (board, project_id, NOW, NOW),
    )
    card = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, board_id, repository_id, number, type, title, description, "
        "\"column\", position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, 1, 'task', 'Card', '', 'doing', 0, 'idle', 1, 0, '[]', '[]', ?, ?)",
        (card, project_id, board, project_id, NOW, NOW),
    )
    return card


def _insert_run(conn: sqlite3.Connection, project_id: str, card_id: str, agent_id: str) -> str:
    run = _id()
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, job_id, card_id, scope, target, step_index, agent_id, "
        "agent_snapshot, output, skills_called, warnings, status, isolated, produce_handoff, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'column', 'doing', 0, ?, '{}', '', '[]', '[]', 'done', 0, 0, ?, ?)",
        (run, project_id, _id(), card_id, agent_id, NOW, NOW),
    )
    return run


def _insert_usage(
    conn: sqlite3.Connection,
    project_id: str,
    run_id: str,
    attempt_index: int | None = None,
) -> str:
    usage = _id()
    if attempt_index is None:
        conn.execute(
            "INSERT INTO usage_records (id, agent_run_id, project_id, source, agent_name, run_status, occurred_at, "
            "state, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_source, steps_reported, "
            "created_at, updated_at) "
            "VALUES (?, ?, ?, 'card_run', 'Dev', 'done', ?, 'complete', 10, 5, 0, 0, 'cli', 0, ?, ?)",
            (usage, run_id, project_id, NOW, NOW, NOW),
        )
    else:
        conn.execute(
            "INSERT INTO usage_records (id, agent_run_id, attempt_index, project_id, source, agent_name, run_status, "
            "occurred_at, state, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_source, "
            "steps_reported, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'card_run', 'Dev', 'failed', ?, 'complete', 10, 5, 0, 0, 'cli', 0, ?, ?)",
            (usage, run_id, attempt_index, project_id, NOW, NOW, NOW),
        )
    return usage


def test_upgrade_and_downgrade_0055(tmp_path: Path) -> None:
    db = tmp_path / "m0049.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0054")

    with sqlite3.connect(db) as conn:
        project_a = _insert_project(conn, "A")
        project_b = _insert_project(conn, "B")
        model = _insert_model(conn, "Sonnet", "claude-sonnet-4")
        agent = _insert_agent(conn, project_a, "Dev", model)
        card = _insert_card(conn, project_a)
        run = _insert_run(conn, project_a, card, agent)
        usage_1 = _insert_usage(conn, project_a, run)
        conn.commit()

    command.upgrade(cfg, "0055")

    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        agent_cols = {row[1]: row for row in conn.execute("PRAGMA table_info(agents)")}
        assert agent_cols["fallback_model_id"][3] == 0  # nullable
        assert agent_cols["fallback_effort"][3] == 0
        assert agent_cols["fallback_effort"][2] == "VARCHAR(20)"
        assert conn.execute(
            "SELECT fallback_model_id, fallback_effort FROM agents WHERE id = ?", (agent,)
        ).fetchone() == (None, None)

        # Index and RESTRICT foreign key on agents.fallback_model_id.
        agent_indexes = {row[1] for row in conn.execute("PRAGMA index_list(agents)")}
        assert "ix_agents_fallback_model_id" in agent_indexes
        fallback_fks = [
            row for row in conn.execute("PRAGMA foreign_key_list(agents)") if row[3] == "fallback_model_id"
        ]
        assert len(fallback_fks) == 1
        assert fallback_fks[0][2] == "model_catalog"
        assert fallback_fks[0][6] == "RESTRICT"

        # Partial unique indexes on agents must survive SQLite batch_alter_table recreation.
        global_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'uq_agents_global_name'"
        ).fetchone()
        project_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'uq_agents_project_name'"
        ).fetchone()
        assert global_sql is not None and "project_id IS NULL" in global_sql[0]
        assert project_sql is not None and "project_id IS NOT NULL" in project_sql[0]

        _insert_agent(conn, None, "Dev")
        with pytest.raises(sqlite3.IntegrityError):
            _insert_agent(conn, None, "Dev")
        with pytest.raises(sqlite3.IntegrityError):
            _insert_agent(conn, project_a, "Dev")
        _insert_agent(conn, project_b, "Dev")

        # RESTRICT prevents deleting a model referenced only as fallback_model_id.
        fallback_model = _insert_model(conn, "Fallback", "claude-haiku-4")
        conn.execute("UPDATE agents SET fallback_model_id = ? WHERE id = ?", (fallback_model, agent))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM model_catalog WHERE id = ?", (fallback_model,))

        # agent_runs columns exist and are nullable.
        run_cols = {row[1]: row for row in conn.execute("PRAGMA table_info(agent_runs)")}
        assert run_cols["fallback_info"][3] == 0
        assert run_cols["fallback_primary_logs"][3] == 0

        # usage_records.attempt_index defaults to 1 and allows two attempts per run.
        usage_cols = {row[1]: row for row in conn.execute("PRAGMA table_info(usage_records)")}
        assert usage_cols["attempt_index"][3] == 1  # NOT NULL
        assert conn.execute("SELECT attempt_index FROM usage_records WHERE id = ?", (usage_1,)).fetchone() == (1,)
        usage_2 = _insert_usage(conn, project_a, run, attempt_index=2)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_usage(conn, project_a, run, attempt_index=2)
        conn.commit()

    command.downgrade(cfg, "0054")

    with sqlite3.connect(db) as conn:
        assert not ({"fallback_model_id", "fallback_effort"} & {r[1] for r in conn.execute("PRAGMA table_info(agents)")})
        assert not (
            {"fallback_info", "fallback_primary_logs"} & {r[1] for r in conn.execute("PRAGMA table_info(agent_runs)")}
        )
        assert "attempt_index" not in {r[1] for r in conn.execute("PRAGMA table_info(usage_records)")}

        # Both usage rows are preserved; attempt_index > 1 was unlinked to restore 1:1 uniqueness.
        assert conn.execute("SELECT agent_run_id FROM usage_records WHERE id = ?", (usage_1,)).fetchone() == (run,)
        assert conn.execute("SELECT agent_run_id FROM usage_records WHERE id = ?", (usage_2,)).fetchone() == (None,)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_usage(conn, project_a, run)

    command.upgrade(cfg, "0055")
