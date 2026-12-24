"""0059 adds card_handoffs.refs/agent_refs_status and agent_runs.consumed_handoff_chars (epic 3d19367b, D1)."""

import json
import sqlite3
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config
from tests.test_migration_0055 import NOW, _id, _insert_agent, _insert_card, _insert_project, _insert_run


def _cols(conn: sqlite3.Connection, table: str) -> dict[str, tuple]:
    return {row[1]: row for row in conn.execute(f"PRAGMA table_info({table})")}


def _insert_handoff(conn: sqlite3.Connection, project: str, card: str, board: str, version: int) -> str:
    handoff = _id()
    conn.execute(
        "INSERT INTO card_handoffs (id, project_id, card_id, board_id, column_key, version, content, origin, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, 'doing', ?, ?, 'agent', ?, ?)",
        (handoff, project, card, board, version, json.dumps({"summary": "S"}), NOW, NOW),
    )
    return handoff


def test_upgrade_and_downgrade_0059(tmp_path: Path) -> None:
    db = tmp_path / "m0059.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0058")

    with sqlite3.connect(db) as conn:
        project = _insert_project(conn)
        agent = _insert_agent(conn, project, "Dev")
        card = _insert_card(conn, project)
        board = conn.execute("SELECT board_id FROM task_cards WHERE id = ?", (card,)).fetchone()[0]
        run = _insert_run(conn, project, card, agent)
        handoff = _insert_handoff(conn, project, card, board, 1)
        conn.commit()
        indexes_before = {r[1] for r in conn.execute("PRAGMA index_list(card_handoffs)")}

    command.upgrade(cfg, "0059")

    with sqlite3.connect(db) as conn:
        handoff_cols = _cols(conn, "card_handoffs")
        assert handoff_cols["refs"][3] == 0 and handoff_cols["agent_refs_status"][3] == 0  # nullable
        assert handoff_cols["agent_refs_status"][2] == "VARCHAR(32)"
        assert _cols(conn, "agent_runs")["consumed_handoff_chars"][3] == 0
        # Existing rows are untouched and read NULL in the new columns (no backfill).
        row = conn.execute("SELECT refs, agent_refs_status, content FROM card_handoffs WHERE id = ?", (handoff,))
        assert row.fetchone() == (None, None, json.dumps({"summary": "S"}))
        assert conn.execute("SELECT consumed_handoff_chars FROM agent_runs WHERE id = ?", (run,)).fetchone() == (None,)
        assert {r[1] for r in conn.execute("PRAGMA index_list(card_handoffs)")} == indexes_before
        conn.execute("UPDATE card_handoffs SET refs = ?, agent_refs_status = 'accepted' WHERE id = ?", ("{}", handoff))
        conn.commit()

    command.downgrade(cfg, "0058")

    with sqlite3.connect(db) as conn:
        assert not ({"refs", "agent_refs_status"} & set(_cols(conn, "card_handoffs")))
        assert "consumed_handoff_chars" not in _cols(conn, "agent_runs")
        assert conn.execute("SELECT content FROM card_handoffs WHERE id = ?", (handoff,)).fetchone() == (
            json.dumps({"summary": "S"}),
        )
        assert {r[1] for r in conn.execute("PRAGMA index_list(card_handoffs)")} == indexes_before

    command.upgrade(cfg, "0059")
