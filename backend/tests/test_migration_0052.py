"""0052 moves the feature PR to `epic_repositories` and gives prepared or preparing epics their row (D11, D12)."""

import sqlite3
import uuid
from pathlib import Path
from typing import Any

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-21 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _epic(conn: sqlite3.Connection, project_id: str, status: str, **values: Any) -> str:
    epic_id = _id()
    fields = {
        "id": epic_id,
        "project_id": project_id,
        "title": "E",
        "objective": "",
        "prd": "",
        "status": status,
        "technical_revision": 2,
        "created_at": NOW,
        "updated_at": NOW,
        **values,
    }
    conn.execute(
        f"INSERT INTO epics ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})", tuple(fields.values())
    )
    return epic_id


def _link(conn: sqlite3.Connection, project_id: str, slug: str, position: int, unlinked: bool = False) -> str:
    link_id = _id()
    conn.execute(
        "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, position, "
        "unlinked_at, created_at, updated_at) VALUES (?, ?, ?, ?, 'main', 'docs/adr', ?, ?, ?, ?)",
        (link_id, project_id, f"https://github.com/{slug}", slug, position, NOW if unlinked else None, NOW, NOW),
    )
    return link_id


def test_upgrade_and_downgrade_0052(tmp_path: Path) -> None:
    db = tmp_path / "m0052.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0051")

    project_id, job_id = _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, 'P', ?, ?)", (project_id, NOW, NOW))
        _link(conn, project_id, "acme/old", 0, unlinked=True)
        legacy = _link(conn, project_id, "acme/demo", 1)
        _link(conn, project_id, "acme/web", 2)
        executing = _epic(
            conn,
            project_id,
            "executing",
            feature_branch="epic/abc-x",
            feature_pr_url="https://github.com/acme/demo/pull/7",
            feature_pr_state="open",
            approved_revision=2,
        )
        updating = _epic(
            conn, project_id, "preparing", feature_branch="epic/abc-y", job_action="update_adrs", job_id=job_id,
            approved_revision=3, feature_pr_url="https://github.com/acme/demo/pull/8", feature_pr_state="open",
        )
        failed = _epic(conn, project_id, "prepare_failed", job_action="prepare", prepare_error="git push recusado")
        queued = _epic(conn, project_id, "preparing", job_action="prepare", job_queued_at=NOW)
        generating = _epic(
            conn, project_id, "prepare_failed", feature_branch="epic/abc-z", job_action="generate_cards",
            approved_revision=1, prepare_error="Resposta do gerador de cards inválida",
        )
        planning = _epic(conn, project_id, "planning")
        conn.commit()

    command.upgrade(cfg, "0052")

    assert {"feature_pr_url", "feature_pr_state"}.isdisjoint(_columns(db, "epics"))
    assert "job_repository_id" in _columns(db, "epics")
    with sqlite3.connect(db) as conn:
        rows = {
            row[0]: row[1:]
            for row in conn.execute(
                "SELECT epic_id, repository_id, position, prepare_status, prepare_action, prepare_error, "
                "prepared_revision, feature_pr_url, feature_pr_state, attempts, failures FROM epic_repositories"
            )
        }
        jobs = dict(conn.execute("SELECT id, job_repository_id FROM epics").fetchall())

    # Every row points at the legacy link: the first active one, not the unlinked link at position 0.
    assert {row[0] for row in rows.values()} == {legacy}
    assert rows[executing][1:] == (1, "done", "prepare", None, 2, "https://github.com/acme/demo/pull/7", "open", 1, 0)
    assert rows[updating][2:] == ("running", "update_adrs", None, 3, "https://github.com/acme/demo/pull/8", "open", 1, 0)
    assert rows[failed][2:] == ("failed", "prepare", "git push recusado", None, None, None, 1, 1)
    assert rows[queued][2:] == ("pending", "prepare", None, None, None, None, 0, 0)
    # The branch exists and the generation failed: the repository is done; the retry repeats the generation.
    assert rows[generating][2:6] == ("done", "prepare", None, 1)
    assert planning not in rows
    assert (jobs[updating], jobs[failed], jobs[queued]) == (legacy, legacy, legacy)
    assert (jobs[executing], jobs[generating], jobs[planning]) == (None, None, None)

    command.downgrade(cfg, "0051")

    assert "job_repository_id" not in _columns(db, "epics")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'epic_repositories'").fetchone() is None
        prs = {row[0]: row[1:] for row in conn.execute("SELECT id, feature_pr_url, feature_pr_state FROM epics")}
    assert prs[executing] == ("https://github.com/acme/demo/pull/7", "open")
    assert prs[updating] == ("https://github.com/acme/demo/pull/8", "open")
    assert prs[failed] == (None, None)
