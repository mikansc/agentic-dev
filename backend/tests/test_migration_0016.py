"""0016 turns each delivery into an epic and drops the delivery phases (feature 029, research R2/R13)."""

import json
import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-11-01 10:00:00"
CLOSED = "2026-10-30 09:00:00"
PHASES = (
    ("discovery", "Discovery"),
    ("technical_studies", "Estudos Técnicos"),
    ("c_sec", "Segurança"),
    ("technical_decisions", "Decisões Técnicas"),
    ("task_breakdown", "Lista de Tarefas"),
    ("execution", "Execução"),
)


def _id() -> str:
    return uuid.uuid4().hex


def _project(conn: sqlite3.Connection) -> tuple[str, str]:
    pid, board = _id(), _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'Demo', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
        "VALUES (?, ?, 'DEMO', 'Demo', 1, 10, 0)",
        (board, pid),
    )
    for position, (key, name) in enumerate(PHASES):
        conn.execute(
            'INSERT INTO delivery_phases (id, project_id, "key", name, position) VALUES (?, ?, ?, ?, ?)',
            (_id(), pid, key, name, position),
        )
    return pid, board


def _delivery(conn: sqlite3.Connection, pid: str, title: str, stages: dict[str, str], **archive: str) -> str:
    did = _id()
    conn.execute(
        "INSERT INTO deliveries (id, project_id, title, objective, phase, created_at, updated_at, archived_at, "
        "archived_by, archive_reason, report_snapshot) VALUES (?, ?, ?, 'Obj', 'execution', ?, ?, ?, ?, ?, ?)",
        (
            did,
            pid,
            title,
            NOW,
            NOW,
            archive.get("at"),
            archive.get("by"),
            archive.get("reason"),
            json.dumps({"schema_version": 1, "report": {"delivery": {"title": title}}}) if archive else None,
        ),
    )
    for phase, content in stages.items():
        conn.execute(
            "INSERT INTO delivery_stage_data (id, delivery_id, phase, status, content, artifacts) "
            "VALUES (?, ?, ?, 'approved', ?, '{}')",
            (_id(), did, phase, content),
        )
    return did


def _card(conn: sqlite3.Connection, pid: str, board: str, did: str | None, number: int, archived: bool) -> str:
    cid = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, delivery_id, board_id, number, title, description, \"column\", "
        "position, status, is_archived) VALUES (?, ?, ?, ?, ?, 'Card', '', 'doing', 0, 'idle', ?)",
        (cid, pid, did, board, number, archived),
    )
    return cid


def test_deliveries_become_epics_with_their_content_cards_and_history(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0015")
    with sqlite3.connect(db) as conn:
        pid, board = _project(conn)
        active = _delivery(
            conn,
            pid,
            "Active",
            {
                "discovery": "# PRD",
                "technical_studies": "Spike",
                "c_sec": "OWASP",
                "technical_decisions": "ADR-1",
                "task_breakdown": "- [ ] A",
                "removed_phase": "Old notes",
            },
        )
        done = _delivery(conn, pid, "Done", {"discovery": "# Done"})
        empty = _delivery(conn, pid, "Empty", {"discovery": "", "technical_studies": "  "})
        archived = _delivery(conn, pid, "Archived", {"discovery": "# A"}, at=NOW, by="ana", reason="Shipped")
        running = _card(conn, pid, board, active, 1, archived=False)
        finished = _card(conn, pid, board, done, 2, archived=True)
        standalone = _card(conn, pid, board, None, 3, archived=False)
        conn.execute(
            "INSERT INTO discover_ideas (id, project_id, title, initial_text, status, delivery_id, closed_at) "
            "VALUES (?, ?, 'Idea', 'text', 'closed', ?, ?)",
            (_id(), pid, active, CLOSED),
        )
        conn.execute(
            "INSERT INTO delivery_archive_events (id, delivery_id, action, reason, actor, phase, created_at) "
            "VALUES (?, ?, 'archive', 'Shipped', 'ana', 'execution', ?)",
            (_id(), archived, NOW),
        )
        run = _id()
        conn.execute(
            "INSERT INTO agent_runs (id, project_id, job_id, delivery_id, scope, target, step_index, agent_snapshot, "
            "output, skills_called, warnings, status) "
            "VALUES (?, ?, ?, ?, 'phase', 'discovery', 0, '{}', '', '[]', '[]', 'success')",
            (run, pid, _id(), active),
        )
        conn.execute(
            "INSERT INTO usage_records (id, agent_run_id, project_id, source, agent_name, run_status, occurred_at, "
            "state, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens) "
            "VALUES (?, ?, ?, 'stage', 'Analyst', 'success', ?, 'none', 0, 0, 0, 0)",
            (_id(), run, pid, NOW),
        )
        conn.commit()

    command.upgrade(cfg, "0016")
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        epics = {
            row["title"]: row
            for row in conn.execute(
                "SELECT id, title, objective, status, prd, prd_approved_at, technical_summary, archived_at, "
                "archive_reason, report_snapshot FROM epics"
            )
        }
        conn.row_factory = None
        assert set(epics) == {"Active", "Done", "Empty", "Archived"}
        assert epics["Active"]["id"] == active  # same id: links survive
        assert (epics["Active"]["status"], epics["Done"]["status"], epics["Empty"]["status"]) == (
            "executing",
            "completed",
            "planning",
        )
        assert epics["Active"]["prd"] == "# PRD"
        # The phases between discovery and task breakdown, in order, then content of removed phases.
        assert epics["Active"]["technical_summary"] == (
            "## Estudos Técnicos\n\nSpike\n\n## Segurança\n\nOWASP\n\n## Decisões Técnicas\n\nADR-1"
            "\n\n## removed_phase\n\nOld notes"
        )
        assert epics["Empty"]["technical_summary"] is None
        assert str(epics["Active"]["prd_approved_at"]).startswith(CLOSED)
        assert str(epics["Done"]["prd_approved_at"]).startswith(NOW)
        assert (epics["Archived"]["archive_reason"], epics["Archived"]["archived_at"] is not None) == ("Shipped", True)
        assert json.loads(epics["Archived"]["report_snapshot"])["schema_version"] == 1

        cards = dict(conn.execute("SELECT id, epic_id FROM task_cards").fetchall())
        assert cards == {running: active, finished: done, standalone: None}
        assert conn.execute("SELECT requirement_refs, decision_keys FROM task_cards LIMIT 1").fetchone() == ("[]", "[]")
        assert conn.execute("SELECT epic_id, kind FROM discover_ideas").fetchall() == [(active, "product")]
        assert conn.execute("SELECT epic_id, status FROM epic_archive_events").fetchall() == [(archived, "Execução")]
        assert conn.execute("SELECT epic_id, scope FROM agent_runs").fetchall() == [(active, "phase")]
        assert conn.execute("SELECT source FROM usage_records").fetchall() == [("epic",)]
        assert conn.execute("SELECT adr_dir FROM projects").fetchall() == [("docs/adr",)]
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not tables & {"deliveries", "delivery_stage_data", "delivery_phases", "delivery_archive_events"}
        assert {"tech_rounds", "tech_decisions", "tech_decision_versions"} <= tables

    command.downgrade(cfg, "0015")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM deliveries").fetchone() == (4,)
        assert conn.execute("SELECT delivery_id FROM task_cards WHERE id = ?", (running,)).fetchone() == (active,)
        # Only the PRD comes back, as the discovery content.
        assert conn.execute(
            "SELECT content FROM delivery_stage_data WHERE delivery_id = ? AND phase = 'discovery'", (active,)
        ).fetchone() == ("# PRD",)
