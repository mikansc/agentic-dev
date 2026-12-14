"""0036 converts ready_for_merge, deduplicates epic cards, adds uq_task_cards_epic_controller and backfills."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-14 00:00:00"
EARLIER = "2026-12-13 00:00:00"
EARLIEST = "2026-12-12 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _insert_project(conn: sqlite3.Connection) -> str:
    pid = _id()
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'Proj', 'https://github.com/a/b', 'main')",
        (pid,),
    )
    return pid


def _insert_board(
    conn: sqlite3.Connection,
    project_id: str,
    *,
    prefix: str,
    is_default: bool,
    next_card_number: int = 1,
) -> str:
    bid = _id()
    conn.execute(
        "INSERT INTO kanban_boards (id, project_id, prefix, name, is_default, next_card_number, columns_version) "
        "VALUES (?, ?, ?, ?, ?, ?, 0)",
        (bid, project_id, prefix, f"Board {prefix}", int(is_default), next_card_number),
    )
    return bid


def _insert_epic(
    conn: sqlite3.Connection,
    project_id: str,
    *,
    title: str,
    objective: str = "Obj",
    status: str = "executing",
    target_board_id: str | None = None,
    job_action: str | None = None,
    job_id: str | None = None,
    archived: bool = False,
) -> str:
    eid = _id()
    conn.execute(
        "INSERT INTO epics (id, project_id, title, objective, status, prd, technical_revision, "
        "target_board_id, job_action, job_id, archived_at, archived_by, archive_reason, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, '', 0, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            eid,
            project_id,
            title,
            objective,
            status,
            target_board_id,
            job_action,
            job_id,
            NOW if archived else None,
            "alice" if archived else None,
            "done" if archived else None,
            NOW,
            NOW,
        ),
    )
    return eid


def _insert_card(
    conn: sqlite3.Connection,
    project_id: str,
    board_id: str,
    number: int,
    *,
    epic_id: str | None = None,
    card_type: str = "task",
    column: str = "backlog",
    position: int = 0,
    is_archived: bool = False,
    created_at: str = NOW,
) -> str:
    cid = _id()
    conn.execute(
        "INSERT INTO task_cards (id, project_id, epic_id, board_id, number, type, title, description, "
        '"column", position, status, agentic_execution, is_archived, requirement_refs, decision_keys, '
        "created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'Card', 'desc', ?, ?, 'idle', 1, ?, '[]', '[]', ?, ?)",
        (cid, project_id, epic_id, board_id, number, card_type, column, position, int(is_archived), created_at, NOW),
    )
    return cid


def test_upgrade_converts_deduplicates_indexes_and_backfills_and_downgrade_drops_index_only(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0035")

    with sqlite3.connect(db) as conn:
        project = _insert_project(conn)
        default_board = _insert_board(conn, project, prefix="DEF", is_default=True, next_card_number=10)
        custom_board = _insert_board(conn, project, prefix="CUS", is_default=False, next_card_number=20)

        # Existing backlog card on default_board to verify next position calculation (max=4 -> 5).
        _insert_card(conn, project, default_board, 1, position=4)

        # 1) Epic in ready_for_merge with finalize_pr job_action/job_id + no controller card -> executing + backfill.
        epic_rfm = _insert_epic(
            conn,
            project,
            title="RFM Epic",
            objective="Ship it",
            status="ready_for_merge",
            target_board_id=None,
            job_action="finalize_pr",
            job_id=_id(),
        )
        # 2) Epic with check_pr job_action/job_id and explicit target_board_id -> backfill on custom_board.
        epic_check = _insert_epic(
            conn,
            project,
            title="Check PR Epic",
            objective="Merge check",
            status="executing",
            target_board_id=custom_board,
            job_action="check_pr",
            job_id=_id(),
        )
        # 3) Epic with prepare job_action (must NOT be cleared) and duplicate epic cards:
        #    one older archived epic card + two non-archived epic cards -> keep oldest non-archived.
        keep_job_id = _id()
        epic_dup = _insert_epic(
            conn,
            project,
            title="Dup Epic",
            status="preparing",
            target_board_id=default_board,
            job_action="prepare",
            job_id=keep_job_id,
        )
        dup_archived_oldest = _insert_card(
            conn,
            project,
            default_board,
            2,
            epic_id=epic_dup,
            card_type="epic",
            is_archived=True,
            created_at=EARLIEST,
        )
        dup_active_oldest = _insert_card(
            conn,
            project,
            default_board,
            3,
            epic_id=epic_dup,
            card_type="epic",
            is_archived=False,
            created_at=EARLIER,
        )
        dup_active_newer = _insert_card(
            conn,
            project,
            default_board,
            4,
            epic_id=epic_dup,
            card_type="epic",
            is_archived=False,
            created_at=NOW,
        )

        # 4) Epic where all duplicate epic cards are archived -> keeps oldest archived, converts others.
        epic_all_arch_dup = _insert_epic(conn, project, title="All Arch Dup", target_board_id=default_board)
        arch_keep = _insert_card(
            conn,
            project,
            default_board,
            5,
            epic_id=epic_all_arch_dup,
            card_type="epic",
            is_archived=True,
            created_at=EARLIER,
        )
        arch_drop = _insert_card(
            conn,
            project,
            default_board,
            6,
            epic_id=epic_all_arch_dup,
            card_type="epic",
            is_archived=True,
            created_at=NOW,
        )

        # 5) Completed and archived epics must NOT receive backfill.
        epic_completed = _insert_epic(conn, project, title="Done", status="completed")
        epic_archived = _insert_epic(conn, project, title="Archived", status="executing", archived=True)
        conn.commit()

    command.upgrade(cfg, "0036")

    with sqlite3.connect(db) as conn:
        # Step 1 assertions: ready_for_merge -> executing, finalize_pr/check_pr cleared, prepare kept.
        assert conn.execute("SELECT status, job_action, job_id FROM epics WHERE id = ?", (epic_rfm,)).fetchone() == (
            "executing",
            None,
            None,
        )
        assert conn.execute("SELECT status, job_action, job_id FROM epics WHERE id = ?", (epic_check,)).fetchone() == (
            "executing",
            None,
            None,
        )
        assert conn.execute("SELECT status, job_action, job_id FROM epics WHERE id = ?", (epic_dup,)).fetchone() == (
            "preparing",
            "prepare",
            keep_job_id,
        )

        # Step 2 assertions: deduplication preserved oldest non-archived (and oldest archived when all archived).
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (dup_archived_oldest,)).fetchone() == ("task",)
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (dup_active_oldest,)).fetchone() == ("epic",)
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (dup_active_newer,)).fetchone() == ("task",)

        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (arch_keep,)).fetchone() == ("epic",)
        assert conn.execute("SELECT type FROM task_cards WHERE id = ?", (arch_drop,)).fetchone() == ("task",)

        # Step 3 assertions: partial unique index exists and enforces uniqueness.
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(task_cards)")}
        assert "uq_task_cards_epic_controller" in indexes
        with pytest.raises(sqlite3.IntegrityError):
            _insert_card(conn, project, default_board, 99, epic_id=epic_dup, card_type="epic")
        # Multiple task cards for same epic and standalone epic cards (epic_id IS NULL) remain allowed.
        _insert_card(conn, project, default_board, 100, epic_id=epic_dup, card_type="task")
        _insert_card(conn, project, default_board, 101, epic_id=None, card_type="epic")
        _insert_card(conn, project, default_board, 102, epic_id=None, card_type="epic")

        # Step 4 assertions: backfill on default_board (for null target_board_id) and custom_board.
        rfm_card = conn.execute(
            'SELECT board_id, number, "column", position, status, agentic_execution, is_archived, '
            "title, description, requirement_refs, decision_keys "
            "FROM task_cards WHERE epic_id = ? AND type = 'epic'",
            (epic_rfm,),
        ).fetchone()
        assert rfm_card == (default_board, 10, "backlog", 5, "idle", 0, 0, "RFM Epic", "Ship it", "[]", "[]")
        assert conn.execute("SELECT target_board_id FROM epics WHERE id = ?", (epic_rfm,)).fetchone() == (
            default_board,
        )

        check_card = conn.execute(
            'SELECT board_id, number, "column", position, status, agentic_execution, is_archived, title, description '
            "FROM task_cards WHERE epic_id = ? AND type = 'epic'",
            (epic_check,),
        ).fetchone()
        assert check_card == (custom_board, 20, "backlog", 0, "idle", 0, 0, "Check PR Epic", "Merge check")

        # next_card_number incremented on both boards.
        assert conn.execute("SELECT next_card_number FROM kanban_boards WHERE id = ?", (default_board,)).fetchone() == (
            11,
        )
        assert conn.execute("SELECT next_card_number FROM kanban_boards WHERE id = ?", (custom_board,)).fetchone() == (
            21,
        )

        # Completed and archived epics received no cards.
        assert conn.execute("SELECT COUNT(*) FROM task_cards WHERE epic_id = ?", (epic_completed,)).fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM task_cards WHERE epic_id = ?", (epic_archived,)).fetchone() == (0,)

    # Downgrade removes only the partial unique index and preserves backfilled cards.
    command.downgrade(cfg, "0035")

    with sqlite3.connect(db) as conn:
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(task_cards)")}
        assert "uq_task_cards_epic_controller" not in indexes
        assert conn.execute(
            "SELECT COUNT(*) FROM task_cards WHERE epic_id = ? AND type = 'epic'", (epic_rfm,)
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT COUNT(*) FROM task_cards WHERE epic_id = ? AND type = 'epic'", (epic_check,)
        ).fetchone() == (1,)
