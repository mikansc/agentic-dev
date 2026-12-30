"""Shared protocols and helpers for CLI harness adapters."""

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from agentic_runner.tools.agent_output import (
    MAX_ERROR_DETAIL_CHARS,
    MAX_ERROR_DETAILS,
    MAX_STDERR_CHARS,
    REDACTED,
    StderrBuffer,
    record_error_details,
    redact_text,
)
from agentic_runner.tools.command_policy import CommandPolicy

# Canonical order of the effort levels the CLI harnesses accept, mirrored from the backend registry (D1/D10).
CLI_EFFORT_LEVELS: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")

# Largest prompt (UTF-8 bytes) passed as a command-line argument and in `AGENTIC_PROMPT`. Linux caps each argument
# and environment string at 128 KiB (MAX_ARG_STRLEN) and macOS caps argv + env at 1 MiB (ARG_MAX), so a larger
# prompt (e.g. a Discover turn with a big `idea_context`) would make the exec fail with E2BIG: it goes on stdin.
PROMPT_ARG_MAX_BYTES = 100_000


@dataclass(frozen=True)
class CodexRunContext:
    """What the executor prepared for one Codex run (epic 0a700664, D4, D6): the Runner's `CODEX_HOME` and the
    `agentic-dev` tools to disable by `-c`. `disabled_tools` is None when the MCP server is not in that home."""

    home: Path
    disabled_tools: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ClaudeRunContext:
    """What the executor prepared for one Claude Code run: the private file holding the operator's `agentic-dev`
    MCP entry, passed by `--mcp-config`, since `--setting-sources project,local` leaves the user scope out. None
    when the personal configuration has no such entry."""

    mcp_config: Path | None = None


HarnessRunContext = CodexRunContext | ClaudeRunContext


@runtime_checkable
class OutputParser(Protocol):
    """Minimal stdout parser interface consumed by `Executor`."""

    mode: str | None
    skills_called: list[str]
    is_error: bool
    permission_denials: list[dict[str, Any]]
    session_id: str | None
    has_result: bool
    error_subtype: str | None
    error_details: list[str]

    @property
    def output(self) -> str: ...

    @property
    def usage(self) -> dict[str, Any] | None: ...

    @property
    def error_text(self) -> str | None: ...

    @property
    def stderr_text(self) -> str: ...

    def set_secrets(self, secrets: Sequence[str]) -> None: ...

    def feed(self, line: str, secrets: Sequence[str] = ()) -> str | None: ...

    def feed_stderr(self, line: str, secrets: Sequence[str] = ()) -> None: ...


@runtime_checkable
class HarnessAdapter(Protocol):
    """Contract implemented by each CLI harness adapter (e.g., `claude`, `agy`)."""

    id: str
    binary: str
    allowed_env_keys: tuple[str, ...]
    secret_env_keys: tuple[str, ...]
    effort_levels: tuple[str, ...]
    # Whether the prompt always reaches the CLI on stdin (`codex exec -`), not only when too large for argv.
    prompt_on_stdin: bool

    def is_available(self) -> bool: ...

    def build_command(
        self,
        step: dict[str, Any],
        prompt: str,
        policy: CommandPolicy,
        *,
        session_id: str | None = None,
        force_read_only: bool = False,
        discover: bool = False,
        command_override: str | None = None,
        system_prompt_file: Path | None = None,
        writable_dirs: Sequence[Path] = (),
        harness_context: HarnessRunContext | None = None,
    ) -> str: ...

    def supports_resume(
        self,
        step: dict[str, Any],
        *,
        command_override: str | None = None,
    ) -> bool: ...

    def create_parser(
        self,
        cwd: Path,
        *,
        model: str | None = None,
    ) -> OutputParser: ...

    def is_session_not_found(
        self,
        stderr: str,
        parser: OutputParser | None,
        requested_session_id: str | None,
    ) -> bool: ...


def filter_agent_env(step: Mapping[str, Any], allowed_keys: tuple[str, ...]) -> dict[str, str]:
    """Return `step['agent_env']` restricted to `allowed_keys` with non-empty values."""
    raw = step.get("agent_env") or {}
    if not isinstance(raw, Mapping):
        return {}
    return {key: str(raw[key]) for key in allowed_keys if raw.get(key)}


def validate_model_identifier(model: str | None) -> str | None:
    """Validate that a model identifier cannot be parsed as a CLI flag."""
    if not model:
        return None
    if model.startswith("-"):
        raise ValueError(f"Invalid model identifier {model!r}: it must not start with '-'")
    return model


def validate_effort(effort: str | None, levels: Sequence[str]) -> str | None:
    """Validate an effort level against the harness' accepted levels. A leading `-` would be read as
    another option by the CLI, so it is refused even if it somehow matched a level."""
    if not effort:
        return None
    if effort.startswith("-"):
        raise ValueError(f"Invalid effort {effort!r}: it must not start with '-'")
    if effort not in levels:
        supported = ", ".join(levels)
        raise ValueError(f"Unsupported effort {effort!r} (supported: {supported})")
    return effort


def prompt_via_stdin(prompt: str) -> bool:
    """Whether `prompt` is too large for argv/env and must reach the agent on stdin."""
    return len(prompt.encode()) > PROMPT_ARG_MAX_BYTES


def binary_available(binary: str) -> bool:
    """Return whether `binary` resolves on `PATH`."""
    return shutil.which(binary) is not None


__all__ = [
    "CLI_EFFORT_LEVELS",
    "ClaudeRunContext",
    "CodexRunContext",
    "HarnessAdapter",
    "HarnessRunContext",
    "MAX_ERROR_DETAILS",
    "MAX_ERROR_DETAIL_CHARS",
    "MAX_STDERR_CHARS",
    "OutputParser",
    "PROMPT_ARG_MAX_BYTES",
    "REDACTED",
    "StderrBuffer",
    "binary_available",
    "filter_agent_env",
    "prompt_via_stdin",
    "record_error_details",
    "redact_text",
    "validate_effort",
    "validate_model_identifier",
]
