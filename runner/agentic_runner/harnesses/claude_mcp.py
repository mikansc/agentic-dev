"""The `agentic-dev` MCP server of Claude Code runs, passed by `--mcp-config`.

Claude Code agents run with `--setting-sources project,local`, so the operator's hooks, permissions and plugins never
reach them. The CLI also leaves out the MCP servers of the user scope then, which is where the README registers
`agentic-dev` (`claude mcp add ... -s user`): the agent ran without any `mcp__agentic-dev__*` tool. On each run the
Runner copies that one entry of the personal configuration (`~/.claude.json`, or `$CLAUDE_CONFIG_DIR/.claude.json`)
to a private file of its home and hands it to the CLI, as `codex_home.py` does for Codex. Nothing else of the
personal configuration is read.
"""

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MCP_SERVER = "agentic-dev"
MCP_CONFIG_FILENAME = "claude-mcp.json"
# Shortest secret value worth redacting from logs: shorter ones would mangle unrelated text.
MIN_SECRET_CHARS = 4


@dataclass(frozen=True)
class ClaudeMcpResult:
    """Outcome of one sync: the file to pass by `--mcp-config`, if any, and what the run log must know."""

    # None when the personal configuration has no usable `agentic-dev` entry: the run goes without the flag.
    config: Path | None
    # Operator-facing notices for the run log (never carrying a secret).
    warnings: tuple[str, ...] = ()
    # Values to redact from logs: the entry's header and `env` values.
    secrets: tuple[str, ...] = ()


class PersonalConfigError(Exception):
    """The personal configuration exists but could not be read."""


def personal_claude_config() -> Path:
    """The operator's own Claude Code configuration: `$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`."""
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    base = Path(configured).expanduser() if configured else Path.home()
    return base / ".claude.json"


def mcp_config_path(runner_home: Path) -> Path:
    return runner_home / MCP_CONFIG_FILENAME


def read_mcp_entry(source: Path) -> dict[str, Any] | None:
    """The user-scope `mcpServers["agentic-dev"]` of the personal configuration; None without the file or the entry.

    Raises `PersonalConfigError` when the file is there but unreadable or not a JSON object."""
    try:
        raw = source.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise PersonalConfigError(type(exc).__name__) from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PersonalConfigError(type(exc).__name__) from exc
    if not isinstance(data, dict):
        raise PersonalConfigError("not a JSON object")
    servers = data.get("mcpServers")
    entry = servers.get(MCP_SERVER) if isinstance(servers, dict) else None
    return dict(entry) if isinstance(entry, dict) else None


def entry_secrets(entry: Mapping[str, Any]) -> list[str]:
    """The header and `env` values of the entry, which may hold credentials (`Authorization: Bearer agd_pat_...`)."""
    found: list[str] = []
    for key in ("headers", "env"):
        table = entry.get(key)
        if isinstance(table, Mapping):
            found.extend(v for v in table.values() if isinstance(v, str))
    return [v for v in found if len(v) >= MIN_SECRET_CHARS]


def render_config(entry: Mapping[str, Any]) -> str:
    """An MCP config holding only the `agentic-dev` server."""
    return json.dumps({"mcpServers": {MCP_SERVER: dict(entry)}}, ensure_ascii=False, indent=2) + "\n"


def _write_private(path: Path, content: str) -> None:
    """Write `content` to `path` atomically, readable only by the operator: it may carry the token."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def sync_claude_mcp_config(runner_home: Path, *, source: Path | None = None) -> ClaudeMcpResult:
    """Bring `<runner_home>/claude-mcp.json` to the personal `agentic-dev` entry, or remove it without one.

    A rewrite is atomic, so concurrent runs always read a whole file."""
    path = mcp_config_path(runner_home)
    try:
        entry = read_mcp_entry(source or personal_claude_config())
    except PersonalConfigError as exc:
        path.unlink(missing_ok=True)
        warning = (
            f"Não foi possível ler a configuração pessoal do Claude Code ({exc}): "
            "o agente roda sem as ações da plataforma."
        )
        return ClaudeMcpResult(None, warnings=(warning,))
    if entry is None:
        path.unlink(missing_ok=True)
        return ClaudeMcpResult(None)
    _write_private(path, render_config(entry))
    return ClaudeMcpResult(path, secrets=tuple(entry_secrets(entry)))
