"""0013 moves each project's Kanban into a default board (feature 026, research R19)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-10-28 00:00:00"


def _seed(conn: sqlite3.Connection, name: str) -> dict[str, str]:
    pid, agent, delivery = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch, phases_version) VALUES (?, ?, 'https://github.com/a/b', 'main', 0)",
        (pid, name),
    )
    for column in ("backlog", "todo", "doing", "review", "staging", "production"):
        conn.execute(
            "INSERT INTO column_configs (id, project_id, \"column\", auto_advance, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, pid, column, column in ("todo", "production"), NOW, NOW),
        )
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, prompt, skills, can_write, version, created_at, updated_at) "
        "VALUES (?, ?, 'Dev', '', 'p', '[]', 0, 1, ?, ?)",
        (agent, pid, NOW, NOW),
    )
    for scope, target in (("column", "doing"), ("phase", "discovery")):
        conn.execute(
            "INSERT INTO pipeline_steps (id, project_id, scope, target, position, agent_id, chain_previous, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)",
            (uuid.uuid4().hex, pid, scope, target, agent, NOW, NOW),
        )
    conn.execute(
        "INSERT INTO deliveries (id, project_id, title, objective, phase, created_at, updated_at) "
        "VALUES (?, ?, 'D', '', 'discovery', ?, ?)",
        (delivery, pid, NOW, NOW),
    )
    cards = {}
    # Created out of insertion order: numbers follow created_at.
    for title, created, archived in (("second", "2026-10-27 02:00:00", 0), ("first", "2026-10-27 01:00:00", 1),
                                     ("third", "2026-10-27 03:00:00", 0)):
        cid = uuid.uuid4().hex
        cards[title] = cid
        conn.execute(
            "INSERT INTO task_cards (id, project_id, delivery_id, title, description, \"column\", position, status, "
            "is_archived, created_at, updated_at) VALUES (?, ?, NULL, ?, '', 'doing', 0, 'idle', ?, ?, ?)",
            (cid, pid, title, archived, created, created),
        )
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, job_id, card_id, scope, target, step_index, agent_snapshot, output, "
        "skills_called, warnings, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'column', 'doing', 0, '{}', '', '[]', '[]', 'success', ?, ?)",
        (uuid.uuid4().hex, pid, uuid.uuid4().hex, cards["first"], NOW, NOW),
    )
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, job_id, delivery_id, scope, target, step_index, agent_snapshot, output, "
        "skills_called, warnings, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'phase', 'discovery', 0, '{}', '', '[]', '[]', 'success', ?, ?)",
        (uuid.uuid4().hex, pid, uuid.uuid4().hex, delivery, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO agent_run_logs (id, card_id, job_id, \"column\", seq, stream, chunk, created_at) "
        "VALUES (?, ?, ?, 'doing', 1, 'stdout', 'hi', ?)",
        (uuid.uuid4().hex, cards["first"], uuid.uuid4().hex, NOW),
    )
    return {"project": pid, **cards}


def test_projects_get_a_default_board_with_their_columns_agents_and_cards(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0012")
    with sqlite3.connect(db) as conn:
        seeded = _seed(conn, "agentic-dev")
        other = _seed(conn, "Ágil")
        conn.commit()

    command.upgrade(cfg, "0013")
    with sqlite3.connect(db) as conn:
        boards = conn.execute(
            "SELECT id, project_id, prefix, name, is_default, next_card_number FROM kanban_boards ORDER BY name"
        ).fetchall()
        assert [(b[2], b[3], b[4], b[5]) for b in boards] == [
            ("AD", "Kanban - agentic-dev", 1, 4),
            ("AG", "Kanban - Ágil", 1, 4),
        ]
        board = next(b[0] for b in boards if b[1] == seeded["project"])

        columns = conn.execute(
            "SELECT key, name, position, role, auto_advance FROM board_columns WHERE board_id = ? ORDER BY position",
            (board,),
        ).fetchall()
        # Auto-advance preserved, except on the final column, which never advances.
        assert columns == [
            ("backlog", "Backlog", 0, "initial", 0),
            ("todo", "To Do", 1, "free", 1),
            ("doing", "Doing", 2, "free", 0),
            ("review", "Review", 3, "free", 0),
            ("staging", "Staging", 4, "free", 0),
            ("production", "Production", 5, "final", 0),
        ]

        cards = dict(
            conn.execute("SELECT title, number FROM task_cards WHERE board_id = ?", (board,)).fetchall()
        )
        assert cards == {"first": 1, "second": 2, "third": 3}
        assert conn.execute("SELECT COUNT(*) FROM task_cards WHERE board_id IS NULL").fetchone() == (0,)

        steps = conn.execute(
            "SELECT scope, board_id FROM pipeline_steps WHERE project_id = ? ORDER BY scope", (seeded["project"],)
        ).fetchall()
        assert steps == [("column", board), ("phase", None)]

        runs = dict(
            conn.execute("SELECT scope, board_id FROM agent_runs WHERE project_id = ?", (seeded["project"],)).fetchall()
        )
        assert runs == {"column": board, "phase": None}
        assert conn.execute(
            "SELECT board_id FROM agent_run_logs WHERE card_id = ?", (seeded["first"],)
        ).fetchall() == [(board,)]

        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "column_configs" not in tables
        assert conn.execute("SELECT COUNT(*) FROM task_cards").fetchone() == (6,)
        assert other["project"] in {b[1] for b in boards}

    command.downgrade(cfg, "0012")
    with sqlite3.connect(db) as conn:
        configs = conn.execute(
            "SELECT \"column\", auto_advance FROM column_configs WHERE project_id = ? ORDER BY \"column\"",
            (seeded["project"],),
        ).fetchall()
        assert dict(configs) == {
            "backlog": 0, "doing": 0, "production": 0, "review": 0, "staging": 0, "todo": 1,
        }
        assert conn.execute("SELECT COUNT(*) FROM task_cards").fetchone() == (6,)
        card_columns = {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert {"board_id", "number"}.isdisjoint(card_columns)
