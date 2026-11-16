"""0025 brings the schema of the conversation restarts epic and goes back to 0024 (recomeçar conversas, D12)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-11-16 10:00:00"
ARCHIVABLE = ("discover_ideas", "discover_messages", "tech_rounds", "tech_decisions", "tech_decision_versions")


def _id() -> str:
    return uuid.uuid4().hex


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, tuple[int, int]]:
    """name -> (notnull, pk position)"""
    return {row[1]: (row[3], row[5]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _index_sql(conn: sqlite3.Connection, name: str) -> str:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone()
    assert row is not None, name
    return str(row[0])


def _seed(conn: sqlite3.Connection) -> dict[str, str]:
    """A product idea with a message, and an epic with its technical conversation, round, decision and version."""
    ids = {name: _id() for name in ("project", "epic", "idea", "technical", "message", "round", "decision")}
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (ids["project"],),
    )
    conn.execute(
        "INSERT INTO epics (id, project_id, title, objective, status, prd) VALUES (?, ?, 'E', '', 'planning', '')",
        (ids["epic"], ids["project"]),
    )
    for key, kind in (("idea", "product"), ("technical", "technical")):
        conn.execute(
            "INSERT INTO discover_ideas (id, project_id, kind, title, initial_text, status, epic_id) "
            "VALUES (?, ?, ?, 'I', 'I', 'refining', ?)",
            (ids[key], ids["project"], kind, ids["epic"]),
        )
    conn.execute(
        "INSERT INTO discover_messages (id, idea_id, seq, author, kind, body, state, created_at) "
        "VALUES (?, ?, 1, 'user', 'text', 'Oi', 'normal', ?)",
        (ids["message"], ids["idea"], NOW),
    )
    conn.execute(
        "INSERT INTO tech_rounds (id, epic_id, kind, seq, scope, changed_outside_scope, started_at, closed_at) "
        "VALUES (?, ?, 'initial', 1, '[]', '[]', ?, ?)",
        (ids["round"], ids["epic"], NOW, NOW),
    )
    conn.execute(
        "INSERT INTO tech_decisions (id, epic_id, key, position, current_version, review_state) "
        "VALUES (?, ?, 'D1', 1, 1, 'approved')",
        (ids["decision"], ids["epic"]),
    )
    conn.execute(
        "INSERT INTO tech_decision_versions (decision_id, version, round_id, title, description, requirement_refs, "
        "cross_cutting, tradeoffs, impacts, created_at) VALUES (?, 1, ?, 'T', 'D', '[]', 0, '', '', ?)",
        (ids["decision"], ids["round"], NOW),
    )
    conn.commit()
    return ids


def _archive_duplicates(conn: sqlite3.Connection, ids: dict[str, str]) -> None:
    """Archives the seeded rows and adds active copies with the same keys, as a restart of the technical
    conversation does; also archives the idea's message."""
    for table in ("tech_decision_versions", "tech_decisions", "tech_rounds"):
        conn.execute(f"UPDATE {table} SET archived_at = ?", (NOW,))
    conn.execute("UPDATE discover_ideas SET archived_at = ? WHERE id = ?", (NOW, ids["technical"]))
    conn.execute("UPDATE discover_messages SET archived_at = ? WHERE id = ?", (NOW, ids["message"]))
    new_round, new_decision = _id(), _id()
    conn.execute(
        "INSERT INTO discover_ideas (id, project_id, kind, title, initial_text, status, epic_id) "
        "VALUES (?, ?, 'technical', 'I', 'I', 'refining', ?)",
        (_id(), ids["project"], ids["epic"]),
    )
    conn.execute(
        "INSERT INTO tech_rounds (id, epic_id, kind, seq, scope, changed_outside_scope, started_at) "
        "VALUES (?, ?, 'initial', 1, '[]', '[]', ?)",
        (new_round, ids["epic"], NOW),
    )
    conn.execute(
        "INSERT INTO tech_decisions (id, epic_id, key, position, current_version, review_state) "
        "VALUES (?, ?, 'D1', 1, 1, 'approved')",
        (new_decision, ids["epic"]),
    )
    conn.execute(
        "INSERT INTO tech_decision_versions (id, decision_id, version, round_id, title, description, "
        "requirement_refs, cross_cutting, tradeoffs, impacts, created_at) "
        "VALUES (?, ?, 1, ?, 'T', 'D', '[]', 0, '', '', ?)",
        (_id(), new_decision, new_round, NOW),
    )
    conn.execute(
        "INSERT INTO discover_restarts (id, idea_id, message_id, actor_id, impact, created_at) "
        "VALUES (?, ?, ?, NULL, '{}', ?)",
        (_id(), ids["idea"], ids["message"], NOW),
    )
    conn.commit()


def test_upgrade_keeps_data_and_makes_the_unique_keys_partial(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0024")
    with sqlite3.connect(db) as conn:
        ids = _seed(conn)

    command.upgrade(cfg, "0025")
    with sqlite3.connect(db) as conn:
        for table in ARCHIVABLE:
            columns = _columns(conn, table)
            assert columns["archived_at"][0] == 0 and columns["restart_id"][0] == 0
            assert conn.execute(f"SELECT count(*) FROM {table} WHERE archived_at IS NULL").fetchone()[0] >= 1
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
            assert "REFERENCES discover_restarts (id) ON DELETE SET NULL" in schema
        assert "summary_snapshot" in _columns(conn, "tech_rounds")
        assert _columns(conn, "epics")["product_review_at"][0] == 0
        assert conn.execute("SELECT count(*) FROM discover_restarts").fetchone() == (0,)

        # The existing version got an id, now the primary key.
        versions = _columns(conn, "tech_decision_versions")
        assert versions["id"] == (1, 1) and versions["decision_id"][1] == 0 and versions["version"][1] == 0
        (version_id,) = conn.execute("SELECT id FROM tech_decision_versions").fetchone()
        assert uuid.UUID(version_id)

        for name in (
            "uq_discover_ideas_epic_kind",
            "uq_tech_rounds_epic_seq",
            "uq_tech_decisions_epic_key",
            "uq_tech_decision_versions_decision_version",
        ):
            assert "WHERE archived_at IS NULL" in _index_sql(conn, name)
        # The batch rebuild of tech_rounds keeps the one-open-round index partial.
        assert "WHERE closed_at IS NULL" in _index_sql(conn, "ix_tech_rounds_one_open")

        # Archived rows free their keys; active ones still collide.
        _archive_duplicates(conn, ids)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO tech_decisions (id, epic_id, key, position, current_version, review_state) "
                "VALUES (?, ?, 'D1', 2, 1, 'approved')",
                (_id(), ids["epic"]),
            )


def test_downgrade_drops_archived_rows_and_restores_0024(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0024")
    with sqlite3.connect(db) as conn:
        ids = _seed(conn)
    command.upgrade(cfg, "0025")
    with sqlite3.connect(db) as conn:
        _archive_duplicates(conn, ids)

    command.downgrade(cfg, "0024")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "discover_restarts" not in tables
        for table in ARCHIVABLE:
            assert {"archived_at", "restart_id"}.isdisjoint(_columns(conn, table))
        assert "product_review_at" not in _columns(conn, "epics")
        assert "summary_snapshot" not in _columns(conn, "tech_rounds")
        versions = _columns(conn, "tech_decision_versions")
        assert "id" not in versions and versions["decision_id"][1] == 1 and versions["version"][1] == 2

        # Only the active copies are left; the archived conversation stays, detached from the epic.
        assert conn.execute("SELECT count(*) FROM tech_rounds").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM tech_decisions").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM tech_decision_versions").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM discover_messages").fetchone() == (0,)
        assert conn.execute("SELECT epic_id FROM discover_ideas WHERE id = ?", (ids["technical"],)).fetchone() == (
            None,
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO tech_decisions (id, epic_id, key, position, current_version, review_state) "
                "VALUES (?, ?, 'D1', 2, 1, 'approved')",
                (_id(), ids["epic"]),
            )

    command.upgrade(cfg, "0025")
