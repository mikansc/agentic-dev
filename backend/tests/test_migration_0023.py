"""0023 adds usage_records.epic_id, keeps the usage when its run, turn or epic goes away, and backfills it
(consumo por épico, D1/D2/D5)."""

import importlib.util
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from app.core.database import Base
from tests.test_migration_0002_data import BACKEND, alembic_config

NOW = "2026-11-01 10:00:00"


def _id() -> str:
    return uuid.uuid4().hex


class Seed:
    """Rows of one project, inserted straight into the database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.project = _id()
        self.board = _id()
        self.agent = _id()
        self.number = 0
        self.repository: str | None = None
        project_columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        if "repo_url" in project_columns:
            conn.execute(
                "INSERT INTO projects (id, name, repo_url, default_branch) "
                "VALUES (?, 'P', 'https://github.com/a/b', 'main')",
                (self.project,),
            )
        else:
            conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (self.project,))
            self.repository = _id()
            conn.execute(
                "INSERT INTO project_repositories "
                "(id, project_id, repo_url, repo_slug, default_branch, adr_dir, position) "
                "VALUES (?, ?, 'https://github.com/a/b', 'a/b', 'main', 'docs/adr', 0)",
                (self.repository, self.project),
            )
        conn.execute(
            "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
            "VALUES (?, ?, 'P', 'P', 1, 10, 0)",
            (self.board, self.project),
        )

    def epic(self) -> str:
        eid = _id()
        self.conn.execute(
            "INSERT INTO epics (id, project_id, title, objective, status, prd) VALUES (?, ?, 'E', '', 'active', '')",
            (eid, self.project),
        )
        return eid

    def card(self, epic: str | None) -> str:
        cid = _id()
        self.number += 1
        # The models' schema (0050+) gives every task card a repository (D7).
        card_columns = {row[1] for row in self.conn.execute("PRAGMA table_info(task_cards)")}
        extra_column, extra_value = (", repository_id", ", ?") if "repository_id" in card_columns else ("", "")
        self.conn.execute(
            'INSERT INTO task_cards (id, project_id, epic_id, board_id, number, title, description, "column", '
            f"position, status, is_archived, requirement_refs, decision_keys{extra_column}) "
            f"VALUES (?, ?, ?, ?, ?, 'C', '', 'doing', 0, 'idle', 0, '[]', '[]'{extra_value})",
            (cid, self.project, epic, self.board, self.number, *((self.repository,) if extra_column else ())),
        )
        return cid

    def run(self, *, card: str | None = None, epic: str | None = None) -> str:
        rid = _id()
        self.conn.execute(
            "INSERT INTO agent_runs (id, project_id, card_id, epic_id, job_id, scope, target, step_index, "
            "agent_snapshot, output, skills_called, warnings, status) "
            "VALUES (?, ?, ?, ?, ?, 'column', 'doing', 0, '{}', '', '[]', '[]', 'success')",
            (rid, self.project, card, epic, _id()),
        )
        return rid

    def turn(self, epic: str | None) -> str:
        iid, tid = _id(), _id()
        self.conn.execute(
            "INSERT INTO discover_ideas (id, project_id, epic_id, title, initial_text, status) "
            "VALUES (?, ?, ?, 'I', 'x', 'refining')",
            (iid, self.project, epic),
        )
        self.conn.execute(
            "INSERT INTO discover_turns (id, idea_id, job_id, kind, status, agent_snapshot, session_reset, started_at) "
            "VALUES (?, ?, ?, 'chat', 'succeeded', '{}', 0, ?)",
            (tid, iid, _id(), NOW),
        )
        return tid

    def usage(self, *, run: str | None = None, turn: str | None = None, epic: str | None = None) -> str:
        uid = _id()
        columns = "id, agent_run_id, discover_turn_id, project_id, source, agent_name, run_status, occurred_at, state"
        columns += ", input_tokens, output_tokens, cache_read_tokens, cache_write_tokens"
        values = "?, ?, ?, ?, 'card', 'A', 'success', ?, 'none', 0, 0, 0, 0"
        args: list[str | None] = [uid, run, turn, self.project, NOW]
        if epic is not None:
            columns += ", epic_id"
            values += ", ?"
            args.append(epic)
        self.conn.execute(f"INSERT INTO usage_records ({columns}, created_at, updated_at) VALUES ({values}, ?, ?)", [*args, NOW, NOW])
        return uid

    def epic_of(self, usage: str) -> str | None:
        row = self.conn.execute("SELECT epic_id FROM usage_records WHERE id = ?", (usage,)).fetchone()
        assert row is not None
        return None if row[0] is None else str(row[0])


def _connect(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db, isolation_level=None)
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def run_backfill(db: Path) -> None:
    """Runs the migration's own backfill statements again, as `op.execute` would."""
    spec = importlib.util.spec_from_file_location("m0023", BACKEND / "alembic" / "versions" / "0023_usage_epic_id.py")
    assert spec and spec.loader
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.backfill()
    engine.dispose()


@pytest.fixture(params=["migrated", "metadata"])
def conn(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """The same schema built by the migrations and by the models, with foreign keys enforced."""
    db = tmp_path / "m.db"
    if request.param == "migrated":
        command.upgrade(alembic_config(db), "0023")
    else:
        engine = create_engine(f"sqlite:///{db}")
        Base.metadata.create_all(engine)
        engine.dispose()
    connection = _connect(db)
    yield connection
    connection.close()


def test_epic_id_column_index_and_foreign_keys(conn: sqlite3.Connection) -> None:
    columns = {row[1]: row for row in conn.execute("PRAGMA table_info(usage_records)")}
    assert columns["epic_id"][3] == 0  # nullable
    schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'usage_records'").fetchone()[0]
    assert "REFERENCES epics (id) ON DELETE SET NULL" in schema
    assert "REFERENCES agent_runs (id) ON DELETE SET NULL" in schema
    assert "REFERENCES discover_turns (id) ON DELETE SET NULL" in schema
    indexes = {row[1]: row[0] for row in conn.execute("PRAGMA index_list(usage_records)")}
    cols = [r[2] for r in conn.execute("PRAGMA index_info(ix_usage_records_project_id_epic_id)")]
    assert "ix_usage_records_project_id_epic_id" in indexes and cols == ["project_id", "epic_id"]


def test_deleting_card_and_run_keeps_the_usage_and_its_epic(conn: sqlite3.Connection) -> None:
    seed = Seed(conn)
    epic = seed.epic()
    card = seed.card(epic)
    usage = seed.usage(run=seed.run(card=card), epic=epic)
    conn.execute("DELETE FROM task_cards WHERE id = ?", (card,))
    assert conn.execute("SELECT count(*) FROM agent_runs").fetchone()[0] == 0
    assert seed.epic_of(usage) == epic
    row = conn.execute("SELECT agent_run_id FROM usage_records WHERE id = ?", (usage,)).fetchone()
    assert row == (None,)


def test_deleting_an_idea_keeps_the_usage_of_its_turns(conn: sqlite3.Connection) -> None:
    seed = Seed(conn)
    epic = seed.epic()
    turn = seed.turn(epic)
    usage = seed.usage(turn=turn, epic=epic)
    conn.execute("DELETE FROM discover_ideas")
    assert seed.epic_of(usage) == epic


def test_deleting_the_epic_leaves_the_usage_without_epic(conn: sqlite3.Connection) -> None:
    seed = Seed(conn)
    epic = seed.epic()
    usage = seed.usage(run=seed.run(card=seed.card(epic)), epic=epic)
    conn.execute("DELETE FROM epics WHERE id = ?", (epic,))
    assert conn.execute("SELECT count(*) FROM usage_records WHERE id = ?", (usage,)).fetchone()[0] == 1
    assert seed.epic_of(usage) is None


def test_a_record_cannot_have_both_run_and_turn(conn: sqlite3.Connection) -> None:
    seed = Seed(conn)
    with pytest.raises(sqlite3.IntegrityError):
        seed.usage(run=seed.run(card=seed.card(None)), turn=seed.turn(None))


def test_backfill_fills_linked_records_and_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0022")
    conn = _connect(db)
    seed = Seed(conn)
    epic, other = seed.epic(), seed.epic()
    card_usage = seed.usage(run=seed.run(card=seed.card(epic)))
    epic_run_usage = seed.usage(run=seed.run(epic=other))
    discover_usage = seed.usage(turn=seed.turn(epic))
    standalone = seed.usage(run=seed.run(card=seed.card(None)))
    orphan_idea = seed.usage(turn=seed.turn(None))
    conn.close()

    command.upgrade(cfg, "0023")
    conn = _connect(db)
    seed.conn = conn

    def snapshot() -> list[tuple[str, str | None]]:
        return [(r[0], r[1]) for r in conn.execute("SELECT id, epic_id FROM usage_records ORDER BY id")]

    assert seed.epic_of(card_usage) == epic
    assert seed.epic_of(epic_run_usage) == other
    assert seed.epic_of(discover_usage) == epic
    assert seed.epic_of(standalone) is None
    assert seed.epic_of(orphan_idea) is None

    before = snapshot()
    conn.close()
    for _ in range(2):
        run_backfill(db)
    conn = _connect(db)
    seed.conn = conn
    assert snapshot() == before
    conn.close()


def test_backfill_does_not_overwrite_an_assigned_epic(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0023")
    conn = _connect(db)
    seed = Seed(conn)
    assigned, current = seed.epic(), seed.epic()
    usage = seed.usage(run=seed.run(card=seed.card(current)), epic=assigned)
    conn.close()
    run_backfill(db)
    conn = _connect(db)
    seed.conn = conn
    assert seed.epic_of(usage) == assigned
    conn.close()


def test_downgrade_drops_epic_id_and_orphans_then_upgrade_again(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0023")
    conn = _connect(db)
    seed = Seed(conn)
    epic = seed.epic()
    kept = seed.usage(run=seed.run(card=seed.card(epic)), epic=epic)
    orphan = seed.usage(run=None, turn=None)
    conn.close()

    command.downgrade(cfg, "0022")
    conn = _connect(db)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(usage_records)")}
    assert "epic_id" not in columns
    assert not [r for r in conn.execute("PRAGMA index_list(usage_records)") if r[1] == "ix_usage_records_project_id_epic_id"]
    ids = {r[0] for r in conn.execute("SELECT id FROM usage_records")}
    assert kept in ids and orphan not in ids
    schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'usage_records'").fetchone()[0]
    assert "REFERENCES agent_runs (id) ON DELETE CASCADE" in schema
    conn.close()

    command.upgrade(cfg, "0023")
