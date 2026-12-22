"""0049 creates project_repositories and moves the legacy project repository fields into one link."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-20 00:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_migrates_each_project_into_one_link_with_the_same_uuid(tmp_path: Path) -> None:
    db = tmp_path / "m0049.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0048")

    first, second = _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, description, repo_url, default_branch, worktree_setup_command, adr_dir, "
            "created_at, updated_at) VALUES (?, 'Um', 'Desc', 'git@github.com:Acme/Demo.git', 'trunk', 'uv sync', "
            "'docs/decisions', ?, ?)",
            (first, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch, adr_dir, created_at, updated_at) "
            "VALUES (?, 'Dois', 'https://github.com/acme/other', 'main', 'docs/adr', ?, ?)",
            (second, NOW, NOW),
        )
        conn.commit()

    assert {"repo_url", "default_branch", "worktree_setup_command", "adr_dir"} <= _columns(db, "projects")

    command.upgrade(cfg, "0049")

    assert "project_repositories" in {
        row[0] for row in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert not ({"repo_url", "default_branch", "worktree_setup_command", "adr_dir"} & _columns(db, "projects"))
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "SELECT id, project_id, repo_url, repo_slug, alias, default_branch, worktree_setup_command, adr_dir, "
            "position, unlinked_at, unlinked_by_id, created_at, updated_at FROM project_repositories ORDER BY project_id"
        ).fetchall()
    by_project = {row[1]: row for row in rows}
    assert set(by_project) == {first, second}
    assert by_project[first][0] == first  # same UUID as the project
    assert by_project[first][2:9] == (
        "git@github.com:Acme/Demo.git",
        "acme/demo",
        None,
        "trunk",
        "uv sync",
        "docs/decisions",
        0,
    )
    assert by_project[first][9:] == (None, None, NOW, NOW)
    assert by_project[second][0] == second and by_project[second][3] == "acme/other"


def test_unique_repository_and_active_alias_constraints(tmp_path: Path) -> None:
    db = tmp_path / "m0049_unique.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0049")
    project, first, second, alias_user = _id(), _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, alias, default_branch, adr_dir, "
            "position, created_at, updated_at) VALUES (?, ?, 'https://github.com/a/b', 'a/b', 'App', 'main', 'docs/adr', 0, ?, ?)",
            (first, project, NOW, NOW),
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, alias, default_branch, adr_dir, "
                "position, created_at, updated_at) VALUES (?, ?, 'https://github.com/a/c', 'a/c', 'app', 'main', 'docs/adr', 1, ?, ?)",
                (second, project, NOW, NOW),
            )
        conn.rollback()
        # Same repository again is unique per project.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, alias, default_branch, adr_dir, "
                "position, created_at, updated_at) VALUES (?, ?, 'https://github.com/A/B', 'a/b', 'Other', 'main', 'docs/adr', 1, ?, ?)",
                (second, project, NOW, NOW),
            )
        conn.rollback()
        # Once unlinked, the alias is free; reactivation preserves the row.
        conn.execute(
            "UPDATE project_repositories SET unlinked_at = ?, unlinked_by_id = ? WHERE id = ?",
            (NOW, alias_user, first),
        )
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, alias, default_branch, adr_dir, "
            "position, created_at, updated_at) VALUES (?, ?, 'https://github.com/a/c', 'a/c', 'app', 'main', 'docs/adr', 1, ?, ?)",
            (second, project, NOW, NOW),
        )
        conn.commit()


def test_downgrade_restores_only_the_first_link(tmp_path: Path) -> None:
    db = tmp_path / "m0049_down.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0048")
    project = _id()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, repo_url, default_branch, worktree_setup_command, adr_dir, created_at, updated_at) "
            "VALUES (?, 'P', 'https://github.com/a/primeiro', 'main', NULL, 'docs/adr', ?, ?)",
            (project, NOW, NOW),
        )
        conn.commit()
    command.upgrade(cfg, "0049")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, worktree_setup_command, "
            "adr_dir, position, created_at, updated_at) VALUES (?, ?, 'https://github.com/a/segundo', 'a/segundo', 'dev', 'npm ci', "
            "'adr', 1, ?, ?)",
            (_id(), project, NOW, NOW),
        )
        conn.commit()

    command.downgrade(cfg, "0048")

    assert "project_repositories" not in {
        row[0] for row in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT repo_url, default_branch, worktree_setup_command, adr_dir FROM projects WHERE id = ?", (project,)
        ).fetchone()
    assert row == ("https://github.com/a/primeiro", "main", None, "docs/adr")


def test_downgrade_prefers_active_link_over_unlinked_first_position(tmp_path: Path) -> None:
    db = tmp_path / "m0049_down_active.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0049")
    project = _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (?, 'P')", (project,))
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, "
            "adr_dir, position, unlinked_at, created_at, updated_at) "
            "VALUES (?, ?, 'https://github.com/a/desvinculado', 'a/desvinculado', 'legacy', 'docs/adr', 0, ?, ?, ?)",
            (_id(), project, NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, "
            "worktree_setup_command, adr_dir, position, unlinked_at, created_at, updated_at) "
            "VALUES (?, ?, 'https://github.com/a/ativo', 'a/ativo', 'main', 'uv sync', 'adr', 1, NULL, ?, ?)",
            (_id(), project, NOW, NOW),
        )
        conn.commit()

    command.downgrade(cfg, "0048")

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT repo_url, default_branch, worktree_setup_command, adr_dir FROM projects WHERE id = ?", (project,)
        ).fetchone()
    assert row == ("https://github.com/a/ativo", "main", "uv sync", "adr")
