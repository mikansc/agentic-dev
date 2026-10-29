"""0010 creates the discover tables and gives every existing project a discover agent (R10)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT, FALLBACK_DISCOVER_NAME
from tests.test_migration_0002_data import alembic_config

DISCOVER_TABLES = {"discover_ideas", "discover_messages", "discover_turns"}


def _project(conn: sqlite3.Connection) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _agent(conn: sqlite3.Connection, pid: str, name: str, *, can_write: bool = False, command: str | None = None) -> str:
    aid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model, prompt, skills, command, can_write, version)"
        " VALUES (?, ?, ?, '', NULL, 'Meu prompt', '[]', ?, ?, 1)",
        (aid, pid, name, command, int(can_write)),
    )
    return aid


def _agents(conn: sqlite3.Connection, pid: str) -> dict[str, tuple[str, str, int, str | None]]:
    rows = conn.execute("SELECT name, id, prompt, can_write, command FROM agents WHERE project_id = ?", (pid,))
    return {name: (aid, prompt, can_write, cmd) for name, aid, prompt, can_write, cmd in rows}


def _discover_steps(conn: sqlite3.Connection, pid: str) -> list[tuple[str, int, str]]:
    return conn.execute(
        "SELECT target, position, agent_id FROM pipeline_steps WHERE project_id = ? AND scope = 'discover'", (pid,)
    ).fetchall()


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_existing_projects_get_a_discover_agent(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        bare = _project(conn)
        compatible = _project(conn)
        own_discover = _agent(conn, compatible, "Discover")
        writer = _project(conn)
        writer_discover = _agent(conn, writer, "Discover", can_write=True)
        commanded = _project(conn)
        _agent(conn, commanded, "Discover", command="make discover")
        conn.commit()

    command.upgrade(cfg, "0010")
    with sqlite3.connect(db) as conn:
        assert DISCOVER_TABLES <= _tables(conn)

        seeded = _agents(conn, bare)
        assert list(seeded) == [DEFAULT_DISCOVER_AGENT.name]
        aid, prompt, can_write, cmd = seeded["Discover"]
        assert (prompt, can_write, cmd) == (DEFAULT_DISCOVER_AGENT.prompt, 0, None)
        assert _discover_steps(conn, bare) == [("discover", 0, aid)]

        # A compatible "Discover" is only linked.
        assert set(_agents(conn, compatible)) == {"Discover"}
        assert _discover_steps(conn, compatible) == [("discover", 0, own_discover)]

        # A writer (or custom command) "Discover" cannot run discover: the default comes under another name.
        for pid in (writer, commanded):
            agents = _agents(conn, pid)
            assert set(agents) == {"Discover", FALLBACK_DISCOVER_NAME}
            assert agents[FALLBACK_DISCOVER_NAME][1:] == (DEFAULT_DISCOVER_AGENT.prompt, 0, None)
            assert _discover_steps(conn, pid) == [("discover", 0, agents[FALLBACK_DISCOVER_NAME][0])]
        assert _agents(conn, writer)["Discover"][0] == writer_discover

    command.downgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        assert not DISCOVER_TABLES & _tables(conn)
        assert conn.execute("SELECT count(*) FROM pipeline_steps WHERE scope = 'discover'").fetchone() == (0,)
        # Seeded defaults go away; the projects' own agents stay.
        assert _agents(conn, bare) == {}
        assert set(_agents(conn, compatible)) == {"Discover"}
        assert set(_agents(conn, writer)) == {"Discover"}


def test_downgrade_keeps_a_seeded_agent_used_elsewhere(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        conn.commit()
    command.upgrade(cfg, "0010")
    with sqlite3.connect(db) as conn:
        aid = _agents(conn, pid)["Discover"][0]
        conn.execute(
            "INSERT INTO pipeline_steps (id, project_id, scope, target, position, agent_id, chain_previous)"
            " VALUES (?, ?, 'phase', 'discovery', 0, ?, 0)",
            (uuid.uuid4().hex, pid, aid),
        )
        conn.commit()
    command.downgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        assert set(_agents(conn, pid)) == {"Discover"}
