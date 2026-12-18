"""0047 adds the isolated Play mark on cards and the `isolated`/`produce_handoff` flags on runs."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-18 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_adds_columns_defaults_and_downgrade_drops_them(tmp_path: Path) -> None:
    db = tmp_path / "m0047.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0046")

    project = _id()
    card = _id()
    run = _id()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'Proj', 'https://github.com/a/b', 'main')",
            (project,),
        )
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, number, type, title, description, \"column\", "
            "position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, updated_at) "
            "VALUES (?, ?, 'b1', 1, 'task', 'Existing', '', 'doing', 0, 'running', 1, 0, '[]', '[]', ?, ?)",
            (card, project, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO agent_runs (id, project_id, card_id, job_id, scope, target, step_index, agent_snapshot, output, "
            "skills_called, warnings, status) VALUES (?, ?, ?, ?, 'column', 'doing', 0, '{}', '', '[]', '[]', 'success')",
            (run, project, card, _id()),
        )
        conn.commit()

    assert not (_columns(db, "task_cards") & {"isolated_step_index", "isolated_agent_id"})
    assert "isolated" not in _columns(db, "agent_runs")
    assert "produce_handoff" not in _columns(db, "agent_runs")

    command.upgrade(cfg, "0047")

    with sqlite3.connect(db) as conn:
        card_cols = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert card_cols["isolated_step_index"][3] == 0  # nullable
        assert card_cols["isolated_agent_id"][3] == 0
        assert conn.execute(
            "SELECT isolated_step_index, isolated_agent_id FROM task_cards WHERE id = ?", (card,)
        ).fetchone() == (None, None)
        # New columns are NOT NULL with server_default false, including for existing runs.
        run_cols = {row[1]: row for row in conn.execute("PRAGMA table_info(agent_runs)")}
        assert run_cols["isolated"][3] == 1
        assert run_cols["produce_handoff"][3] == 1
        assert conn.execute(
            "SELECT isolated, produce_handoff FROM agent_runs WHERE id = ?", (run,)
        ).fetchone() == (0, 0)
        agent = _id()
        conn.execute(
            "UPDATE task_cards SET isolated_step_index = 1, isolated_agent_id = ? WHERE id = ?", (agent, card)
        )
        conn.execute("UPDATE agent_runs SET isolated = 1, produce_handoff = 1 WHERE id = ?", (run,))
        conn.commit()
        assert conn.execute(
            "SELECT isolated_step_index, isolated_agent_id FROM task_cards WHERE id = ?", (card,)
        ).fetchone() == (1, agent)
        assert conn.execute(
            "SELECT isolated, produce_handoff FROM agent_runs WHERE id = ?", (run,)
        ).fetchone() == (1, 1)

    command.downgrade(cfg, "0046")

    assert not (_columns(db, "task_cards") & {"isolated_step_index", "isolated_agent_id"})
    assert "isolated" not in _columns(db, "agent_runs")
    assert "produce_handoff" not in _columns(db, "agent_runs")
