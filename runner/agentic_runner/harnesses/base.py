"""Shared protocols and helpers for CLI harness adapters."""

import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from agentic_runner.tools.command_policy import CommandPolicy


@runtime_checkable
class OutputParser(Protocol):
    """Minimal stdout parser interface consumed by `Executor`."""

    mode: str | None
    skills_called: list[str]
    is_error: bool
    permission_denials: list[dict[str, Any]]
    session_id: str | None
    has_result: bool

    @property
    def output(self) -> str: ...

    @property
    def usage(self) -> dict[str, Any] | None: ...

    @property
    def error_text(self) -> str | None: ...

    def feed(self, line: str) -> str | None: ...


@runtime_checkable
class HarnessAdapter(Protocol):
    """Contract implemented by each CLI harness adapter (e.g., `claude`, `agy`)."""

    id: str
    binary: str
    allowed_env_keys: tuple[str, ...]
    secret_env_keys: tuple[str, ...]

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


def binary_available(binary: str) -> bool:
    """Return whether `binary` resolves on `PATH`."""
    return shutil.which(binary) is not None
