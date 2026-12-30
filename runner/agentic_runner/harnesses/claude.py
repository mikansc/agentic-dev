"""Claude Code CLI harness adapter and command rendering helpers."""

import json
import re
import shlex
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agentic_runner.harnesses.base import (
    CLI_EFFORT_LEVELS,
    ClaudeRunContext,
    HarnessRunContext,
    OutputParser,
    binary_available,
    prompt_via_stdin,
    validate_effort,
    validate_model_identifier,
)
from agentic_runner.harnesses.blocked_actions import BLOCKED_ACTIONS
from agentic_runner.tools.agent_output import AgentOutputParser
from agentic_runner.tools.command_policy import DEFAULT_POLICY, CommandPolicy
from agentic_runner.tools.skills import SKILL_NAME_RE

# `--` ends option parsing: --disallowedTools is variadic and would otherwise swallow the prompt.
# `{system_prompt_flags}` carries the fixed part of a card prompt as the system prompt (epic 1cc2aba3, D10) and is
# empty otherwise; a template without it gets the whole prompt in `{prompt}`.
SYSTEM_PROMPT_PLACEHOLDER = "{system_prompt_flags}"
DEFAULT_AGENT_COMMAND = (
    "claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} "
    "{system_prompt_flags} -- {prompt}"
)
# Discover turns: read-only flags plus the discover MCP tools (an agent must not drive its own idea), and
# `--resume <session>` in {session_flags} when the idea already has a Claude Code session.
DISCOVER_AGENT_COMMAND = (
    "claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} -- {prompt}"
)

# Every agent may call the Agentic Dev MCP server (e.g. `create_card` from a review), since `claude -p` has
# nobody to approve the call. Irreversible tools stay denied: the server asks for user confirmation first.
AGENTIC_MCP_ALLOWED = "mcp__agentic-dev"
AGENTIC_MCP_SERVER = "mcp__agentic-dev"
# Jobs that are not card jobs (discover, epic, card generation) keep denying only the irreversible three (D6).
LEGACY_MCP_DENIED = [
    "mcp__agentic-dev__delete_card",
    "mcp__agentic-dev__delete_agent",
    "mcp__agentic-dev__archive_epic",
]
# Card jobs always deny the fixed blocks (D2, D5): `BLOCKED_ACTIONS` as the Agentic Dev server's tools...
AGENTIC_MCP_DENIED = [f"{AGENTIC_MCP_SERVER}__{op}" for op in BLOCKED_ACTIONS]
# ... and under any server name, in case the user registered the MCP server under another one (D16).
ANY_SERVER_MCP_DENIED = [f"mcp__*__{op}" for op in BLOCKED_ACTIONS]
_OPERATION_RE = re.compile(r"^[a-z][a-z0-9_]*$")
DISCOVER_MCP_DENIED = ["mcp__agentic-dev__*idea*"]

# Error of `--resume` with a session the CLI no longer has (other machine, cleaned up, ...).
SESSION_NOT_FOUND = "No conversation found"

CLAUDE_ALLOWED_ENV_KEYS: tuple[str, ...] = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")
CLAUDE_SECRET_ENV_KEYS: tuple[str, ...] = ("ANTHROPIC_AUTH_TOKEN",)

ClaudeOutputParser = AgentOutputParser


def card_mcp_denied(step: dict[str, Any]) -> list[str]:
    """What a card job step denies of the Agentic Dev server (epic 1cc2aba3, D5, D16): the fixed blocks always;
    plus, in a restricted step, every operation the backend left out of the agent's selection, and the whole
    server when the selection is empty."""
    denied = [*ANY_SERVER_MCP_DENIED, *AGENTIC_MCP_DENIED]
    if step.get("restricted"):
        for op in step.get("denied_actions") or []:
            entry = f"{AGENTIC_MCP_SERVER}__{op}"
            if isinstance(op, str) and _OPERATION_RE.match(op) and entry not in denied:
                denied.append(entry)
        if not step.get("actions"):
            denied.append(f"{AGENTIC_MCP_SERVER}__*")
    return denied


def mcp_denied_for(step: dict[str, Any]) -> list[str]:
    """The MCP denials of a step: the card job's (`card_job`, set by the executor) or the legacy three."""
    return card_mcp_denied(step) if step.get("card_job") else list(LEGACY_MCP_DENIED)


def skill_rule_applies(step: dict[str, Any]) -> bool:
    """Whether the step's skills are a rule of the CLI (D7): a restricted card step with the rule the executor
    discovered (`skill_rule`) and no command of its own."""
    return bool(
        step.get("card_job") and step.get("restricted") and not step.get("command")
        and isinstance(step.get("skill_rule"), dict)
    )


def skill_flags(step: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The CLI flags and the `--disallowedTools` entries of a step's skill rule (D7, D10, D15): no listed skill
    turns slash commands off; else every discovered skill that is not listed is `off` in `skillOverrides`, the
    bundled ones are disabled, and `Skill(<name>)` is denied too, in case `off` leaves it in the listing."""
    if not skill_rule_applies(step):
        return [], []
    rule = step["skill_rule"]
    if rule.get("disable_all"):
        return ["--disable-slash-commands"], []
    names = [n for n in rule.get("disabled") or [] if isinstance(n, str) and SKILL_NAME_RE.match(n)]
    settings = {"skillOverrides": {n: "off" for n in names}, "disableBundledSkills": True}
    return ["--settings", json.dumps(settings, separators=(",", ":"))], [f"Skill({n})" for n in names]


def mcp_config_flags(mcp_config: Path | None) -> list[str]:
    """`--mcp-config <file>` with the operator's `agentic-dev` entry, empty without one. `--setting-sources
    project,local` leaves the user-scope MCP servers out, so the server only reaches the agent this way. The option
    is variadic: it goes before `--allowedTools`, never right before the prompt."""
    return ["--mcp-config", str(mcp_config)] if mcp_config is not None else []


def read_only_tool_flags(
    policy: CommandPolicy = DEFAULT_POLICY,
    extra_denied: Sequence[str] = (),
    mcp_denied: Sequence[str] = LEGACY_MCP_DENIED,
    skills: Sequence[str] = (),
    skill_denied: Sequence[str] = (),
    mcp_config: Path | None = None,
) -> str:
    """Flags of agents without write access: the policy's read commands, edit tools and the commands with
    effects outside the worktree denied (the guard still reverts anything else in the repository). User
    settings are skipped as for agents with write access: user hooks and `~/.claude` must not leak in."""
    return shlex.join(
        [
            "--setting-sources",
            "project,local",
            *skills,
            *mcp_config_flags(mcp_config),
            "--allowedTools",
            AGENTIC_MCP_ALLOWED,
            *policy.read_only_allowed(),
            "--disallowedTools",
            "Edit,Write,NotebookEdit",
            *mcp_denied,
            *policy.read_only_denied(),
            *extra_denied,
            *skill_denied,
        ]
    )


READ_ONLY_TOOL_FLAGS = read_only_tool_flags()


def write_tool_flags(
    policy: CommandPolicy = DEFAULT_POLICY,
    mcp_denied: Sequence[str] = LEGACY_MCP_DENIED,
    skills: Sequence[str] = (),
    skill_denied: Sequence[str] = (),
    mcp_config: Path | None = None,
) -> str:
    """Flags of agents with write access: `claude -p` has nobody to approve prompts, so edits inside the
    repository are auto-accepted and every shell command is allowed, except the permissions file's
    `[write] deny`. User settings are skipped because user hooks may rewrite commands (`git` -> `rtk git`)."""
    return shlex.join(
        [
            "--setting-sources",
            "project,local",
            "--permission-mode",
            "acceptEdits",
            *skills,
            *mcp_config_flags(mcp_config),
            "--allowedTools",
            "Bash",
            AGENTIC_MCP_ALLOWED,
            "--disallowedTools",
            *mcp_denied,
            *policy.write_denied(),
            *skill_denied,
        ]
    )


WRITE_TOOL_FLAGS = write_tool_flags()
DISCOVER_TOOL_FLAGS = read_only_tool_flags(DEFAULT_POLICY, DISCOVER_MCP_DENIED)


def model_flags(model: str | None, effort: str | None = None) -> str:
    """`--model <id>` and `--effort <level>` for an agent, empty without them. A leading `-` would be read
    as another option by the CLI, so it is refused (D12)."""
    validated_model = validate_model_identifier(model)
    validated_effort = validate_effort(effort, CLI_EFFORT_LEVELS)
    flags: list[str] = []
    if validated_model:
        flags.extend(["--model", validated_model])
    if validated_effort:
        flags.extend(["--effort", validated_effort])
    return shlex.join(flags)


def prompt_argument(prompt: str) -> str:
    """The quoted prompt for `{prompt}`, or nothing when it is too large for argv: `claude -p` without a
    prompt argument reads it from stdin, where the executor writes it (`prompt_via_stdin`)."""
    return "" if prompt_via_stdin(prompt) else shlex.quote(prompt)


def system_prompt_flags(path: Path) -> str:
    """The flags that put the file's text in the system prompt, after the CLI's own sections: the sections that
    vary per machine and run (cwd, date, git status) move to the first user message, so the system prompt stays
    equal between runs and the cache reuses it."""
    return shlex.join(["--append-system-prompt-file", str(path), "--exclude-dynamic-system-prompt-sections"])


def render_discover_command(
    template: str,
    step: dict[str, Any],
    prompt: str,
    session_id: str | None,
    policy: CommandPolicy = DEFAULT_POLICY,
    *,
    mcp_config: Path | None = None,
) -> str:
    """Format a Claude discover command template for a single turn."""
    if step.get("command"):
        return str(step["command"])
    return template.format(
        prompt=prompt_argument(prompt),
        model=shlex.quote(step.get("model") or ""),
        model_flags=model_flags(step.get("model"), step.get("effort")),
        name=shlex.quote(step["name"]),
        tool_flags=read_only_tool_flags(policy, DISCOVER_MCP_DENIED, mcp_config=mcp_config),
        session_flags=shlex.join(["--resume", session_id]) if session_id else "",
        system_prompt_flags="",
    )


def render_command(
    template: str,
    step: dict[str, Any],
    prompt: str,
    policy: CommandPolicy = DEFAULT_POLICY,
    *,
    session_id: str | None = None,
    force_read_only: bool = False,
    system_prompt_file: Path | None = None,
    mcp_config: Path | None = None,
) -> str:
    """Format a Claude step command template for read-only or write execution. With `system_prompt_file` the
    template's `{system_prompt_flags}` loads it as the system prompt (the caller sends only the variable part
    as `prompt`); without it the placeholder is empty."""
    if step.get("command"):
        return str(step["command"])
    if session_id and "{session_flags}" not in template:
        raise ValueError("Agent command template does not include {session_flags}")
    can_write = bool(step.get("can_write")) and not force_read_only
    skills, skill_denied = skill_flags(step)
    return template.format(
        prompt=prompt_argument(prompt),
        model=shlex.quote(step.get("model") or ""),
        model_flags=model_flags(step.get("model"), step.get("effort")),
        name=shlex.quote(step["name"]),
        tool_flags=(
            write_tool_flags(policy, mcp_denied_for(step), skills, skill_denied, mcp_config=mcp_config)
            if can_write
            else read_only_tool_flags(
                policy, mcp_denied=mcp_denied_for(step), skills=skills, skill_denied=skill_denied, mcp_config=mcp_config
            )
        ),
        session_flags=shlex.join(["--resume", session_id]) if session_id else "",
        system_prompt_flags=system_prompt_flags(system_prompt_file) if system_prompt_file else "",
    )


class ClaudeAdapter:
    """Harness adapter for the `claude` CLI."""

    id: str = "claude"
    binary: str = "claude"
    allowed_env_keys: tuple[str, ...] = CLAUDE_ALLOWED_ENV_KEYS
    secret_env_keys: tuple[str, ...] = CLAUDE_SECRET_ENV_KEYS
    effort_levels: tuple[str, ...] = CLI_EFFORT_LEVELS
    prompt_on_stdin: bool = False

    def is_available(self) -> bool:
        """Return whether the `claude` CLI is available on `PATH`."""
        return binary_available(self.binary)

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
    ) -> str:
        """Build the `claude` CLI command string for a step or discover turn."""
        mcp_config = harness_context.mcp_config if isinstance(harness_context, ClaudeRunContext) else None
        if discover:
            template = command_override or DISCOVER_AGENT_COMMAND
            return render_discover_command(template, step, prompt, session_id, policy, mcp_config=mcp_config)
        template = command_override or DEFAULT_AGENT_COMMAND
        return render_command(
            template,
            step,
            prompt,
            policy,
            session_id=session_id,
            force_read_only=force_read_only,
            system_prompt_file=system_prompt_file,
            mcp_config=mcp_config,
        )

    def supports_resume(
        self,
        step: dict[str, Any],
        *,
        command_override: str | None = None,
    ) -> bool:
        """Return whether the rendered command supports `--resume <session_id>`."""
        if step.get("command"):
            return False
        template = command_override or DEFAULT_AGENT_COMMAND
        return "{session_flags}" in template

    def create_parser(
        self,
        cwd: Path,
        *,
        model: str | None = None,
    ) -> OutputParser:
        """Create a stream-json output parser for Claude Code output."""
        return AgentOutputParser(cwd)

    def is_session_not_found(
        self,
        stderr: str,
        parser: OutputParser | None,
        requested_session_id: str | None,
    ) -> bool:
        """Return whether Claude reported that the requested `--resume` session does not exist."""
        if not requested_session_id:
            return False
        error_text = (parser.error_text or "") if parser is not None else ""
        return SESSION_NOT_FOUND in stderr or SESSION_NOT_FOUND in error_text
