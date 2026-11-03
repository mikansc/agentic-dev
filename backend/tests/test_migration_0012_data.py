"""0012 adds delivery_phases.description and backfills the default keys (feature 023, research R4)."""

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


def test_default_phases_get_their_description(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0011")
    with sqlite3.connect(db) as conn:
        pid = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
            (pid,),
        )
        rows = [("discovery", "Descoberta"), ("p_0a1b2c3d", "Revisão"), ("task_breakdown", "Tarefas"), ("execution", "Kanban")]
        for position, (key, name) in enumerate(rows):
            conn.execute(
                "INSERT INTO delivery_phases (id, project_id, key, name, position) VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, pid, key, name, position),
            )
        conn.commit()

    command.upgrade(cfg, "0012")
    defaults = {key: description for key, _name, description in DEFAULT_PHASES}
    with sqlite3.connect(db) as conn:
        found = conn.execute("SELECT key, name, description FROM delivery_phases ORDER BY position").fetchall()
        # Identified by key: renamed default phases get the text too, custom phases stay empty.
        assert found == [
            ("discovery", "Descoberta", defaults["discovery"]),
            ("p_0a1b2c3d", "Revisão", None),
            ("task_breakdown", "Tarefas", defaults["task_breakdown"]),
            ("execution", "Kanban", defaults["execution"]),
        ]

    command.downgrade(cfg, "0011")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(delivery_phases)")}
        assert "description" not in columns
