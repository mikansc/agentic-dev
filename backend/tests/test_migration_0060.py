"""0060 fills agents.actions and skills from 90 days of use and bumps the version of column agents (epic 1cc2aba3, D9)."""

import importlib.util
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config
from tests.test_migration_0051 import _seed_project

PREFIX = "mcp__agentic-dev__"


def _id() -> str:
    return uuid.uuid4().hex


def _stamp(days_ago: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S.%f")


def _agent(conn: sqlite3.Connection, project: str, name: str, skills: list[str] | None = None) -> str:
    agent = _id()
    conn.execute(
        "INSERT INTO agents (id, project_id, name, description, model_id, prompt, skills, actions, command, can_write, "
        "version, created_at, updated_at) VALUES (?, ?, ?, '', NULL, 'p', ?, '[]', NULL, 0, 3, ?, ?)",
        (agent, project, name, json.dumps(skills or []), _stamp(200), _stamp(200)),
    )
    return agent


def _step(conn: sqlite3.Connection, project: str, board: str | None, scope: str, agent: str, position: int) -> None:
    conn.execute(
        "INSERT INTO pipeline_steps (id, project_id, board_id, scope, target, position, agent_id, chain_previous, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
        (_id(), project, board, scope, "doing" if board else scope, position, agent, _stamp(200), _stamp(200)),
    )


def _call(
    conn: sqlite3.Connection,
    project: str,
    agent: str,
    tools: list[list[str]] | None,
    *,
    days_ago: float = 1,
    stage_kind: str = "column",
    steps_reported: bool = True,
) -> None:
    record = _id()
    conn.execute(
        "INSERT INTO usage_records (id, project_id, source, agent_id, agent_name, run_status, occurred_at, state, "
        "input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, stage_kind, steps_reported, "
        "created_at, updated_at) VALUES (?, ?, 'card', ?, 'A', 'success', ?, 'complete', 0, 0, 0, 0, ?, ?, ?, ?)",
        (record, project, agent, _stamp(days_ago), stage_kind, int(steps_reported), _stamp(days_ago), _stamp(days_ago)),
    )
    for position, names in enumerate(tools or [], start=1):
        conn.execute(
            "INSERT INTO usage_record_steps (id, usage_record_id, position, input_tokens, output_tokens, "
            "cache_read_tokens, cache_write_tokens, tools) VALUES (?, ?, ?, 0, 0, 0, 0, ?)",
            (_id(), record, position, json.dumps([{"name": n, "target": None} for n in names])),
        )


def _run(conn: sqlite3.Connection, project: str, agent: str, skills: list[str], *, days_ago: float = 1, scope: str = "column") -> None:
    conn.execute(
        "INSERT INTO agent_runs (id, project_id, job_id, card_id, scope, target, step_index, agent_id, agent_snapshot, "
        "output, skills_called, warnings, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'doing', 0, ?, '{}', '', ?, '[]', 'success', ?, ?)",
        (_id(), project, _id(), _id(), scope, agent, json.dumps(skills), _stamp(days_ago), _stamp(days_ago)),
    )


def _read(db: Path, agent: str) -> tuple[list[str], list[str], dict | None, int]:
    with sqlite3.connect(db) as conn:
        skills, actions, summary, version = conn.execute(
            "SELECT skills, actions, rollout_summary, version FROM agents WHERE id = ?", (agent,)
        ).fetchone()
    return json.loads(skills), json.loads(actions), json.loads(summary) if summary else None, version


@pytest.fixture
def migrated(tmp_path: Path) -> tuple[Path, dict[str, str], object]:
    db = tmp_path / "m0060.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0059")
    project, board = _id(), _id()
    agents: dict[str, str] = {}
    with sqlite3.connect(db) as conn:
        _seed_project(conn, project, board)
        for key, skills in (
            ("used", ["old-skill"]),
            ("nodetail", ["keep-me"]),
            ("unused", ["stale"]),
            ("outside", ["manual"]),
            ("window", []),
        ):
            agents[key] = _agent(conn, project, key, skills)
        for position, key in enumerate(("used", "nodetail", "unused", "window")):
            _step(conn, project, board, "column", agents[key], position)
        _step(conn, project, None, "discover", agents["outside"], 0)

        # used: Claude prefix, agy suffix names, a foreign MCP server, a blocked op, a built-in and a discover call
        _call(
            conn,
            project,
            agents["used"],
            [
                [f"{PREFIX}get_card", f"{PREFIX}update_card_handoff", "Read"],
                [f"{PREFIX}delete_card", "mcp__other__create_card"],
            ],
        )
        _call(conn, project, agents["used"], [["agentic-dev:move_card"], ["mcp_agentic-dev_get_card_logs", "update_card"]])
        _call(conn, project, agents["used"], [[f"{PREFIX}run_card"]], stage_kind="discover")
        _call(conn, project, agents["used"], [[f"{PREFIX}archive_card"]], days_ago=120)
        _run(conn, project, agents["used"], ["s-b", "s-a"])
        _run(conn, project, agents["used"], ["s-a", "s-epic"], scope="technical")
        _run(conn, project, agents["used"], ["s-old"], days_ago=120)

        # nodetail: has runs with skills and a call without per-step detail
        _call(conn, project, agents["nodetail"], None, steps_reported=False)
        _run(conn, project, agents["nodetail"], ["lost"])
        # window: only used outside the window, so no history
        _call(conn, project, agents["window"], [[f"{PREFIX}get_card"]], days_ago=100)
        # outside: used, but not in a column pipeline
        _call(conn, project, agents["outside"], [[f"{PREFIX}get_card"]])
        conn.commit()
    return db, agents, alembic_config(db)


def test_fills_actions_and_skills_without_blocked_or_groups(migrated: tuple[Path, dict[str, str], object]) -> None:
    db, agents, cfg = migrated
    command.upgrade(cfg, "0060")  # type: ignore[arg-type]

    skills, actions, summary, version = _read(db, agents["used"])
    assert actions == ["get_card", "get_card_logs", "move_card", "update_card", "update_card_handoff"]
    assert skills == ["s-a", "s-b", "s-epic"]
    assert version == 4
    assert summary is not None
    assert summary["rollout"] == "0060" and summary["version"] == 4 and summary["no_history"] is False
    assert summary["previous_skills"] == ["old-skill"] and summary["previous_actions"] == []
    assert summary["filled"] == {"actions": actions, "skills": skills}
    assert summary["removed_forbidden"] == ["delete_card"]
    assert summary["window"]["days"] == 90 and summary["window"]["from"] < summary["window"]["to"]


def test_agents_without_detail_or_use_are_emptied_and_marked(migrated: tuple[Path, dict[str, str], object]) -> None:
    db, agents, cfg = migrated
    command.upgrade(cfg, "0060")  # type: ignore[arg-type]

    for key, previous in (("nodetail", ["keep-me"]), ("window", []), ("unused", ["stale"])):
        skills, actions, summary, version = _read(db, agents[key])
        assert (skills, actions, version) == ([], [], 4)
        assert summary is not None and summary["no_history"] is True
        assert summary["previous_skills"] == previous and summary["removed_forbidden"] == []


def test_agent_outside_columns_keeps_skills_and_version(migrated: tuple[Path, dict[str, str], object]) -> None:
    db, agents, cfg = migrated
    command.upgrade(cfg, "0060")  # type: ignore[arg-type]

    assert _read(db, agents["outside"]) == (["manual"], [], None, 3)


def test_downgrade_restores_previous_skills_and_clears_summary(migrated: tuple[Path, dict[str, str], object]) -> None:
    db, agents, cfg = migrated
    command.upgrade(cfg, "0060")  # type: ignore[arg-type]
    command.downgrade(cfg, "0059")  # type: ignore[arg-type]

    assert _read(db, agents["used"]) == (["old-skill"], [], None, 4)
    assert _read(db, agents["nodetail"])[:3] == (["keep-me"], [], None)
    assert _read(db, agents["outside"]) == (["manual"], [], None, 3)

    command.downgrade(cfg, "0058")  # type: ignore[arg-type]
    command.upgrade(cfg, "0060")  # type: ignore[arg-type]
    assert _read(db, agents["used"])[3] == 5


def _frozen_module() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0060_agent_actions_rollout.py"
    spec = importlib.util.spec_from_file_location("migration_0060", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("tool", "expected"),
    [
        (f"{PREFIX}get_card", "get_card"),
        ("mcp__other__get_card", None),
        ("agentic-dev:update_card_handoff", "update_card_handoff"),
        ("mcp_agentic-dev_get_card_logs", "get_card_logs"),
        ("get_card", "get_card"),
        ("forget_card", None),
        ("Read", None),
        (None, None),
    ],
)
def test_operation_of_matches_by_suffix_after_a_separator(tool: str | None, expected: str | None) -> None:
    assert _frozen_module().operation_of(tool) == expected
