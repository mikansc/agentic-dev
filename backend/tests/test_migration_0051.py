"""0051 adds tech_decision_versions.repository_ids and backfills existing versions with the legacy link (D9, D10)."""

import json
import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-21 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _seed_epic_version(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    epic_id: str,
    round_id: str,
    decision_id: str,
    version_id: str,
) -> None:
    conn.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, 'P', ?, ?)", (project_id, NOW, NOW))
    conn.execute(
        "INSERT INTO epics (id, project_id, title, objective, prd, status, created_at, updated_at) "
        "VALUES (?, ?, 'E', 'Obj', 'PRD', 'technical', ?, ?)",
        (epic_id, project_id, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO tech_rounds (id, epic_id, kind, seq, scope, changed_outside_scope, started_at) "
        "VALUES (?, ?, 'initial', 1, '[]', '[]', ?)",
        (round_id, epic_id, NOW),
    )
    conn.execute(
        "INSERT INTO tech_decisions (id, epic_id, key, position, current_version, review_state, created_at, updated_at) "
        "VALUES (?, ?, 'D1', 0, 1, 'approved', ?, ?)",
        (decision_id, epic_id, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO tech_decision_versions "
        "(id, decision_id, version, round_id, title, description, requirement_refs, cross_cutting, "
        " tradeoffs, impacts, created_at) "
        "VALUES (?, ?, 1, ?, 'T', 'Desc', '[]', 0, 'TO', 'Imp', ?)",
        (version_id, decision_id, round_id, NOW),
    )


def test_upgrade_and_downgrade_0051(tmp_path: Path) -> None:
    db = tmp_path / "m0051.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0050")

    project_id, epic_id, round_id, decision_id, version_id = _id(), _id(), _id(), _id(), _id()
    unlinked_link, later_link = _id(), _id()
    orphan_project_id, orphan_epic_id, orphan_round_id, orphan_decision_id, orphan_version_id = (
        _id(),
        _id(),
        _id(),
        _id(),
        _id(),
    )

    with sqlite3.connect(db) as conn:
        _seed_epic_version(
            conn,
            project_id=project_id,
            epic_id=epic_id,
            round_id=round_id,
            decision_id=decision_id,
            version_id=version_id,
        )
        # First by position is unlinked, second is active (legacy link must prefer active link).
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, "
            "position, unlinked_at, created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', 0, ?, ?, ?)",
            (unlinked_link, project_id, "https://github.com/acme/old", "acme/old", NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, "
            "position, created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', 1, ?, ?)",
            (project_id, project_id, "https://github.com/acme/demo", "acme/demo", NOW, NOW),
        )
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, "
            "position, created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', 2, ?, ?)",
            (later_link, project_id, "https://github.com/acme/web", "acme/web", NOW, NOW),
        )
        # Project without any link keeps default [] instead of failing the upgrade.
        _seed_epic_version(
            conn,
            project_id=orphan_project_id,
            epic_id=orphan_epic_id,
            round_id=orphan_round_id,
            decision_id=orphan_decision_id,
            version_id=orphan_version_id,
        )
        conn.commit()

    command.upgrade(cfg, "0051")

    assert "repository_ids" in _columns(db, "tech_decision_versions")
    with sqlite3.connect(db) as conn:
        rows = dict(conn.execute("SELECT id, repository_ids FROM tech_decision_versions").fetchall())
        assert json.loads(rows[version_id]) == [str(uuid.UUID(project_id))]
        assert json.loads(rows[orphan_version_id]) == []

        # Default value when omitted in a raw INSERT is [].
        new_version_id = _id()
        conn.execute(
            "INSERT INTO tech_decision_versions "
            "(id, decision_id, version, round_id, title, description, requirement_refs, cross_cutting, "
            " tradeoffs, impacts, created_at) "
            "VALUES (?, ?, 2, ?, 'T2', 'Desc2', '[]', 0, 'TO', 'Imp', ?)",
            (new_version_id, decision_id, round_id, NOW),
        )
        new_val = conn.execute(
            "SELECT repository_ids FROM tech_decision_versions WHERE id = ?", (new_version_id,)
        ).fetchone()[0]
        assert json.loads(new_val) == []

    command.downgrade(cfg, "0050")

    assert "repository_ids" not in _columns(db, "tech_decision_versions")
