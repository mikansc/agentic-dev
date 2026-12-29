"""The Runner's own `CODEX_HOME` (epic 0a700664, D4, D6).

Codex reads its settings from `$CODEX_HOME` (default `~/.codex`): instructions, profiles, other MCP servers,
`approval_policy`, `sandbox_mode`, rules, model. To keep an operator's personal preferences from changing how a
platform agent behaves, every Codex run gets `<runner_home>/codex-home` instead. On each run it is synced to hold
only:

- `auth.json`: a symlink to the original one, so the platform never reads, copies or stores the login;
- `config.toml`: a single `[mcp_servers.agentic-dev]` section copied from the personal configuration;
- `rules/agentic-dev.rules`: `forbidden` rules of the operator's command policy for agents with write access.

Per-run settings go through `-c`, never in the file, so concurrent runs do not contend for it. Sessions live in
`codex-home/sessions`, which Codex creates and the sync leaves alone.
"""

import asyncio
import contextlib
import json
import logging
import os
import re
import shlex
import tempfile
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any

from agentic_runner.tools.command_policy import with_rtk

logger = logging.getLogger(__name__)

MCP_SERVER = "agentic-dev"
CODEX_HOME_DIRNAME = "codex-home"
RULES_FILE = Path("rules") / "agentic-dev.rules"
# First Codex release that honors all features emitted here (decision D14):
# - `mcp_servers.*.disabled_tools`: PR openai/codex#5367 (merged 2025-10-20)
# - `rules/*.rules` path/extension: PR openai/codex#7888 (first in rust-v0.72.0)
# - `prefix_rule(..., justification=...)`: PR openai/codex#8751 (first in rust-v0.78.0)
# An older release would load the MCP server without the blocks or reject `justification=`.
MIN_CODEX_VERSION: tuple[int, int, int] = (0, 78, 0)
VERSION_TIMEOUT_SECONDS = 15.0
# Shortest secret value worth redacting from logs: shorter ones would mangle unrelated text.
MIN_SECRET_CHARS = 4

NO_RULES_MESSAGE = (
    "A versão instalada do Codex não suporta regras de execução, necessárias para aplicar a política de comandos "
    f"do operador a agentes com escrita. Atualize o Codex para a versão {'.'.join(map(str, MIN_CODEX_VERSION))} "
    "ou superior."
)

_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class CodexHomeResult:
    """Outcome of one sync: where the home is and what it holds."""

    home: Path
    # Whether `[mcp_servers.agentic-dev]` is in the `config.toml`; only then is `disabled_tools` passed by `-c`.
    mcp_included: bool
    rules_supported: bool
    # Operator-facing notices for the run log (never carrying a secret).
    warnings: tuple[str, ...] = ()
    # Values to redact from logs: the `auth.json` path and the MCP entry's `env` / header values.
    secrets: tuple[str, ...] = ()


def codex_home_path(runner_home: Path) -> Path:
    return runner_home / CODEX_HOME_DIRNAME


def personal_codex_home() -> Path:
    """The operator's own Codex home: `$CODEX_HOME`, else `~/.codex`."""
    configured = os.environ.get("CODEX_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".codex"


def parse_version(text: str) -> tuple[int, int, int] | None:
    """`codex-cli 0.78.0` → `(0, 78, 0)`; None when no version is in the text."""
    match = _VERSION_RE.search(text)
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def version_supported(version: tuple[int, int, int] | None) -> bool:
    return version is not None and version >= MIN_CODEX_VERSION


async def codex_version(binary: str = "codex", env: Mapping[str, str] | None = None) -> tuple[int, int, int] | None:
    """The installed Codex version from `codex --version`; None when it cannot be told."""
    try:
        process = await asyncio.create_subprocess_exec(
            binary,
            "--version",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=dict(env) if env is not None else None,
        )
    except OSError:
        return None
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), VERSION_TIMEOUT_SECONDS)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return None
    return parse_version(stdout.decode(errors="replace"))


class PersonalConfigError(Exception):
    """The personal `config.toml` exists but could not be read."""


def read_mcp_entry(source_home: Path) -> dict[str, Any] | None:
    """The `[mcp_servers.agentic-dev]` table of the personal config; None when there is no file or no entry.

    Raises `PersonalConfigError` when the file is there but unreadable or invalid (fail closed: no actions)."""
    path = source_home / "config.toml"
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise PersonalConfigError(type(exc).__name__) from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise PersonalConfigError(type(exc).__name__) from exc
    servers = data.get("mcp_servers")
    entry = servers.get(MCP_SERVER) if isinstance(servers, dict) else None
    return dict(entry) if isinstance(entry, dict) else None


# ---------- TOML writing (tomllib only reads) ----------


def _key(name: str) -> str:
    return name if _BARE_KEY_RE.match(name) else json.dumps(name)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, Mapping):
        return "{ " + ", ".join(f"{_key(str(k))} = {_value(v)}" for k, v in value.items()) + " }"
    if isinstance(value, Sequence):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    raise TypeError(f"unsupported TOML value: {type(value).__name__}")


def render_config(entry: Mapping[str, Any]) -> str:
    """A `config.toml` holding only the MCP server `entry`. `disabled_tools` is dropped: the run sets it by `-c`."""
    lines = [f"[mcp_servers.{_key(MCP_SERVER)}]"]
    lines.extend(f"{_key(str(k))} = {_value(v)}" for k, v in entry.items() if k != "disabled_tools")
    return "\n".join(lines) + "\n"


def entry_secrets(entry: Mapping[str, Any]) -> list[str]:
    """The `env` values and header values of the entry, which may hold credentials."""
    found: list[str] = []
    for key in ("env", "http_headers", "env_http_headers"):
        table = entry.get(key)
        if isinstance(table, Mapping):
            found.extend(v for v in table.values() if isinstance(v, str))
    return [v for v in found if len(v) >= MIN_SECRET_CHARS]


# ---------- rules ----------


def build_rules(prefixes: Iterable[str]) -> tuple[str, tuple[str, ...]]:
    """Codex `prefix_rule(...)` lines forbidding each command prefix, with its `rtk` form (as `agy.py` does).

    Returns `(content, skipped)` where `skipped` lists prefixes that `shlex.split` could not parse."""
    lines = ["# Generated by the Agentic Dev Runner on every run: do not edit."]
    skipped: list[str] = []
    for raw in prefixes:
        try:
            tokens = shlex.split(raw)
        except ValueError:
            skipped.append(raw)
            continue
        if not tokens:
            continue
        for prefix in with_rtk((raw,)):
            form_tokens = shlex.split(prefix)
            lines.append(
                f'prefix_rule(pattern={json.dumps(form_tokens)}, decision="forbidden", '
                f'justification="Comando proibido pela política do operador.")'
            )
    return "\n".join(lines) + "\n", tuple(skipped)


def render_rules(prefixes: Iterable[str]) -> str:
    """Codex `prefix_rule(...)` lines forbidding each command prefix, with its `rtk` form (as `agy.py` does)."""
    content, _ = build_rules(prefixes)
    return content


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _link_auth(home: Path, source_home: Path) -> Path:
    """`home/auth.json` → the original `auth.json`, replaced atomically. The link target is never read."""
    target = (source_home / "auth.json").absolute()
    link = home / "auth.json"
    if link.is_symlink() and os.readlink(link) == str(target):
        return target
    temp = home / f".auth.json.{os.getpid()}.tmp"
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    os.replace(temp, link)
    return target


async def sync_codex_home(
    runner_home: Path,
    *,
    write_deny: Sequence[str] = (),
    source_home: Path | None = None,
    binary: str = "codex",
) -> CodexHomeResult:
    """Bring `<runner_home>/codex-home` to the state described in the module docstring. Callers serialize it."""
    source = source_home or personal_codex_home()
    home = codex_home_path(runner_home)
    home.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)
    warnings: list[str] = []
    secrets: list[str] = []

    auth = _link_auth(home, source)
    secrets.append(str(auth))
    resolved_auth = str(auth.resolve())
    if resolved_auth != str(auth):
        secrets.append(resolved_auth)

    entry: dict[str, Any] | None = None
    try:
        entry = read_mcp_entry(source)
    except PersonalConfigError as exc:
        warnings.append(
            f"Não foi possível ler a configuração pessoal do Codex ({exc}): o agente roda sem as ações da plataforma."
        )
    if entry is not None:
        secrets.extend(entry_secrets(entry))

    version = await codex_version(binary) if (entry is not None or write_deny) else None
    supported = version_supported(version)

    included = False
    if entry is not None and supported:
        _write_atomic(home / "config.toml", render_config(entry))
        included = True
    else:
        _write_atomic(home / "config.toml", "")
        if entry is not None:
            minimum = ".".join(map(str, MIN_CODEX_VERSION))
            warnings.append(
                f"O Codex instalado não suporta bloquear ações do MCP (requer {minimum} ou superior): "
                "o agente roda sem as ações da plataforma."
            )
    rules_path = home / RULES_FILE
    if write_deny and supported:
        rules_content, skipped_rules = build_rules(write_deny)
        _write_atomic(rules_path, rules_content)
        for prefix in skipped_rules:
            warnings.append(
                f"Não foi possível aplicar a regra de comando inválida do operador ({prefix!r}): prefixo ignorado."
            )
    else:
        rules_path.unlink(missing_ok=True)
    return CodexHomeResult(
        home=home,
        mcp_included=included,
        rules_supported=supported,
        warnings=tuple(warnings),
        secrets=tuple(secrets),
    )
