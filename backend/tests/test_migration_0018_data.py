"""0018 gives existing projects the default epic agents and refreshes the unedited 029 instructions
(feature 030, contracts/default-agents.md)."""

import importlib.util
import sqlite3
import uuid
from pathlib import Path
from types import ModuleType

from alembic import command

from app.services.agent_presets import CARD_GENERATOR, TECHNICAL_ARCHITECT
from tests.test_migration_0002_data import BACKEND, alembic_config

TECHNICAL = "Arquiteto técnico"
CARDS = "Gerador de cards"


def _migration() -> ModuleType:
    path = BACKEND / "alembic" / "versions" / "0018_default_epic_agents.py"
    spec = importlib.util.spec_from_file_location("migration_0018", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = _migration()


def _project(conn: sqlite3.Connection) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _agent(
    conn: sqlite3.Connection,
    pid: str,
    name: str,
    *,
    prompt: str = "Meu prompt",
    description: str = "",
    can_write: bool = False,
    command: str | None = None,
) -> str:
    aid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model, prompt, skills, command, can_write, version)"
        " VALUES (?, ?, ?, ?, NULL, ?, '[]', ?, ?, 1)",
        (aid, pid, name, description, prompt, command, int(can_write)),
    )
    return aid


def _step(conn: sqlite3.Connection, pid: str, scope: str, agent_id: str) -> None:
    conn.execute(
        "INSERT INTO pipeline_steps (id, project_id, scope, target, position, agent_id, chain_previous)"
        " VALUES (?, ?, ?, ?, 0, ?, 0)",
        (uuid.uuid4().hex, pid, scope, scope, agent_id),
    )


def _agents(conn: sqlite3.Connection, pid: str) -> dict[str, tuple[str, str, str, int, int, str | None]]:
    rows = conn.execute(
        "SELECT name, id, prompt, description, version, can_write, command FROM agents WHERE project_id = ?", (pid,)
    )
    return {name: (aid, prompt, desc, version, can_write, cmd) for name, aid, prompt, desc, version, can_write, cmd in rows}


def _steps(conn: sqlite3.Connection, pid: str, scope: str) -> list[tuple[str, int, str]]:
    return conn.execute(
        "SELECT target, position, agent_id FROM pipeline_steps WHERE project_id = ? AND scope = ? AND board_id IS NULL",
        (pid, scope),
    ).fetchall()


def test_existing_projects_get_the_default_epic_agents(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0017")
    with sqlite3.connect(db) as conn:
        bare = _project(conn)
        configured = _project(conn)
        mine = _agent(conn, configured, "Meu arquiteto")
        _step(conn, configured, "technical", mine)
        writer = _project(conn)
        writer_cards = _agent(conn, writer, CARDS, can_write=True)
        commanded = _project(conn)
        commanded_cards = _agent(conn, commanded, CARDS, command="make cards")
        blocked = _project(conn)
        _agent(conn, blocked, TECHNICAL, can_write=True)
        _agent(conn, blocked, f"{TECHNICAL} (padrão)", command="make chat")
        conn.commit()

    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        seeded = _agents(conn, bare)
        assert set(seeded) == {TECHNICAL, CARDS}
        assert seeded[TECHNICAL][1:] == (TECHNICAL_ARCHITECT.prompt, TECHNICAL_ARCHITECT.description, 1, 0, None)
        assert seeded[CARDS][1:] == (CARD_GENERATOR.prompt, CARD_GENERATOR.description, 1, 0, None)
        assert _steps(conn, bare, "technical") == [("technical", 0, seeded[TECHNICAL][0])]
        assert _steps(conn, bare, "card_generation") == [("card_generation", 0, seeded[CARDS][0])]

        # The user's technical step stays; only the empty card generation stage is seeded.
        assert _steps(conn, configured, "technical") == [("technical", 0, mine)]
        assert set(_agents(conn, configured)) == {"Meu arquiteto", CARDS}

        # A writer "Gerador de cards" cannot be the default: it comes under the fallback name.
        agents = _agents(conn, writer)
        assert agents[CARDS][0] == writer_cards and agents[CARDS][4] == 1
        assert agents[f"{CARDS} (padrão)"][1] == CARD_GENERATOR.prompt
        assert _steps(conn, writer, "card_generation") == [("card_generation", 0, agents[f"{CARDS} (padrão)"][0])]

        # A custom command is fine for card generation.
        assert _steps(conn, commanded, "card_generation") == [("card_generation", 0, commanded_cards)]

        # Both names taken by incompatible agents: the stage stays empty.
        assert _steps(conn, blocked, "technical") == []

    snapshot = _dump(db)
    command.downgrade(cfg, "0017")
    command.upgrade(cfg, "0018")
    assert _dump(db) == snapshot


def _dump(db: Path) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    with sqlite3.connect(db) as conn:
        agents = conn.execute("SELECT id, name, prompt, description, version FROM agents ORDER BY id").fetchall()
        steps = conn.execute("SELECT project_id, scope, agent_id FROM pipeline_steps ORDER BY project_id, scope").fetchall()
    return agents, steps


def test_unedited_029_instructions_are_refreshed(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0017")
    with sqlite3.connect(db) as conn:
        pid = _project(conn)
        cards = _agent(
            conn, pid, CARDS, prompt=M.LEGACY_CARD_GENERATOR_PROMPT, description=M.LEGACY_CARD_GENERATOR_DESCRIPTION
        )
        _step(conn, pid, "card_generation", cards)
        _agent(
            conn,
            pid,
            f"{TECHNICAL} (padrão)",
            prompt=M.LEGACY_TECHNICAL_PROMPT,
            description="Minha descrição",
        )
        edited = _project(conn)
        _agent(conn, edited, TECHNICAL, prompt=M.LEGACY_TECHNICAL_PROMPT + "\nUse sempre Redis.")
        _agent(conn, edited, CARDS, prompt="Meu prompt", description=M.LEGACY_CARD_GENERATOR_DESCRIPTION)
        other = _project(conn)
        _agent(conn, other, "Outro", prompt=M.LEGACY_CARD_GENERATOR_PROMPT)
        conn.commit()

    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        agents = _agents(conn, pid)
        assert agents[CARDS][1:4] == (CARD_GENERATOR.prompt, CARD_GENERATOR.description, 2)
        # The prompt is refreshed; an edited description stays.
        assert agents[f"{TECHNICAL} (padrão)"][1:4] == (TECHNICAL_ARCHITECT.prompt, "Minha descrição", 2)
        # The refreshed "(padrão)" agent is the one linked: "Arquiteto técnico" was free, so it was created.
        assert _steps(conn, pid, "technical") == [("technical", 0, agents[TECHNICAL][0])]
        updated_at = conn.execute("SELECT updated_at, created_at FROM agents WHERE id = ?", (cards,)).fetchone()
        assert updated_at[0] != updated_at[1]

        mine = _agents(conn, edited)
        assert mine[TECHNICAL][1:4] == (M.LEGACY_TECHNICAL_PROMPT + "\nUse sempre Redis.", "", 1)
        # Only the description was still the 029 one.
        assert mine[CARDS][1:4] == ("Meu prompt", CARD_GENERATOR.description, 1)

        assert _agents(conn, other)["Outro"][1:4] == (M.LEGACY_CARD_GENERATOR_PROMPT, "", 1)

    command.downgrade(cfg, "0017")
    command.upgrade(cfg, "0018")
    with sqlite3.connect(db) as conn:
        assert _agents(conn, pid)[CARDS][3] == 2
