import sqlite3
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config


def test_migration_matches_models(tmp_path: Path) -> None:
    cfg = alembic_config(tmp_path / "m.db")
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if models drifted from the migrations
    command.downgrade(cfg, "base")


def test_0005_creates_the_single_app_settings_row(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0005")
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT id, instance_name, new_project_auto_advance FROM app_settings").fetchall()
        assert rows == [(1, None, "{}")]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO app_settings (id, new_project_auto_advance) VALUES (2, '{}')")

    command.downgrade(cfg, "0004")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "app_settings" not in tables


def test_0006_creates_personal_access_tokens_with_indexes(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0006")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(personal_access_tokens)")}
        assert columns == {
            "id",
            "owner_username",
            "name",
            "scope",
            "token_hash",
            "token_prefix",
            "expires_at",
            "last_used_at",
            "revoked_at",
            "created_at",
            "updated_at",
        }
        indexes = {row[1]: row[2] for row in conn.execute("PRAGMA index_list(personal_access_tokens)")}
        unique_columns = {
            conn.execute(f"PRAGMA index_info({name!r})").fetchone()[2] for name, unique in indexes.items() if unique
        }
        assert "token_hash" in unique_columns
        assert "ix_personal_access_tokens_owner_username" in indexes

    command.downgrade(cfg, "0005")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "personal_access_tokens" not in tables


_CARD_INSERT = (
    "INSERT INTO task_cards (id, project_id, delivery_id, title, description, \"column\", position, status, "
    "is_archived, created_at, updated_at) VALUES (?, ?, ?, 'T', '', 'backlog', 0, 'idle', 0, "
    "'2026-10-27 00:00:00', '2026-10-27 00:00:00')"
)


def test_0008_makes_card_delivery_optional(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0007")
    with sqlite3.connect(db) as conn:
        notnull = {row[1]: row[3] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert notnull["delivery_id"] == 1
        conn.execute(_CARD_INSERT, ("c1", "p1", "d1"))

    command.upgrade(cfg, "0008")
    with sqlite3.connect(db) as conn:
        notnull = {row[1]: row[3] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert notnull["delivery_id"] == 0
        assert conn.execute("SELECT delivery_id FROM task_cards WHERE id = 'c1'").fetchone() == ("d1",)
        conn.execute(_CARD_INSERT, ("c2", "p1", None))

    # Downgrading drops standalone cards: delivery_id cannot be NOT NULL otherwise.
    command.downgrade(cfg, "0007")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT id FROM task_cards").fetchall() == [("c1",)]
        notnull = {row[1]: row[3] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert notnull["delivery_id"] == 1


def test_0009_adds_card_resume_step(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0008")
    with sqlite3.connect(db) as conn:
        conn.execute(_CARD_INSERT, ("c1", "p1", None))

    command.upgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert columns["resume_step_index"][3] == 0  # nullable
        assert conn.execute("SELECT resume_step_index FROM task_cards WHERE id = 'c1'").fetchone() == (None,)

    command.downgrade(cfg, "0008")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert "resume_step_index" not in columns


def test_0010_creates_the_discover_tables(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0010")
    with sqlite3.connect(db) as conn:
        columns = {
            table: {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            for table in ("discover_ideas", "discover_messages", "discover_turns")
        }
        assert {"active_turn_id", "agent_session_id", "draft_prd", "delivery_id", "closed_at"} <= columns["discover_ideas"]
        assert {"seq", "author", "kind", "body", "payload", "state", "turn_id"} <= columns["discover_messages"]
        assert {"job_id", "kind", "trigger_message_id", "agent_snapshot", "session_reset"} <= columns["discover_turns"]
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(discover_ideas)")}
        assert "ix_discover_ideas_project_updated" in indexes

    command.downgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not tables & {"discover_ideas", "discover_messages", "discover_turns"}


def test_0027_creates_clone_requests_with_one_active_request_per_machine(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0027")
    with sqlite3.connect(db) as conn:
        index = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'uq_clone_requests_active'").fetchone()[0]
        assert "UNIQUE" in index and "status IN ('pending', 'cloning')" in index
        columns = {row[1] for row in conn.execute("PRAGMA table_info(runner_repo_stats)")}
        assert columns == {"runner_id", "project_id", "size_bytes", "measured_at", "dirty", "branch"}

    command.downgrade(cfg, "0026")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not {"clone_requests", "runner_repo_stats"} & tables


def _clone_request(conn: sqlite3.Connection, request_id: str, status: str) -> None:
    conn.execute(
        "INSERT INTO clone_requests (id, project_id, runner_id, status, attempt) VALUES (?, 'p1', 'r1', ?, 1)",
        (request_id, status),
    )


def test_0028_a_request_awaiting_confirmation_is_active(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0028")
    with sqlite3.connect(db) as conn:
        index = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'uq_clone_requests_active'").fetchone()[0]
        assert "status IN ('awaiting_confirmation', 'pending', 'cloning')" in index
        _clone_request(conn, "a", "awaiting_confirmation")
        # One active request per (project, machine): a second one, awaiting or confirmed, is refused (D4).
        with pytest.raises(sqlite3.IntegrityError):
            _clone_request(conn, "b", "pending")
        _clone_request(conn, "c", "refused")
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, number, title, description, \"column\", position, "
            "status, is_archived, requirement_refs, decision_keys) "
            "VALUES ('c1', 'p1', 'b1', 1, 'T', '', 'doing', 0, 'waiting_clone', 0, '[]', '[]')"
        )
        conn.commit()

    # The previous revision knows neither status: the request is refused and the card waits as queued.
    command.downgrade(cfg, "0027")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT status FROM clone_requests WHERE id = 'a'").fetchone() == ("refused",)
        assert conn.execute("SELECT status FROM task_cards WHERE id = 'c1'").fetchone() == ("queued",)
        index = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'uq_clone_requests_active'").fetchone()[0]
        assert "status IN ('pending', 'cloning')" in index


def test_0029_adds_the_epic_waiting_clone_timestamp(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0029")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(epics)")}
        # Nullable timestamp, null by default: the waiting state is only filled while the job waits (D2).
        assert columns["waiting_clone_at"][2] == "DATETIME" and columns["waiting_clone_at"][3] == 0

    command.downgrade(cfg, "0028")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(epics)")}
        assert "waiting_clone_at" not in columns


def test_0035_adds_the_effort_columns(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0035")
    with sqlite3.connect(db) as conn:
        model_columns = {row[1]: row for row in conn.execute("PRAGMA table_info(model_catalog)")}
        # Models start with no effort level available (RF-07); agents start without one.
        assert model_columns["available_efforts"][3] == 1
        assert model_columns["available_efforts"][4] == "'[]'"
        agent_columns = {row[1]: row for row in conn.execute("PRAGMA table_info(agents)")}
        assert agent_columns["effort"][2] == "VARCHAR(20)" and agent_columns["effort"][3] == 0

    command.downgrade(cfg, "0034")
    with sqlite3.connect(db) as conn:
        assert "available_efforts" not in {row[1] for row in conn.execute("PRAGMA table_info(model_catalog)")}
        assert "effort" not in {row[1] for row in conn.execute("PRAGMA table_info(agents)")}

    command.upgrade(cfg, "0035")


def test_0033_adds_the_clone_lifecycle_columns_to_runner_repo_stats(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0033")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(runner_repo_stats)")}
        # Every new value is nullable: older measurements keep working (D5, D6, D7).
        for name in ("worktrees_size_bytes", "last_used_at", "removed_externally_at", "removal_reason"):
            assert columns[name][3] == 0
        assert columns["removal_reason"][2] == "VARCHAR(40)"

    command.downgrade(cfg, "0032")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(runner_repo_stats)")}
        assert not columns & {"worktrees_size_bytes", "last_used_at", "removed_externally_at", "removal_reason"}


def test_0037_adds_nullable_github_issue_number(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0036")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO task_cards (id, project_id, board_id, number, type, title, description, \"column\", "
            "position, status, agentic_execution, is_archived, requirement_refs, decision_keys, created_at, updated_at) "
            "VALUES ('c1', 'p1', 'b1', 1, 'task', 'Existing', '', 'backlog', 0, 'idle', 1, 0, '[]', '[]', "
            "'2026-12-14 00:00:00', '2026-12-14 00:00:00')"
        )

    command.upgrade(cfg, "0037")
    with sqlite3.connect(db) as conn:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert columns["github_issue_number"][3] == 0  # nullable
        assert conn.execute("SELECT github_issue_number FROM task_cards WHERE id = 'c1'").fetchone() == (None,)

    command.downgrade(cfg, "0036")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(task_cards)")}
        assert "github_issue_number" not in columns
        assert conn.execute("SELECT id FROM task_cards WHERE id = 'c1'").fetchone() == ("c1",)
