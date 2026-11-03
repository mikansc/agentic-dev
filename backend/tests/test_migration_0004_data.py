"""0004 seeds the default delivery phases for every existing project (FR-002)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

# The default phases of the time (removed from the app by feature 029).
DEFAULT_PHASES = (
    ("discovery", "Discovery", "Requisitos, escopo e critérios de aceite"),
    ("technical_studies", "Estudos Técnicos", "Inspeção do código e provas de viabilidade"),
    ("technical_decisions", "Decisões Técnicas", "Decisões de arquitetura registradas em ADRs"),
    ("task_breakdown", "Lista de Tarefas", "Quebra em tarefas que viram cards no Kanban"),
    ("execution", "Execução", "Implementação das tarefas no Kanban"),
)


def _project(conn: sqlite3.Connection) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def test_existing_projects_get_the_default_phases(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0003")
    with sqlite3.connect(db) as conn:
        first, second = _project(conn), _project(conn)
        delivery = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO deliveries (id, project_id, title, objective, phase, archived_at, archived_by, archive_reason)"
            " VALUES (?, ?, 'D', '', 'technical_decisions', '2026-10-24 10:00:00', 'local', 'done')",
            (delivery, first),
        )
        conn.commit()

    command.upgrade(cfg, "0004")
    with sqlite3.connect(db) as conn:
        for pid in (first, second):
            rows = conn.execute(
                "SELECT key, name, position FROM delivery_phases WHERE project_id = ? ORDER BY position", (pid,)
            ).fetchall()
            assert rows == [(key, name, i) for i, (key, name, _description) in enumerate(DEFAULT_PHASES)]
        assert conn.execute("SELECT phases_version FROM projects").fetchall() == [(0,), (0,)]
        # Existing keys stay valid: nothing in deliveries is rewritten, and the snapshot comes later.
        assert conn.execute("SELECT phase, report_snapshot FROM deliveries").fetchall() == [
            ("technical_decisions", None)
        ]

    command.downgrade(cfg, "0003")
