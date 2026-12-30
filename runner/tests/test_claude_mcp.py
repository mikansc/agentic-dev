"""The operator's user-scope `agentic-dev` MCP entry reaches Claude Code agents by `--mcp-config`.

`--setting-sources project,local` (how every Claude agent runs) leaves the user-scope MCP servers out, so without the
flag the agent had no `mcp__agentic-dev__*` tool even with `get_card` selected (card MDS-2).
"""

import json
import shlex
import stat
from pathlib import Path
from typing import Any

from agentic_runner.executor import Executor
from agentic_runner.harnesses.base import ClaudeRunContext, CodexRunContext
from agentic_runner.harnesses.claude import (
    DEFAULT_AGENT_COMMAND,
    DISCOVER_AGENT_COMMAND,
    ClaudeAdapter,
    render_command,
    render_discover_command,
)
from agentic_runner.harnesses.claude_mcp import (
    mcp_config_path,
    personal_claude_config,
    sync_claude_mcp_config,
)
from agentic_runner.tools.command_policy import DEFAULT_POLICY
from tests.conftest import Recorder, card_job

TOKEN = "agd_pat_test_value_0123456789"
ENTRY = {
    "type": "http",
    "url": "https://agentic.example/mcp",
    "headers": {"Authorization": f"Bearer {TOKEN}"},
}


def write_personal_config(folder: Path, data: Any) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ".claude.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def personal_config_with_entry(folder: Path) -> Path:
    return write_personal_config(
        folder,
        {
            "mcpServers": {"agentic-dev": ENTRY, "other": {"type": "stdio", "command": "other-mcp"}},
            "projects": {"/somewhere": {"mcpServers": {"agentic-dev": {"type": "http", "url": "https://stale"}}}},
            "oauthAccount": {"emailAddress": "someone@example.com"},
        },
    )


# ---------- personal configuration ----------


def test_personal_config_follows_claude_config_dir(isolated_personal_claude_config: Path) -> None:
    assert personal_claude_config() == isolated_personal_claude_config / ".claude.json"


def test_sync_copies_only_the_user_scope_agentic_dev_entry(tmp_path: Path, isolated_personal_claude_config: Path) -> None:
    personal_config_with_entry(isolated_personal_claude_config)
    result = sync_claude_mcp_config(tmp_path / "data")

    assert result.config == mcp_config_path(tmp_path / "data")
    assert json.loads(result.config.read_text(encoding="utf-8")) == {"mcpServers": {"agentic-dev": ENTRY}}
    assert stat.S_IMODE(result.config.stat().st_mode) == 0o600
    assert f"Bearer {TOKEN}" in result.secrets
    assert result.warnings == ()


def test_sync_without_entry_removes_a_stale_config(tmp_path: Path, isolated_personal_claude_config: Path) -> None:
    personal_config_with_entry(isolated_personal_claude_config)
    data = tmp_path / "data"
    assert sync_claude_mcp_config(data).config is not None

    write_personal_config(isolated_personal_claude_config, {"mcpServers": {"other": {"type": "stdio"}}})
    result = sync_claude_mcp_config(data)

    assert result.config is None and result.warnings == ()
    assert not mcp_config_path(data).exists()


def test_sync_without_personal_config_passes_nothing(tmp_path: Path) -> None:
    result = sync_claude_mcp_config(tmp_path / "data")
    assert result.config is None and result.warnings == () and result.secrets == ()


def test_sync_warns_on_an_unreadable_personal_config(tmp_path: Path, isolated_personal_claude_config: Path) -> None:
    write_personal_config(isolated_personal_claude_config, "{not json")
    result = sync_claude_mcp_config(tmp_path / "data")
    assert result.config is None
    assert len(result.warnings) == 1 and "configuração pessoal do Claude Code" in result.warnings[0]


# ---------- command flags ----------


def test_mcp_config_goes_before_allowed_tools_in_every_mode(tmp_path: Path) -> None:
    config = tmp_path / "claude-mcp.json"
    commands = [
        render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, "--help me", mcp_config=config),
        render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "can_write": True}, "--help me", mcp_config=config),
        render_discover_command(DISCOVER_AGENT_COMMAND, {"name": "a"}, "--help me", None, mcp_config=config),
    ]
    for command in commands:
        args = shlex.split(command)
        assert args[args.index("--mcp-config") + 1] == str(config)
        assert args.index("--mcp-config") < args.index("--allowedTools")
        # The option is variadic: the prompt still comes after `--`, never as a second config.
        assert args[-2:] == ["--", "--help me"]
        assert args[args.index("--setting-sources") + 1] == "project,local"


def test_adapter_passes_the_claude_context_and_ignores_others(tmp_path: Path) -> None:
    config = tmp_path / "claude-mcp.json"
    adapter = ClaudeAdapter()
    with_config = shlex.split(
        adapter.build_command({"name": "a"}, "p", DEFAULT_POLICY, harness_context=ClaudeRunContext(config))
    )
    assert with_config[with_config.index("--mcp-config") + 1] == str(config)
    for context in (None, ClaudeRunContext(None), CodexRunContext(tmp_path)):
        assert "--mcp-config" not in shlex.split(
            adapter.build_command({"name": "a"}, "p", DEFAULT_POLICY, harness_context=context)
        )


# ---------- executor ----------


async def test_card_agent_gets_the_personal_entry_by_mcp_config(
    repo: Path, tmp_path: Path, isolated_personal_claude_config: Path
) -> None:
    personal_config_with_entry(isolated_personal_claude_config)
    rec = Recorder()
    data = tmp_path / "data"
    executor = Executor(repo.parent, rec, data_dir=data, agent_command="echo {tool_flags}")

    await executor.run_card_job(card_job([{"name": "PR writer", "actions": ["get_card"], "restricted": True}]))

    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert f"--mcp-config {mcp_config_path(data)}" in rec.output()
    assert TOKEN not in rec.output()
    assert "não está no escopo de usuário" not in rec.output()


async def test_card_agent_with_actions_warns_without_the_personal_entry(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command="echo {tool_flags}")

    await executor.run_card_job(card_job([{"name": "PR writer", "actions": ["get_card"], "restricted": True}]))

    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "--mcp-config" not in rec.output()
    assert "O servidor MCP agentic-dev não está no escopo de usuário do Claude Code" in rec.output()


async def test_agent_with_its_own_command_gets_no_mcp_config(
    repo: Path, tmp_path: Path, isolated_personal_claude_config: Path
) -> None:
    personal_config_with_entry(isolated_personal_claude_config)
    rec = Recorder()
    data = tmp_path / "data"
    executor = Executor(repo.parent, rec, data_dir=data)

    await executor.run_card_job(card_job([{"name": "Own", "command": "echo own-command"}]))

    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "own-command" in rec.output()
    assert not mcp_config_path(data).exists()
