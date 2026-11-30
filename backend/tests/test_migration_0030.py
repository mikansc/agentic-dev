"""0030 adds multi-provider profile fields, model instructor_mode, global structured-output fallback and discover turn audit (feature 034)."""

import sqlite3
import uuid
from pathlib import Path

from alembic import command

from tests.test_migration_0002_data import alembic_config

NOW = "2026-11-28 10:00:00"
CUSTOM_BASE_URL = "https://custom.anthropic.example/v1"


def _id() -> str:
    return uuid.uuid4().hex


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, tuple[int, str | None]]:
    """column_name -> (notnull, dflt_value)"""
    return {row[1]: (row[3], row[4]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _seed_0029(conn: sqlite3.Connection) -> dict[str, str]:
    ids = {name: _id() for name in ("profile", "model", "project", "idea", "turn", "job")}
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        "INSERT INTO provider_profiles (id, name, base_url, token_encrypted) VALUES (?, 'Custom Anthropic', ?, 'enc-tok')",
        (ids["profile"], CUSTOM_BASE_URL),
    )
    conn.execute(
        "INSERT INTO model_catalog (id, title, identifier, harness) VALUES (?, 'Sonnet', 'claude-sonnet', 'claude')",
        (ids["model"],),
    )
    conn.execute(
        "INSERT INTO app_settings (id, instance_name, new_project_auto_advance) VALUES (1, 'Agentic', '{}') "
        "ON CONFLICT(id) DO UPDATE SET instance_name = excluded.instance_name"
    )
    conn.execute(
        "INSERT INTO projects (id, name, repo_url, default_branch) VALUES (?, 'P', 'https://github.com/a/b', 'main')",
        (ids["project"],),
    )
    conn.execute(
        "INSERT INTO discover_ideas (id, project_id, kind, title, initial_text, status) "
        "VALUES (?, ?, 'product', 'Idea', 'Initial text', 'refining')",
        (ids["idea"], ids["project"]),
    )
    conn.execute(
        "INSERT INTO discover_turns (id, idea_id, job_id, kind, status, agent_snapshot, session_reset, started_at) "
        "VALUES (?, ?, ?, 'initial', 'succeeded', '{}', 0, ?)",
        (ids["turn"], ids["idea"], ids["job"], NOW),
    )
    conn.commit()
    return ids


def test_upgrade_0030_and_downgrade_0029_preserve_data_and_backfill_null_base_url(tmp_path: Path) -> None:
    db = tmp_path / "m.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "0029")
    with sqlite3.connect(db) as conn:
        ids = _seed_0029(conn)

    command.upgrade(cfg, "0030")
    gemini_profile = _id()
    fallback_model = _id()
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")

        # 1. Pre-existing provider_profiles row keeps base_url and gets provider == 'anthropic'.
        assert conn.execute(
            "SELECT base_url, provider FROM provider_profiles WHERE id = ?",
            (ids["profile"],),
        ).fetchone() == (CUSTOM_BASE_URL, "anthropic")

        # 2. A new provider_profiles row can be inserted with base_url = NULL and provider = 'gemini'.
        profile_cols = _columns(conn, "provider_profiles")
        assert profile_cols["base_url"][0] == 0
        assert profile_cols["provider"][0] == 1
        conn.execute(
            "INSERT INTO provider_profiles (id, name, provider, base_url, token_encrypted) "
            "VALUES (?, 'Gemini Cloud', 'gemini', NULL, 'enc-gemini')",
            (gemini_profile,),
        )
        assert conn.execute(
            "SELECT base_url, provider FROM provider_profiles WHERE id = ?",
            (gemini_profile,),
        ).fetchone() == (None, "gemini")

        # 3. Pre-existing model_catalog row gets instructor_mode == 'auto'.
        model_cols = _columns(conn, "model_catalog")
        assert model_cols["instructor_mode"][0] == 1
        assert conn.execute(
            "SELECT instructor_mode FROM model_catalog WHERE id = ?",
            (ids["model"],),
        ).fetchone() == ("auto",)

        # 4. app_settings gets structured_output_model_id == None, and ON DELETE SET NULL clears it.
        assert conn.execute(
            "SELECT structured_output_model_id FROM app_settings WHERE id = 1"
        ).fetchone() == (None,)
        conn.execute(
            "INSERT INTO model_catalog (id, title, identifier, harness) "
            "VALUES (?, 'Gemini Flash', 'gemini/gemini-2.5-flash', 'litellm')",
            (fallback_model,),
        )
        conn.execute(
            "UPDATE app_settings SET structured_output_model_id = ? WHERE id = 1",
            (fallback_model,),
        )
        assert conn.execute(
            "SELECT structured_output_model_id FROM app_settings WHERE id = 1"
        ).fetchone() == (fallback_model,)
        conn.execute("DELETE FROM model_catalog WHERE id = ?", (fallback_model,))
        assert conn.execute(
            "SELECT structured_output_model_id FROM app_settings WHERE id = 1"
        ).fetchone() == (None,)

        # 5. Pre-existing discover_turns row gets falsy envelope_normalized (0 / False).
        turn_cols = _columns(conn, "discover_turns")
        assert turn_cols["envelope_normalized"][0] == 1
        (envelope_normalized,) = conn.execute(
            "SELECT envelope_normalized FROM discover_turns WHERE id = ?",
            (ids["turn"],),
        ).fetchone()
        assert not envelope_normalized

        conn.commit()

    # 6. Downgrade back to 0029 succeeds with base_url IS NULL row (backfilled cleanly) and drops added columns.
    command.downgrade(cfg, "0029")
    with sqlite3.connect(db) as conn:
        profile_cols = _columns(conn, "provider_profiles")
        assert "provider" not in profile_cols
        assert profile_cols["base_url"][0] == 1
        assert conn.execute(
            "SELECT base_url FROM provider_profiles WHERE id = ?",
            (ids["profile"],),
        ).fetchone() == (CUSTOM_BASE_URL,)
        assert conn.execute(
            "SELECT base_url FROM provider_profiles WHERE id = ?",
            (gemini_profile,),
        ).fetchone() == ("https://api.anthropic.com",)

        assert "instructor_mode" not in _columns(conn, "model_catalog")
        assert "structured_output_model_id" not in _columns(conn, "app_settings")
        assert "envelope_normalized" not in _columns(conn, "discover_turns")

    command.upgrade(cfg, "0030")
