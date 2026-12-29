"""`codex_home.sync_codex_home`: the Runner's own CODEX_HOME (epic 0a700664, D4, D6)."""

import tomllib
from pathlib import Path

import pytest

from agentic_runner.harnesses import codex_home
from agentic_runner.harnesses.codex_home import (
    MIN_CODEX_VERSION,
    parse_version,
    render_config,
    render_rules,
    sync_codex_home,
)

PERSONAL = """
developer_instructions = "personal"
sandbox_mode = "danger-full-access"
[mcp_servers.other]
command = "x"
[mcp_servers.agentic-dev]
command = "uvx"
args = ["a", "b"]
startup_timeout_sec = 20
enabled = true
[mcp_servers.agentic-dev.env]
TOKEN = 'quote"d \\ value'
"""


def supported(monkeypatch: pytest.MonkeyPatch, version: tuple[int, int, int] | None = MIN_CODEX_VERSION) -> None:
    async def fake(binary: str = "codex", env: object = None) -> tuple[int, int, int] | None:
        return version

    monkeypatch.setattr(codex_home, "codex_version", fake)


def source(tmp_path: Path, config: str | None) -> Path:
    home = tmp_path / "personal"
    home.mkdir(parents=True)
    (home / "auth.json").write_text("SECRET-AUTH")
    if config is not None:
        (home / "config.toml").write_text(config)
    return home


async def test_only_the_platform_server_is_copied_and_values_survive_the_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    result = await sync_codex_home(tmp_path / "run", source_home=source(tmp_path, PERSONAL))

    config = tomllib.loads((result.home / "config.toml").read_text())
    assert config == {
        "mcp_servers": {
            "agentic-dev": {
                "command": "uvx",
                "args": ["a", "b"],
                "startup_timeout_sec": 20,
                "enabled": True,
                "env": {"TOKEN": 'quote"d \\ value'},
            }
        }
    }
    assert result.mcp_included and not result.warnings
    assert 'quote"d \\ value' in result.secrets


async def test_auth_json_is_a_link_to_the_original_and_never_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    src = source(tmp_path, PERSONAL)
    result = await sync_codex_home(tmp_path / "run", source_home=src)
    again = await sync_codex_home(tmp_path / "run", source_home=src)

    link = result.home / "auth.json"
    assert link.is_symlink() and link.resolve() == (src / "auth.json").resolve()
    assert again.home == result.home
    assert str(src / "auth.json") in result.secrets
    assert "SECRET-AUTH" not in "".join(p.read_text() for p in result.home.rglob("*") if p.is_file() and not p.is_symlink())


async def test_auth_json_symlink_includes_both_absolute_and_resolved_paths_in_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    real_src = source(tmp_path, None)
    alias_src = tmp_path / "personal-alias"
    alias_src.symlink_to(real_src)

    result = await sync_codex_home(tmp_path / "run", source_home=alias_src)

    assert str(alias_src / "auth.json") in result.secrets
    assert str((real_src / "auth.json").resolve()) in result.secrets


async def test_a_missing_entry_or_file_leaves_an_empty_config_and_no_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    for index, config in enumerate((None, 'model = "x"\n[mcp_servers.other]\ncommand = "x"\n')):
        result = await sync_codex_home(tmp_path / f"run{index}", source_home=source(tmp_path / f"s{index}", config))
        assert not result.mcp_included and not result.warnings
        assert (result.home / "config.toml").read_text() == ""


async def test_an_invalid_personal_config_fails_closed_with_a_warning_that_leaks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    result = await sync_codex_home(tmp_path / "run", source_home=source(tmp_path, 'token = "leaky" = ['))
    assert not result.mcp_included
    assert len(result.warnings) == 1 and "leaky" not in result.warnings[0]


async def test_an_old_codex_leaves_the_server_out_and_warns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    supported(monkeypatch, (0, 77, 0))
    result = await sync_codex_home(tmp_path / "run", source_home=source(tmp_path, PERSONAL), write_deny=("git push",))
    assert not result.mcp_included and not result.rules_supported
    assert (result.home / "config.toml").read_text() == ""
    assert not (result.home / "rules" / "agentic-dev.rules").exists()
    assert "sem as ações da plataforma" in result.warnings[0]
    assert "0.78.0" in result.warnings[0]


async def test_rules_forbid_each_prefix_with_its_rtk_form_and_go_away_with_the_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    src = source(tmp_path, None)
    result = await sync_codex_home(tmp_path / "run", source_home=src, write_deny=("git push --force", "rm"))
    rules = (result.home / "rules" / "agentic-dev.rules").read_text()
    assert result.rules_supported
    assert 'pattern=["git", "push", "--force"], decision="forbidden"' in rules
    assert 'pattern=["rtk", "rm"], decision="forbidden"' in rules

    await sync_codex_home(tmp_path / "run", source_home=src)
    assert not (result.home / "rules" / "agentic-dev.rules").exists()


async def test_invalid_write_deny_prefix_emits_a_warning_and_keeps_valid_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    supported(monkeypatch)
    src = source(tmp_path, None)
    result = await sync_codex_home(tmp_path / "run", source_home=src, write_deny=('git "unterminated', "rm"))

    rules = (result.home / "rules" / "agentic-dev.rules").read_text()
    assert 'pattern=["rm"], decision="forbidden"' in rules
    assert 'pattern=["rtk", "rm"], decision="forbidden"' in rules
    assert len(result.warnings) == 1
    assert 'git "unterminated' in result.warnings[0]


def test_helpers() -> None:
    assert parse_version("codex-cli 0.80.1") == (0, 80, 1) and parse_version("nope") is None
    assert 'decision="forbidden"' in render_rules(["a b"])
    assert render_config({"command": "x", "disabled_tools": ["y"]}) == '[mcp_servers.agentic-dev]\ncommand = "x"\n'


async def test_toml_date_time_values_survive_the_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, date, datetime, time

    supported(monkeypatch)
    config = (
        "[mcp_servers.agentic-dev]\n"
        'command = "uvx"\n'
        "updated_at = 2026-04-10T12:30:00Z\n"
        "review_date = 2026-04-10\n"
        "window_start = 09:15:00\n"
    )
    result = await sync_codex_home(tmp_path / "run", source_home=source(tmp_path, config))

    assert result.mcp_included and not result.warnings
    parsed = tomllib.loads((result.home / "config.toml").read_text())
    assert parsed["mcp_servers"]["agentic-dev"] == {
        "command": "uvx",
        "updated_at": datetime(2026, 4, 10, 12, 30, 0, tzinfo=UTC),
        "review_date": date(2026, 4, 10),
        "window_start": time(9, 15, 0),
    }
