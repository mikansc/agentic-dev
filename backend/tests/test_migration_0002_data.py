"""0002 moves inline pipeline agents into the per-project catalog (US5)."""

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]

DEV = {"name": "Dev", "model": "sonnet", "prompt": "Implement", "skills": ["git", "test"]}
DEV_REORDERED_SKILLS = {**DEV, "skills": ["test", "git"]}  # identical once skills are sorted
DEV_OTHER = {"name": "Dev", "model": "opus", "prompt": "Implement carefully", "skills": []}
ANALYST = {"name": "Analyst", "model": None, "prompt": "Gather requirements", "skills": []}
DEPLOYER = {"name": "Deployer", "command": "make deploy"}


def alembic_config(db: Path) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db}")
    return cfg


def seed_project(conn: sqlite3.Connection, phases: dict[str, list[Any]], columns: dict[str, list[Any]]) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    for phase in ("discovery", "technical_studies", "technical_decisions", "task_breakdown", "execution"):
        conn.execute(
            "INSERT INTO stage_configs (id, project_id, phase, agents) VALUES (?, ?, ?, ?)",
            (uuid.uuid4().hex, pid, phase, json.dumps(phases.get(phase, []))),
        )
    for column in ("backlog", "todo", "doing", "review", "staging", "production"):
        conn.execute(
            "INSERT INTO column_configs (id, project_id, \"column\", agents, auto_advance) VALUES (?, ?, ?, ?, 0)",
            (uuid.uuid4().hex, pid, column, json.dumps(columns.get(column, []))),
        )
    conn.commit()
    return pid


def catalog(conn: sqlite3.Connection, pid: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, name, model, prompt, skills, command, can_write FROM agents WHERE project_id = ?", (pid,)
    ).fetchall()
    return {
        r[1]: {"id": r[0], "model": r[2], "prompt": r[3], "skills": json.loads(r[4]), "command": r[5], "can_write": bool(r[6])}
        for r in rows
    }


def steps(conn: sqlite3.Connection, pid: str, target: str) -> list[tuple[str, bool]]:
    rows = conn.execute(
        "SELECT a.name, s.chain_previous FROM pipeline_steps s JOIN agents a ON a.id = s.agent_id "
        "WHERE s.project_id = ? AND s.target = ? ORDER BY s.position",
        (pid, target),
    ).fetchall()
    return [(name, bool(chain)) for name, chain in rows]


def test_inline_agents_become_catalog_agents(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0001")
    with sqlite3.connect(db) as conn:
        first = seed_project(
            conn,
            phases={"discovery": [ANALYST, DEV_REORDERED_SKILLS], "technical_studies": [ANALYST]},
            columns={"doing": [DEV, DEV_OTHER], "production": [DEPLOYER]},
        )
        second = seed_project(conn, phases={"discovery": [ANALYST]}, columns={})

    # Up to the last migration before 0010, which adds a discover agent to every project.
    command.upgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        agents = catalog(conn, first)
        # Identical definitions merged; same name with different content got a suffix.
        assert sorted(agents) == ["Analyst", "Deployer", "Dev", "Dev (2)"]
        assert agents["Dev"]["skills"] == ["test", "git"]
        assert agents["Dev (2)"]["model"] == "opus"
        # Agents used by a Kanban column keep write access; phase-only agents lose it.
        assert {n: a["can_write"] for n, a in agents.items()} == {
            "Analyst": False,
            "Dev": True,
            "Dev (2)": True,
            "Deployer": True,
        }
        # A definition without prompt gets a default one (prompt is now required).
        assert (agents["Deployer"]["prompt"], agents["Deployer"]["command"]) == ("You are Deployer.", "make deploy")

        # Order kept; phases chain like before, columns do not.
        assert steps(conn, first, "discovery") == [("Analyst", False), ("Dev", True)]
        assert steps(conn, first, "technical_studies") == [("Analyst", False)]
        assert steps(conn, first, "doing") == [("Dev", False), ("Dev (2)", False)]
        assert steps(conn, first, "production") == [("Deployer", False)]

        # Catalogs are per project.
        assert sorted(catalog(conn, second)) == ["Analyst"]
        assert catalog(conn, second)["Analyst"]["id"] != agents["Analyst"]["id"]

    command.downgrade(cfg, "0001")
    with sqlite3.connect(db) as conn:
        discovery = conn.execute(
            "SELECT agents FROM stage_configs WHERE project_id = ? AND phase = 'discovery'", (first,)
        ).fetchone()[0]
        doing = conn.execute(
            "SELECT agents FROM column_configs WHERE project_id = ? AND \"column\" = 'doing'", (first,)
        ).fetchone()[0]
        assert [a["name"] for a in json.loads(discovery)] == ["Analyst", "Dev"]
        assert [(a["name"], a["model"]) for a in json.loads(doing)] == [("Dev", "sonnet"), ("Dev (2)", "opus")]
