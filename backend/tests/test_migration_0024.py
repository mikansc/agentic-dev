"""0024 brings the schema of the provider profiles epic and goes back without losing existing data (perfis de provedor, D13)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-11-01 10:00:00"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, tuple[int, str | None]]:
    return {row[1]: (row[3], row[4]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _seed(conn: sqlite3.Connection) -> tuple[str, str]:
    """A model and a usage record (with a model share) as they exist before 0024."""
    model, project, usage = _id(), _id(), _id()
    conn.execute(
        "INSERT INTO model_catalog (id, title, identifier, harness) VALUES (?, 'Sonnet', 'claude-sonnet', 'claude')",
        (model,),
    )
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (project,),
    )
    conn.execute(
        "INSERT INTO usage_records (id, project_id, source, agent_name, run_status, occurred_at, state, input_tokens, "
        "output_tokens, cache_read_tokens, cache_write_tokens, created_at, updated_at) "
        "VALUES (?, ?, 'card', 'A', 'success', ?, 'none', 0, 0, 0, 0, ?, ?)",
        (usage, project, NOW, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO usage_record_models (id, usage_record_id, model, input_tokens, output_tokens, "
        "cache_read_tokens, cache_write_tokens) VALUES (?, ?, 'claude-sonnet', 1, 1, 0, 0)",
        (_id(), usage),
    )
    conn.commit()
    return model, usage


def test_upgrade_keeps_data_and_downgrade_restores_the_previous_schema(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0023")
    with sqlite3.connect(db) as conn:
        model, usage = _seed(conn)

    command.upgrade(cfg, "0024")
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT provider_profile_id, input_price_per_mtok, output_price_per_mtok FROM model_catalog WHERE id = ?",
            (model,),
        ).fetchone() == (None, None, None)
        assert conn.execute("SELECT cost_source FROM usage_records WHERE id = ?", (usage,)).fetchone() == ("cli",)
        assert conn.execute("SELECT cost_source FROM usage_record_models").fetchone() == ("cli",)
        assert conn.execute("SELECT count(*) FROM provider_profiles").fetchone() == (0,)
        for table in ("usage_records", "usage_record_models"):
            notnull, default = _columns(conn, table)["cost_source"]
            assert notnull == 1 and default is not None and "cli" in default
        # The batch rebuild of usage_records keeps its indexes and checks.
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'usage_records'").fetchone()[0]
        assert "ck_usage_records_run_xor_turn" in schema and "ck_usage_records_cost_only_when_complete" in schema
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(usage_records)")}
        assert "ix_usage_records_project_id_epic_id" in indexes
        assert "REFERENCES provider_profiles (id) ON DELETE RESTRICT" in conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'model_catalog'"
        ).fetchone()[0]

    command.downgrade(cfg, "0023")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "provider_profiles" not in tables
        assert {"provider_profile_id", "input_price_per_mtok", "output_price_per_mtok"}.isdisjoint(
            _columns(conn, "model_catalog")
        )
        assert "cost_source" not in _columns(conn, "usage_records")
        assert "cost_source" not in _columns(conn, "usage_record_models")
        assert conn.execute("SELECT identifier FROM model_catalog WHERE id = ?", (model,)).fetchone() == ("claude-sonnet",)
        assert conn.execute("SELECT count(*) FROM usage_records").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM usage_record_models").fetchone() == (1,)

    command.upgrade(cfg, "0024")  # and up again


def test_a_profile_in_use_cannot_be_deleted(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    command.upgrade(alembic_config(db), "0024")
    profile = _id()
    conn = sqlite3.connect(db, isolation_level=None)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("INSERT INTO provider_profiles (id, name, base_url, token_encrypted) VALUES (?, 'P', 'https://x.io', 't')", (profile,))
    conn.execute(
        "INSERT INTO model_catalog (id, title, identifier, harness, provider_profile_id) VALUES (?, 'M', 'm', 'claude', ?)",
        (_id(), profile),
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM provider_profiles WHERE id = ?", (profile,))
    conn.close()
