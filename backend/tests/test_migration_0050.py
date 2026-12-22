"""0050 keys clone_requests and runner_repo_stats by repository_id and adds batch_id (D12)."""

import importlib.util
import sqlite3
import uuid
from pathlib import Path
from types import SimpleNamespace

import sqlalchemy as sa
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-12-20 00:00:00"
MIGRATION_PATH = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0050_clones_by_repository.py"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(db: Path, table: str) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_upgrade_and_downgrade_0050(tmp_path: Path) -> None:
    db = tmp_path / "m0050.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0049")

    project_id, runner_id, clone_req_id, owner_id, token_id = _id(), _id(), _id(), _id(), _id()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, 'P', ?, ?)", (project_id, NOW, NOW))
        conn.execute(
            "INSERT INTO project_repositories (id, project_id, repo_url, repo_slug, default_branch, adr_dir, position, created_at, updated_at) "
            "VALUES (?, ?, 'https://github.com/acme/demo', 'acme/demo', 'main', 'docs/adr', 0, ?, ?)",
            (project_id, project_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO runners (id, owner_id, token_id, name, online, max_parallel, system_info, created_at, updated_at) "
            "VALUES (?, ?, ?, 'r1', 1, 2, '{}', ?, ?)",
            (runner_id, owner_id, token_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO clone_requests (id, project_id, runner_id, status, attempt, created_at, updated_at) "
            "VALUES (?, ?, ?, 'pending', 1, ?, ?)",
            (clone_req_id, project_id, runner_id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO runner_repo_stats (runner_id, project_id, size_bytes) VALUES (?, ?, 12345)",
            (runner_id, project_id),
        )
        conn.commit()

    command.upgrade(cfg, "0050")

    assert {"repository_id", "batch_id"} <= _columns(db, "clone_requests")
    stat_cols = _columns(db, "runner_repo_stats")
    assert "repository_id" in stat_cols and "project_id" not in stat_cols
    with sqlite3.connect(db) as conn:
        req = conn.execute("SELECT repository_id, batch_id FROM clone_requests WHERE id = ?", (clone_req_id,)).fetchone()
        assert req == (project_id, None)
        stat = conn.execute("SELECT repository_id, size_bytes FROM runner_repo_stats WHERE runner_id = ?", (runner_id,)).fetchone()
        assert stat == (project_id, 12345)

    command.downgrade(cfg, "0049")

    assert "repository_id" not in _columns(db, "clone_requests")
    assert "project_id" in _columns(db, "runner_repo_stats")
    with sqlite3.connect(db) as conn:
        stat = conn.execute("SELECT project_id, size_bytes FROM runner_repo_stats WHERE runner_id = ?", (runner_id,)).fetchone()
        assert stat == (project_id, 12345)


def test_0050_temp_tables_avoid_pk_collision_on_postgresql() -> None:
    """PostgreSQL scopes PK index names to the schema, so temp tables must not reuse pk_runner_repo_stats."""
    spec = importlib.util.spec_from_file_location("migration_0050", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    events: list[tuple[str, object]] = []

    class _Batch:
        def __enter__(self) -> "_Batch":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def __getattr__(self, _name: str):
            return lambda *args, **kwargs: None

    class _Bind:
        dialect = SimpleNamespace(name="postgresql")

        def execute(self, *_args: object, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: []))

    fake_op = SimpleNamespace(
        get_bind=lambda: _Bind(),
        batch_alter_table=lambda _table: _Batch(),
        f=lambda name: name,
        drop_index=lambda *args, **kwargs: None,
        create_index=lambda *args, **kwargs: None,
        create_table=lambda table_name, *items: events.append(
            (
                "create_table",
                (
                    table_name,
                    [item.name for item in items if isinstance(item, sa.PrimaryKeyConstraint)],
                ),
            )
        ),
        drop_table=lambda table_name: events.append(("drop_table", table_name)),
        rename_table=lambda old, new: events.append(("rename_table", (old, new))),
        execute=lambda sql: events.append(("execute", str(sql))),
    )
    module.op = fake_op

    module.upgrade()
    assert events == [
        ("create_table", ("runner_repo_stats_new", ["pk_runner_repo_stats_new"])),
        ("drop_table", "runner_repo_stats"),
        ("rename_table", ("runner_repo_stats_new", "runner_repo_stats")),
        (
            "execute",
            "ALTER TABLE runner_repo_stats RENAME CONSTRAINT pk_runner_repo_stats_new TO pk_runner_repo_stats",
        ),
    ]

    events.clear()
    module.downgrade()
    assert events == [
        ("create_table", ("runner_repo_stats_old", ["pk_runner_repo_stats_old"])),
        ("drop_table", "runner_repo_stats"),
        ("rename_table", ("runner_repo_stats_old", "runner_repo_stats")),
        (
            "execute",
            "ALTER TABLE runner_repo_stats RENAME CONSTRAINT pk_runner_repo_stats_old TO pk_runner_repo_stats",
        ),
    ]
