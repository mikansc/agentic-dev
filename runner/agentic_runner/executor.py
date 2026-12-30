"""Runs dispatched jobs locally and reports progress through `emit` (sent over the WebSocket).

- JOB_DISPATCH  -> in the card's worktree (on its branch): column actions, then the column's steps in order.
- EPIC_DISPATCH -> an action on an epic's feature branch, in the epic's worktree (feature 029): `prepare`
  (branch, ADRs, draft PR), `update_adrs` and `generate_cards` (the card generation agent).
- DISCOVER_DISPATCH -> one turn of an idea's refinement chat, read-only, in the project's planning workspace
  (one worktree per repository, epic 1e9a218d, D4), resuming the idea's Claude Code session (research R3/R4).

Each step runs one catalog agent and reports AGENT_RUN_STARTED / AGENT_RUN_FINISHED with its
final answer, the skills it called and any warnings. A step only starts if the previous one
succeeded, and receives the context the cloud composes for it (STEP_CONTEXT, protocol 23).

Agents without `can_write` run under the WorkspaceGuard: whatever they change in the repository
is reverted when they finish. Agents with `can_write` get edits inside the repository and a fixed
list of shell commands auto-approved.

Card and epic jobs run in their own worktrees (`JobWorktrees`, feature 028), never in the project's
clone, and at most `slots.limit` of them at once (the machine's `max_parallel`). Discover turns run in
the project's planning workspace (`PlanningWorkspace`) and take no slot (FR-011).

Protocol v8 (D5, D10): one runner serves every project whose clone is at `<root>/<repo>`. Each job brings
its `project_id` and `repo_url`; the clone is resolved and its `origin` checked before anything else,
and each repository gets its own `JobWorktrees`, created on first use; each project gets one planning
workspace, holding a worktree of every repository its discover turns read.

Once a job reported its end (JOB_FINISHED, EPIC_FINISHED, DISCOVER_FINISHED), its clone is handed to
`on_clone_used`, which measures its size in the background, outside the slots (epic 3a00a718, D13, RNF-04).
"""

import asyncio
import contextlib
import functools
import json
import logging
import os
import re
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner.config import default_home
from agentic_runner.discover_worktree import (
    PlanningWorkspace,
    WorkspaceRepository,
    discover_workspace_path,
    epic_workspace_path,
    safe_folder,
    valid_folder,
    workspaces_root,
)
from agentic_runner.fallback import FallbackTrigger, classify_failure, compose_failure, fallback_label
from agentic_runner.handoff import (
    build_handoff_instruction,
    step_produce,
    HANDOFF_NOTE_TRUNCATED,
    ExtractedHandoff,
    HandoffError,
    RefProblem,
    check_existence,
    describe_problems,
    extract_handoff,
    removed_paths,
)
from agentic_runner.verdict import (
    VERDICT_INSTRUCTION,
    VerdictError,
    extract_verdict,
    find_trailing_secret,
)
from agentic_runner.harnesses.claude import SYSTEM_PROMPT_PLACEHOLDER
from agentic_runner.harnesses.base import (
    ClaudeRunContext,
    CodexRunContext,
    HarnessRunContext,
    HarnessAdapter,
    OutputParser,
    filter_agent_env,
    prompt_via_stdin,
)
from agentic_runner.harnesses.blocked_actions import BLOCKED_ACTIONS, IDEA_ACTIONS, LEGACY_BLOCKED_ACTIONS
from agentic_runner.harnesses.claude_mcp import sync_claude_mcp_config
from agentic_runner.harnesses.codex_home import NO_RULES_MESSAGE, codex_home_path, sync_codex_home
from agentic_runner.harnesses.claude import (
    AGENTIC_MCP_ALLOWED as AGENTIC_MCP_ALLOWED,
    AGENTIC_MCP_DENIED as AGENTIC_MCP_DENIED,
    CLAUDE_ALLOWED_ENV_KEYS as CLAUDE_ALLOWED_ENV_KEYS,
    CLAUDE_SECRET_ENV_KEYS as CLAUDE_SECRET_ENV_KEYS,
    DEFAULT_AGENT_COMMAND as DEFAULT_AGENT_COMMAND,
    DISCOVER_AGENT_COMMAND as DISCOVER_AGENT_COMMAND,
    DISCOVER_MCP_DENIED as DISCOVER_MCP_DENIED,
    DISCOVER_TOOL_FLAGS as DISCOVER_TOOL_FLAGS,
    LEGACY_MCP_DENIED as LEGACY_MCP_DENIED,
    READ_ONLY_TOOL_FLAGS as READ_ONLY_TOOL_FLAGS,
    SESSION_NOT_FOUND as SESSION_NOT_FOUND,
    WRITE_TOOL_FLAGS as WRITE_TOOL_FLAGS,
    model_flags as model_flags,
    skill_rule_applies as skill_rule_applies,
    read_only_tool_flags as read_only_tool_flags,
    render_command as render_command,
    render_discover_command as render_discover_command,
    write_tool_flags as write_tool_flags,
)
from agentic_runner.harnesses.registry import get_adapter
from agentic_runner.ids import (
    canonical_project_id,
    canonical_repository_id,
    project_worktrees_root,
    repository_worktrees_root,
)
from agentic_runner.job_worktrees import FOLDERS, JobWorktrees, WorktreeKind
from agentic_runner.repos import (
    clone_destination,
    is_clone,
    locate_clone,
    normalize_remote,
    repo_name,
    same_path,
)
from agentic_runner.sleep_inhibitor import SleepInhibitor, create_sleep_inhibitor
from agentic_runner.slots import SlotLimiter
from agentic_runner.tools import git, github, workspace_guard
from agentic_runner.tools.agent_output import AgentOutputParser, format_denials, merge_usage, redact_text
from agentic_runner.tools.command_policy import DEFAULT_POLICY, CommandPolicy, requires_write
from agentic_runner.tools.process import run_streaming
from agentic_runner.tools.skills import build_skill_rule, discover_skills

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]
Log = Callable[[str, str], Awaitable[None]]


@dataclass(frozen=True)
class BuiltPrompt:
    """A step's prompt and, for a card, the sizes of its parts (epic f8e061c6, D8); `parts` is None when the prompt has
    none (card generation) or when measuring them failed. A card's prompt comes in its two parts (epic 1cc2aba3, D10)."""

    prompt: "str | CardPrompt"
    parts: dict[str, int] | None = None


# (step, the step's context, the step's warnings) -> prompt; a builder may add warnings.
PromptBuilder = Callable[[dict[str, Any], str | None, list[dict[str, str]]], BuiltPrompt]
# (step, 1st parser, step's warnings, all parsers of the step, secrets of the whole step) -> extra fields of
# AGENT_RUN_FINISHED. The secrets cover both attempts of a step with a fallback (epic f80aaa16, D4).
StepFinisher = Callable[
    [dict[str, Any], OutputParser, list[dict[str, str]], list[OutputParser], Sequence[str]],
    Awaitable[dict[str, Any]],
]

# Re-exported Claude defaults for backwards compatibility with existing callers/tests.
AGENT_ENV_ALLOWED = CLAUDE_ALLOWED_ENV_KEYS
AGENT_TOKEN_KEY = CLAUDE_SECRET_ENV_KEYS[0]
REDACTED = "***"
# The runner home holds the job worktrees too: `--home` / AGENTIC_RUNNER_HOME move both (D7).
DEFAULT_DATA_DIR = default_home()
# The runner's own settings (token included) never reach an agent's environment (D16).
RUNNER_CONFIG_ENV = ("AGENTIC_RUNNER_TOKEN", "AGENTIC_RUNNER_HOME", "AGENTIC_SERVER_URL")
# Agents with write access only get edits inside the worktree auto-approved and `Monitor` is not allowed, so
# anything else is denied (issue #106). Their prompt says so instead of widening the flags (`--add-dir`).
WORKTREE_TMP_DIR = ".agentic-tmp"
WRITE_AGENT_INSTRUCTION = f"""## Workspace rules
Nobody approves permission prompts in this run: whatever falls outside these rules is denied.
- Keep every temporary file, test output and PR body inside the worktree, under `{WORKTREE_TMP_DIR}/` (never commit it),
  e.g. `gh pr create --body-file {WORKTREE_TMP_DIR}/pr_body.md`. Never write to `/tmp` or anywhere outside the worktree.
- Do not read or write files outside the worktree, such as `~/.claude`.
- Do not use `Monitor` and do not wait on background commands: run long commands (e.g. the test suite) in the
  foreground and wait for them to finish."""
# Appended to the fallback's prompt of a write agent (epic f80aaa16, D4, RF-13): the primary's partial work stays.
FALLBACK_CONTINUATION_INSTRUCTION = """## Continuing after a failed attempt
A previous attempt at this step, with another model, was interrupted by a technical failure of the provider or
model. It may have left partial changes in the worktree (edited files, commits, a pushed branch or an open PR).
Before going on, inspect `git status`, `git diff` and `git log` to see what was already done, keep what is
correct and finish the task."""
# Why a fallback did not run when its provider profile could not be decrypted at dispatch (D2).
FALLBACK_PROFILE_UNAVAILABLE = "não executado: o perfil de provedor do modelo de fallback não pôde ser lido."
# Longest wait for the report of a cancelled step or job: a send stuck on a half-open WebSocket must not keep
# the cancelled job, and its slot, alive (AD-160). The report is dropped with a warning past it.
CANCEL_EMIT_TIMEOUT = 10.0
# Longest wait for a card's older jobs to end before its new job goes on: the cancelled report, the agent's
# kill grace and the read-only revert fit in it. Past it the new job proceeds; the worktree lock still keeps
# the two apart.
SUPERSEDE_TIMEOUT = 30.0
# How long a finished step waits for the cloud's STEP_CONTEXT before the job fails (epic 04edd5a0, D5).
STEP_CONTEXT_TIMEOUT = 600.0


@dataclass
class _AttemptParts:
    """Sizes of the prompt parts of the step's attempts: the primary's, and the one whose usage the step reports."""

    primary: dict[str, int] | None = None
    current: dict[str, int] | None = None


class AgentFailed(Exception):
    def __init__(self, message: str, parser: OutputParser | None = None) -> None:
        super().__init__(message)
        self.parser = parser  # set when the agent ran: its answer is still reported


class SessionNotFound(AgentFailed):
    """`--resume` failed because the CLI session does not exist on this machine."""


class RepositoryError(RuntimeError):
    """The job's project has no usable clone under the root (D10); the message tells how to fix it.

    `reason` classifies a clone the platform should forget (v11, D6): `missing`, `invalid_git` or
    `origin_mismatch`. None for a job whose own data is unusable (no project id, invalid URL): the cloud
    keeps serving the project, since the clone itself was not the problem."""

    def __init__(
        self, message: str, *, reason: str | None = None, path: Path | None = None, reported: bool = False
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.path = path
        # The missing clones were already reported one by one (a multi-repository turn, D4).
        self.reported = reported


class EpicJobError(RuntimeError):
    """An epic job this runner cannot carry out."""


class BuiltinActionError(RuntimeError):
    """A built-in action of a card job failed; `code` is JOB_FINISHED.error_code (feature 029)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


async def _ignore_clone_missing(_repository_id: str, _repo_url: str, _reason: str, _path: Path | None) -> None:
    """Default `Executor.on_clone_missing` for tests and embeddings without a client."""


def agent_env(step: dict[str, Any]) -> dict[str, str]:
    """The step's `agent_env` limited to the allowed keys; anything else is ignored."""
    return filter_agent_env(step, AGENT_ENV_ALLOWED)


def redact(text: str, secret: str | None) -> str:
    """Replaces every occurrence of `secret` in `text` with `***`."""
    return text.replace(secret, REDACTED) if secret else text


def _step_secrets(step: Mapping[str, Any], adapter: HarnessAdapter | None) -> list[str]:
    """Collect secret environment values from `step['agent_env']` that must be redacted."""
    raw = step.get("agent_env") or {}
    if not isinstance(raw, Mapping):
        return []
    keys = adapter.secret_env_keys if adapter is not None else CLAUDE_SECRET_ENV_KEYS
    return [str(raw[key]) for key in keys if raw.get(key)]


def redact_secrets(text: str, secrets: Sequence[str]) -> str:
    """Replace every secret value in `secrets` with `***`."""
    for secret in secrets:
        text = redact(text, secret)
    return text


# Primary attempt's redacted tail kept in memory when a step has a fallback (epic f80aaa16, D5).
MAX_FALLBACK_PRIMARY_LOG_BYTES = 256 * 1024


def _slice_tail_utf8(data: bytes, limit: int) -> bytes:
    """Keep at most the last `limit` bytes of UTF-8 `data` without splitting a leading codepoint."""
    if len(data) <= limit:
        return data
    tail = data[-limit:]
    offset = 0
    while offset < len(tail) and (tail[offset] & 0xC0) == 0x80:
        offset += 1
    return tail[offset:]


class _PrimaryLogBuffer:
    """Bounded in-memory tail of the primary attempt's redacted logs (epic f80aaa16, D5).

    Only allocated when the step has a fallback and only sent in `primary_attempt` when the fallback runs.
    `append()` only scrubs literal `agent_env` secrets so variable-length pattern secrets split across
    chunks are never partially redacted (which would leak their suffix). On compaction, completed lines
    are redacted while the trailing incomplete line stays raw unless it alone exceeds `limit`; in that
    case any trailing secret match is deferred intact if it fits, or redacted with its continuation
    dropped across subsequent appends. `snapshot()` redacts the full remaining buffer before tail truncation."""

    def __init__(self, secrets: Sequence[str] = (), limit: int = MAX_FALLBACK_PRIMARY_LOG_BYTES) -> None:
        self._secrets = secrets
        self._limit = limit
        self._slack = min(limit, 64 * 1024)
        self._buf = bytearray()
        self._drop_continuation: re.Pattern[str] | None = None
        self.truncated = False

    def append(self, text: str) -> None:
        if not text:
            return
        if self._drop_continuation is not None:
            match = self._drop_continuation.match(text)
            if match is not None:
                text = text[match.end() :]
            if text:
                self._drop_continuation = None
            else:
                return
        safe = redact_secrets(text, self._secrets)
        self._buf.extend(safe.encode("utf-8", errors="replace"))
        if len(self._buf) > self._limit + self._slack:
            self._compact(final=False)

    def _compact(self, *, final: bool = False) -> None:
        raw = self._buf.decode("utf-8", errors="ignore")
        if final:
            encoded = redact_text(raw, self._secrets).encode("utf-8", errors="replace")
            if len(encoded) > self._limit:
                encoded = _slice_tail_utf8(encoded, self._limit)
                self.truncated = True
            self._buf = bytearray(encoded)
            return

        nl = raw.rfind("\n")
        if nl != -1:
            safe_complete_bytes = redact_text(raw[: nl + 1], self._secrets).encode("utf-8", errors="replace")
            pending = raw[nl + 1 :]
        else:
            safe_complete_bytes = b""
            pending = raw

        pending_bytes = pending.encode("utf-8", errors="replace")
        if len(pending_bytes) <= self._limit:
            encoded = safe_complete_bytes + pending_bytes
        else:
            trailing = find_trailing_secret(pending)
            if trailing is None:
                pending_result_bytes = redact_text(pending, self._secrets).encode("utf-8", errors="replace")
            else:
                start, replacement, cont_re = trailing
                safe_head_bytes = redact_text(pending[:start], self._secrets).encode("utf-8", errors="replace")
                deferred_bytes = pending[start:].encode("utf-8", errors="replace")
                if len(deferred_bytes) <= self._limit:
                    pending_result_bytes = safe_head_bytes + deferred_bytes
                else:
                    pending_result_bytes = safe_head_bytes + replacement.encode("utf-8", errors="replace")
                    self._drop_continuation = cont_re
                    self.truncated = True
            encoded = safe_complete_bytes + pending_result_bytes

        if len(encoded) > self._limit:
            encoded = _slice_tail_utf8(encoded, self._limit)
            self.truncated = True
        self._buf = bytearray(encoded)

    def snapshot(self) -> tuple[str | None, bool]:
        if not self._buf:
            return None, False
        self._compact(final=True)
        text = self._buf.decode("utf-8", errors="ignore")
        return text or None, self.truncated


# LOG_STREAM coalescing (issue #203): one frame per parser chunk flooded the cloud's single receive loop
# (agy emits one ~10-25 char `text_delta` per step update), pushing HEARTBEAT and the final events behind
# hundreds of log frames. Chunks of a job are grouped for at most this long or this many characters.
LOG_FLUSH_INTERVAL = 0.15
LOG_FLUSH_CHARS = 4096


class LogCoalescer:
    """Groups one job's log chunks into few LOG_STREAM frames, preserving order.

    A stream switch flushes the current buffer (a frame carries a single stream) and so do the explicit
    `flush()` calls the job makes before control events (JOB_STARTED, AGENT_RUN_STARTED/FINISHED and the
    final event), so no log stays behind a barrier. The coalesced text is redacted again as a whole: a
    secret split across two chunks would not match either chunk alone.
    """

    flush_interval = LOG_FLUSH_INTERVAL
    max_chars = LOG_FLUSH_CHARS

    def __init__(self, emit: Emit, target: Mapping[str, Any]) -> None:
        self._emit = emit
        self._target = dict(target)
        self._stream: str | None = None
        self._chunks: list[str] = []
        self._size = 0
        self._secrets: tuple[str, ...] = ()
        self._timer: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    def set_secrets(self, secrets: Sequence[str]) -> None:
        """Secrets of the step being run, re-applied to the coalesced text at flush time (D12)."""
        self._secrets = tuple(secrets)

    async def __call__(self, stream: str, chunk: str) -> None:
        await self.log(stream, chunk)

    async def log(self, stream: str, chunk: str) -> None:
        if not chunk:
            return
        async with self._lock:
            if self._stream is not None and stream != self._stream:
                await self._flush_locked()
            if self._stream is None:
                self._stream = stream
            self._chunks.append(chunk)
            self._size += len(chunk)
            if self._size >= self.max_chars:
                await self._flush_locked()
            elif self._timer is None:
                self._timer = asyncio.create_task(self._flush_later())

    async def flush(self) -> None:
        """Sends everything buffered; the job awaits this before every control event."""
        async with self._lock:
            await self._flush_locked()

    async def _flush_later(self) -> None:
        try:
            await asyncio.sleep(self.flush_interval)
            async with self._lock:
                if self._timer is not asyncio.current_task():
                    return  # an explicit flush already ran and replaced the timer
                self._timer = None
                await self._flush_locked()
        except asyncio.CancelledError:
            return

    def _stop_timer(self) -> None:
        timer = self._timer
        self._timer = None
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()

    async def _flush_locked(self) -> None:
        self._stop_timer()
        if not self._chunks:
            return
        assert self._stream is not None
        stream, text = self._stream, "".join(self._chunks)
        self._stream, self._chunks, self._size = None, [], 0
        await self._emit(
            {**self._target, "type": "LOG_STREAM", "stream": stream, "chunk": redact_secrets(text, self._secrets)}
        )


async def flush_log(log: Log) -> None:
    """Flushes a coalescing log before a control event; a plain callable has nothing buffered."""
    if isinstance(log, LogCoalescer):
        await log.flush()


def _missing_binary_message(adapter: HarnessAdapter) -> str:
    return f"Harness '{adapter.id}' não encontrado nesta máquina (executável '{adapter.binary}' ausente no PATH)"


CODEX_LOGIN_MESSAGE = (
    "O Codex desta máquina está sem login ou com o login expirado. Rode `codex login` nesta máquina e tente de novo."
)
FALLBACK_CODEX_NOT_INSTALLED = (
    "não executado: o Codex não está instalado nesta máquina. Instale o Codex e clique em 'Verificar agora'."
)


def _codex_login_failure(
    adapter: HarnessAdapter | None, parser: OutputParser, message: str, secrets: Sequence[str]
) -> str:
    """The failure text of a run: for a Codex run that failed on its login (auth category of the fallback
    classifier), the actionable PT-BR message with the redacted original as detail (D9); otherwise `message`."""
    if adapter is None or adapter.id != "codex":
        return message
    trigger = classify_failure(parser=parser, error_message=message, secrets=secrets)
    if trigger is None or trigger.reason_code != "auth_invalid_or_expired":
        return message
    detail = redact_secrets(parser.error_text or message, secrets)
    return f"{CODEX_LOGIN_MESSAGE}\nDetalhe: {detail}"


def _fallback_unavailable_detail(exc: BaseException, adapter_id: str, secrets: Sequence[str]) -> str:
    """Why the fallback did not run: the Codex absent from the machine has its own actionable text (D8)."""
    if adapter_id == "codex" and isinstance(exc, AgentFailed) and "ausente no PATH" in str(exc):
        return FALLBACK_CODEX_NOT_INSTALLED
    return f"não executado: {redact_secrets(str(exc), secrets)}"


def _resolve_step_adapter(step: Mapping[str, Any]) -> HarnessAdapter | None:
    """Resolve the `HarnessAdapter` for `step`, or `None` when an explicit `step['command']` is set."""
    if step.get("command"):
        return None
    return get_adapter(str(step.get("harness") or "claude"))


def build_fallback_step(step: Mapping[str, Any], fallback: Mapping[str, Any]) -> dict[str, Any]:
    """The step as its fallback model runs it (D2): the same agent (prompt, skills, write access) with the
    fallback's model, harness, effort and credentials; never the primary's `agent_env` nor a custom command."""
    fallback_step = {k: v for k, v in step.items() if k not in ("agent_env", "command", "fallback")}
    fallback_step.update(
        model=fallback.get("model"),
        harness=str(fallback.get("harness") or "claude"),
        effort=fallback.get("effort"),
    )
    if isinstance(fallback.get("agent_env"), Mapping):
        fallback_step["agent_env"] = dict(fallback["agent_env"])
    if fallback_step["harness"] != "claude":
        # The skill rule is Claude's: another harness gets the sentence back in its prompt (D7).
        fallback_step.pop("skill_rule", None)
    return fallback_step


def _discover_workspace_key(project_id: str) -> str:
    """Key of the project's discover workspace in `Executor._workspaces`; it lives as long as the runner."""
    return f"discover:{project_id}"


def _epic_workspace_key(project_id: str, epic_id: str) -> str:
    """Key of an epic's card generation workspace in `Executor._workspaces`; removed when the epic is released."""
    return f"epic:{project_id}:{epic_id}"


TOOL_FLAGS_MISSING_DETAIL = (
    "AGENTIC_AGENT_COMMAND não tem {tool_flags}: as ações e as skills do agente não são aplicadas nesta execução."
)


def apply_skill_rule(
    step: dict[str, Any], cwd: Path, warnings: list[dict[str, str]], *, tool_flags_in_command: bool = True
) -> dict[str, Any]:
    """The step with the skills of its registration as a rule (D7): only a restricted card step run by Claude
    without a command of its own. It records `skill_rule` (what to turn off) and warns, by name, of each
    listed skill that exists nowhere (`skill_not_found`, RF-14) without failing the step."""
    if (
        not (step.get("card_job") and step.get("restricted"))
        or step.get("command")
        or str(step.get("harness") or "claude") != "claude"
    ):
        return step
    if not tool_flags_in_command:
        # The command ignores the permission flags, so neither the selection nor the skill rule reaches Claude (D11).
        warning = {"code": "tool_flags_missing", "detail": TOOL_FLAGS_MISSING_DETAIL}
        if warning not in warnings:
            warnings.append(warning)
        return step
    rule = build_skill_rule(step.get("skills") or [], discover_skills(cwd))
    for name in rule.missing:
        warnings.append({"code": "skill_not_found", "detail": name})
    return {**step, "skill_rule": {"disable_all": rule.disable_all, "disabled": list(rule.disabled)}}


def _fallback_secrets(fallback_step: Mapping[str, Any]) -> list[str]:
    """Secrets of the fallback's credentials, redacted from the primary attempt too (D4)."""
    try:
        adapter = _resolve_step_adapter(fallback_step)
    except ValueError:
        adapter = None
    return _step_secrets(fallback_step, adapter)


def _job_secrets(job: Mapping[str, Any]) -> list[str]:
    """Secrets of every step of an epic job and of its fallbacks, so a failure that quotes either attempt's
    credential never reaches the log or `EPIC_FINISHED.error` (RNF-01)."""
    secrets: list[str] = []
    for step in job.get("steps") or []:
        if not isinstance(step, Mapping):
            continue
        try:
            adapter = _resolve_step_adapter(step)
        except ValueError:
            adapter = None
        secrets.extend(_step_secrets(step, adapter))
        fallback = step.get("fallback")
        if isinstance(fallback, Mapping):
            secrets.extend(_fallback_secrets(build_fallback_step(step, fallback)))
    return secrets


def _now() -> str:
    return datetime.now(UTC).isoformat()


def column_label(job: dict[str, Any]) -> str:
    """Display name of the job's column; older servers only send its key (feature 026)."""
    return str(job.get("column_name") or job["column"])


def describe_job(job: dict[str, Any]) -> dict[str, str]:
    """What `agentic-runner stop` lists of a running job (state.json, D9): its id, kind and a label in Portuguese."""
    kind = str(job.get("type"))
    if kind == "JOB_DISPATCH":
        info = {"kind": "card", "label": f"card {job.get('title') or job.get('task_id')} (coluna {column_label(job)})"}
    elif kind == "EPIC_DISPATCH":
        where = f" em {job['repository_label']}" if job.get("repository_label") else ""
        info = {"kind": "epic", "label": f"{job.get('action')} do épico {job.get('epic_id')}{where}"}
    else:
        info = {"kind": "discover", "label": f"turno de discover da ideia {job.get('idea_id')}"}
    return {"job_id": str(job["job_id"]), **info, "started_at": _now()}


def job_target(job: dict[str, Any]) -> str:
    """What a job works on, for the runner log: `task <id>`, `epic <id> (<action>)` or `idea <id>`."""
    kind = str(job.get("type"))
    if kind == "JOB_DISPATCH":
        return f"task {job.get('task_id')}"
    if kind == "EPIC_DISPATCH":
        where = f", {job['repository_label']}" if job.get("repository_label") else ""
        return f"epic {job.get('epic_id')} ({job.get('action')}{where})"
    return f"idea {job.get('idea_id')}"


def job_step_produce(job: dict[str, Any], step: dict[str, Any]) -> dict[str, Any] | None:
    """What `step` delivers in its handoff, or None when it is not a producer (epic 04edd5a0, D6/D7/D13)."""
    return step_produce(step)


def render_pr_target(epic: dict[str, Any], base_branch: str) -> str:
    """Where the card's PR goes (platform part, always sent: epic 04edd5a0, D8). The feature branch exists only in the
    repositories the epic prepared; a card of another repository targets its base branch (epic 1e9a218d, D13)."""
    feature_branch = epic.get("feature_branch")
    if feature_branch:
        return f"Seu PR aponta para a feature branch `{feature_branch}`."
    return f"O repositório deste card não tem a feature branch do épico: seu PR aponta para a branch base `{base_branch}`."


def render_epic_details(epic: dict[str, Any]) -> str:
    """The optional part of the epic block (`read.epic` of the manifest): its title and the decisions the card
    implements (feature 029)."""
    lines = [f"## Épico: {epic.get('title', '')}", "Este card faz parte do épico."]
    decisions = epic.get("decisions") or []
    if decisions:
        lines.append("Decisões técnicas que este card implementa:")
        lines += [f"- {d['key']}: {d.get('title', '')}" for d in decisions]
    return "\n".join(lines)


def reads_epic(step: dict[str, Any]) -> bool:
    """Whether the step's manifest asks for the epic's title and decisions; without a manifest, it does."""
    manifest = step.get("context_manifest")
    read = manifest.get("read") if isinstance(manifest, dict) else None
    return not (isinstance(read, dict) and read.get("epic") is False)


def render_platform_notices(notices: list[dict[str, Any]] | None) -> str:
    """The platform's notices for a step (epic 04edd5a0, D8), as a section of the instructions part."""
    texts = [str(n["text"]) for n in notices or [] if isinstance(n, dict) and n.get("text")]
    return "\n".join(["## Avisos da plataforma", *(f"- {t}" for t in texts)]) if texts else ""


def build_pr_body(description: str, github_issue_number: int | None) -> str:
    """Appends `Closes #<N>` to the card PR body when linked to an issue, without duplicating it (D3)."""
    if github_issue_number is None:
        return description
    if re.search(rf"^\s*closes\s+#{github_issue_number}\b", description, re.IGNORECASE | re.MULTILINE):
        return description
    if not description.strip():
        return f"Closes #{github_issue_number}"
    return f"{description.rstrip()}\n\nCloses #{github_issue_number}"


@dataclass(frozen=True)
class CardPrompt:
    """The text of a card agent in two parts (epic 1cc2aba3, D10): `fixed` is what is equal between runs of the
    same agent (its prompt and the rules and instructions of the runner) and `variable` what changes (card, epic,
    handoff received, previous output). In Claude the fixed part goes to the system prompt, ahead of the
    cache's breakpoint; everywhere else both reach the agent concatenated, fixed first."""

    fixed: str
    variable: str

    def joined(self) -> str:
        return "\n\n".join(p for p in (self.fixed, self.variable) if p)

    def with_variable(self, extra: str) -> "CardPrompt":
        return CardPrompt(self.fixed, "\n\n".join(p for p in (self.variable, extra) if p))


# Delimitation of the card prompt's parts (epic 04edd5a0, D15, `scheme: 2`). Each segment of the prompt belongs to one
# part: the agent's own prompt (`agent`); the card's title, description and branch/column line (`card`); the epic
# context (`epic`); the fixed instructions, the allowed skills, the handoff and verdict instructions (`instructions`);
# the variable context composed by the backend, which includes handoffs (`context`); and platform notices
# (`platform_notices`, 0 when absent). A section's heading counts in its part.
PROMPT_PARTS_SCHEME = 2
PROMPT_PART_NAMES = ("agent", "card", "epic", "instructions", "context", "platform_notices")

PromptSegments = list[tuple[str, str]]


def render_card_key_line(job: dict[str, Any]) -> str:
    """`Card: <KEY>`, plus ` · Issue: #<N>` when the card links an issue; empty without a key (older backends)."""
    if not (key := job.get("card_key")):
        return ""
    issue = job.get("github_issue_number")
    return f"Card: {key} · Issue: #{issue}" if issue else f"Card: {key}"


def split_card_prompt_parts(
    job: dict[str, Any],
    step: dict[str, Any],
    context: str | None = None,
    warnings: list[dict[str, str]] | None = None,
) -> tuple[PromptSegments, PromptSegments]:
    """The card prompt as ordered `(part, text)` segments, the fixed ones and the variable ones (epic 1cc2aba3, D10):
    first the agent's prompt, the workspace rules of a write agent, the handoff instruction of the chain's last step
    and the verdict instruction; then what varies per run. An empty segment is left out."""
    board = f", board: {job['board_name']}" if job.get("board_name") else ""
    fixed: PromptSegments = [("agent", step.get("prompt") or f"You are {step['name']}.")]
    if step.get("can_write"):
        fixed.append(("instructions", WRITE_AGENT_INSTRUCTION))
    if (produce := job_step_produce(job, step)) is not None:
        fixed.append(("instructions", build_handoff_instruction(produce)))
    # Feature 039: every step learns the optional verdict block (any agent can stop the chain).
    fixed.append(("instructions", VERDICT_INSTRUCTION))
    variable: PromptSegments = [
        ("card", f"## Task: {job['title']}"),
        # Issue #664: the card's key (and linked issue) go in every agent's prompt, whatever `read.card` says.
        ("card", render_card_key_line(job)),
        ("card", job.get("description") or ""),
        ("card", f"Work on git branch `{job['branch_name']}` (Kanban column: {column_label(job)}{board})."),
    ]
    if job.get("epic"):
        # The PR destination is a platform rule, always sent; the epic's title and decisions follow `read.epic` (D8).
        variable.append(("card", render_pr_target(job["epic"], job["base_branch"])))
        if reads_epic(step):
            variable.append(("epic", render_epic_details(job["epic"])))
    # In Claude the listed skills are a rule of the CLI (D7), not a sentence of the prompt.
    if step.get("skills") and not skill_rule_applies(step):
        variable.append(("instructions", "Allowed skills: " + ", ".join(step["skills"])))
    # Epic 04edd5a0, D5, D11: the context of the step is composed and rendered by the backend (the first one comes in
    # JOB_DISPATCH, the next ones in STEP_CONTEXT) and goes in as received, without a cut.
    if context:
        variable.append(("context", context))
    # The platform notices are not part of the recorded context text: they travel apart and go in as received (D8).
    if notices := render_platform_notices(step.get("platform_notices")):
        variable.append(("platform_notices", notices))
    return [seg for seg in fixed if seg[1]], [seg for seg in variable if seg[1]]


def build_card_prompt_parts(
    job: dict[str, Any],
    step: dict[str, Any],
    context: str | None = None,
    warnings: list[dict[str, str]] | None = None,
) -> PromptSegments:
    """The card prompt as ordered `(part, text)` segments, fixed ones first; the prompt is their join."""
    fixed, variable = split_card_prompt_parts(job, step, context, warnings)
    return fixed + variable


def join_prompt_segments(segments: PromptSegments) -> str:
    return "\n\n".join(text for _, text in segments)


def prompt_part_sizes(segments: PromptSegments) -> dict[str, int]:
    """Characters of each of the six parts, without the separators between segments; a part that does not apply is 0."""
    sizes = dict.fromkeys(PROMPT_PART_NAMES, 0)
    for part, text in segments:
        sizes[part] += len(text)
    return sizes


def build_card_prompt(
    job: dict[str, Any],
    step: dict[str, Any],
    context: str | None = None,
    warnings: list[dict[str, str]] | None = None,
) -> CardPrompt:
    fixed, variable = split_card_prompt_parts(job, step, context, warnings)
    return CardPrompt(join_prompt_segments(fixed), join_prompt_segments(variable))


def build_card_prompt_with_parts(
    job: dict[str, Any],
    step: dict[str, Any],
    context: str | None,
    warnings: list[dict[str, str]],
) -> BuiltPrompt:
    """The card prompt with the sizes of its parts, measured best effort: a failure is logged and the prompt is sent
    without them, never interrupting the run (D10)."""
    fixed, variable = split_card_prompt_parts(job, step, context, warnings)
    prompt = CardPrompt(join_prompt_segments(fixed), join_prompt_segments(variable))
    try:
        parts: dict[str, int] | None = {"scheme": PROMPT_PARTS_SCHEME, **prompt_part_sizes(fixed + variable)}
    except Exception:  # noqa: BLE001 - measuring is optional telemetry
        logger.warning("Could not measure the prompt parts of job %s", job.get("job_id"), exc_info=True)
        parts = None
    return BuiltPrompt(prompt, parts)


def build_discover_prompt(job: dict[str, Any], with_context: bool) -> str:
    """A resumed session already has the instructions: it only gets the message (research R11).

    A new session gets the conversation history too, so a restart keeps the remaining context (D3), and the
    idea's context (`idea_context`) before it: a resumed session already holds it in its own history.
    """
    if not with_context:
        return str(job["message"])
    step = job["step"]
    parts = [step.get("prompt") or f"You are {step['name']}."]
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    parts.append(f"## Projeto\n{job.get('project_name', '')} (branch padrão: `{job['base_branch']}`)")
    parts.append(render_workspace_repositories(discover_repositories(job)))
    if job.get("conversation_kind") == "technical":
        parts.append(render_technical_context(job.get("context") or {}))
    # The idea's files and links (v18, D8): reference material for a new session only, before the history.
    if job.get("idea_context"):
        parts.append(str(job["idea_context"]))
    if job.get("transcript"):
        parts.append(f"## Histórico da conversa\n{job['transcript']}")
    parts.append(f"## Mensagem do usuário\n{job['message']}")
    return "\n\n".join(parts)


def _workspace_repositories(job: dict[str, Any], *, fallback_ref: str | None = None) -> list[dict[str, str]]:
    """The repositories of a planning workspace (v16, D4/D14): the dispatch's `repositories`, or its single
    repository for a backend that does not send them yet, in a folder named after the repository."""
    default_ref = str((job.get("base_branch") if fallback_ref is None else fallback_ref) or "")
    raw = job.get("repositories")
    if isinstance(raw, list) and raw:
        return [
            {
                "repository_id": str(repo.get("repository_id") or ""),
                "repo_url": str(repo.get("repo_url") or ""),
                "base_branch": str(repo.get("base_branch") or default_ref),
                "label": str(repo.get("label") or repo_name(str(repo.get("repo_url") or "")) or ""),
                "folder": str(repo.get("folder") or ""),
            }
            for repo in raw
            if isinstance(repo, dict)
        ]
    repo_url = str(job.get("repo_url") or "")
    name = repo_name(repo_url) or ""
    return [
        {
            "repository_id": str(job.get("repository_id") or job.get("project_id") or ""),
            "repo_url": repo_url,
            "base_branch": default_ref,
            "label": name,
            "folder": safe_folder(name),
        }
    ]


def discover_repositories(job: dict[str, Any]) -> list[dict[str, str]]:
    """The repositories of a discover turn's workspace (v16, D4)."""
    return _workspace_repositories(job)


def render_workspace_repositories(repositories: Sequence[Mapping[str, str]]) -> str:
    """The workspace section of a discover prompt (D4): each repository's label, folder and base branch."""
    lines = [
        "## Repositórios do projeto",
        "Você está na pasta comum do workspace, somente leitura, com cada repositório na sua própria pasta. "
        "Cite os caminhos a partir da pasta do repositório (por exemplo, `<pasta>/src/app.py`).",
    ]
    lines += [f"- `{r['folder']}/`: {r['label']} (branch base: `{r['base_branch']}`)" for r in repositories]
    return "\n".join(lines)


def render_technical_context(context: dict[str, Any]) -> str:
    """The epic a technical conversation refines (feature 029): PRD, repositories, summary and current decisions."""
    parts = [f"## PRD do épico\n{context.get('prd') or '(vazio)'}"]
    repositories = context.get("repositories") or []
    if repositories:
        lines = ["## Repositórios disponíveis"]
        for repo in repositories:
            label = repo.get("label") or repo.get("slug") or repo.get("folder") or ""
            slug = repo.get("slug") or ""
            folder = repo.get("folder") or ""
            base_branch = repo.get("base_branch") or ""
            lines.append(f"- {label} (`{slug}`; pasta: `{folder}/`; branch base: `{base_branch}`)")
        parts.append("\n".join(lines))
    if context.get("technical_summary"):
        parts.append(f"## Resumo técnico atual\n{context['technical_summary']}")
    decisions = context.get("decisions") or []
    if decisions:
        lines = ["## Decisões atuais"]
        for d in decisions:
            refs = "transversal" if d.get("cross_cutting") else ", ".join(d.get("requirement_refs") or [])
            lines.append(f"### {d['key']} — {d['title']} (v{d.get('version', 1)}; {refs})")
            if "repositories" in d:
                repos = d.get("repositories") or []
                if repos:
                    repo_labels = [
                        f"{r['label']} (desvinculado)" if r.get("unlinked") else str(r["label"])
                        for r in repos
                    ]
                    lines.append(f"Repositórios: {', '.join(repo_labels)}")
                else:
                    lines.append("Repositórios: Projeto (nível do projeto)")
            lines.append(d.get("description", ""))
            lines.append(f"Trade-offs: {d.get('tradeoffs', '')}")
            lines.append(f"Impactos: {d.get('impacts', '')}")
        parts.append("\n".join(lines))
    scope = context.get("review_scope") or []
    if scope:
        lines = ["## Escopo desta rodada de revisão"]
        for item in scope:
            comment = f": {item['comment']}" if item.get("comment") else ""
            lines.append(f"- {item['key']}{comment}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


CARDS_ENVELOPE = """```json
{
  "type": "cards",
  "cards": [
    {
      "title": "Título curto do card (até 300 caracteres)",
      "description": "Markdown com ## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências",
      "repository": "apelido, owner/repo ou pasta do repositório afetado",
      "requirement_refs": ["RF-07"],
      "decision_keys": ["D2"]
    }
  ]
}
```"""


def _render_decision(decision: dict[str, Any]) -> str:
    refs = "transversal" if decision.get("cross_cutting") else ", ".join(decision.get("requirement_refs") or [])
    lines = [
        f"### {decision.get('key', '?')} — {decision.get('title', '')} ({refs})",
        str(decision.get("description", "")),
        f"Trade-offs: {decision.get('tradeoffs', '')}",
        f"Impactos: {decision.get('impacts', '')}",
    ]
    if "repositories" in decision:
        repos = decision.get("repositories") or []
        lines.append(f"Repositórios: {', '.join(repos) if repos else 'nível do projeto'}")
    return "\n".join(lines)


def build_card_generation_prompt(job: dict[str, Any], step: dict[str, Any] | None = None) -> str:
    """The card generation agent's prompt (feature 029, contracts/agent-envelope.md; epic 1e9a218d, D14):
    the epic's PRD, affected repositories, approved decisions, scope and, for `changed`, the existing cards."""
    context = job.get("context") or {}
    scope = context.get("scope") or "all"
    parts: list[str] = []
    if step is not None:
        parts.append(step.get("prompt") or f"You are {step['name']}.")
        if step.get("skills"):
            parts.append("Allowed skills: " + ", ".join(step["skills"]))
    parts.append(
        f"Você gera os cards de implementação do épico na feature branch `{job.get('feature_branch', '')}` "
        "(somente leitura: não altere arquivos). Leia o PRD, as decisões aprovadas e o código, e quebre o "
        "trabalho em cards atômicos e independentes sempre que possível."
    )
    repositories = context.get("repositories") or []
    if repositories:
        lines = [
            "## Repositórios afetados",
            "Você está na pasta comum do workspace, somente leitura, com cada repositório afetado na sua própria "
            "pasta em `origin/<feature_branch>`. Cite os caminhos a partir da pasta do repositório.",
        ]
        for repo in repositories:
            folder = repo.get("folder") or ""
            label = repo.get("label") or repo.get("slug") or folder
            slug = repo.get("slug") or ""
            branch = repo.get("feature_branch") or job.get("feature_branch", "")
            slug_part = f" ({slug})" if slug and slug != label else ""
            lines.append(f"- `{folder}/`: {label}{slug_part} (branch: `{branch}`)")
        parts.append("\n".join(lines))
    parts.append(f"## PRD do épico\n{context.get('prd') or '(vazio)'}")
    decisions = context.get("decisions") or []
    if decisions:
        heading = "## Decisões alteradas desde a última geração" if scope == "changed" else "## Decisões aprovadas"
        parts.append("\n\n".join([heading, *(_render_decision(d) for d in decisions)]))
    existing = context.get("existing_cards") or []
    if scope == "changed":
        lines = ["## Cards que já existem (não repita)"]
        for card in existing:
            refs = ", ".join([*(card.get("requirement_refs") or []), *(card.get("decision_keys") or [])])
            repo_label = card.get("repository")
            suffix = f" [{repo_label}]" if repo_label else ""
            lines.append(f"- {card.get('title', '')}{suffix}" + (f" ({refs})" if refs else ""))
        if not existing:
            lines.append("- (nenhum)")
        parts.append("\n".join(lines))
        parts.append("Gere só os cards que as decisões alteradas exigem e que ainda não existem.")
    parts.append(
        "## Formato da resposta\n"
        "Responda apenas com este envelope JSON (pode estar num bloco ```json), sem texto fora dele:\n\n"
        + CARDS_ENVELOPE
        + "\n\nRegras: ao menos 1 card; `title` com até 300 caracteres; `repository` indica o repositório afetado "
        "por apelido, `owner/repo` ou pasta (obrigatório quando há mais de um repositório afetado, implícito "
        "quando há só um; referência fora do conjunto afetado falha a geração); cada card cita ao menos um "
        "requisito (`RF-NN`, `RNF-NN`, `US-NN`) em `requirement_refs` ou uma decisão (`D<n>`) em `decision_keys`; "
        "use só chaves de decisões listadas acima; devolva os cards na ordem de execução."
    )
    return "\n\n".join(p for p in parts if p)


def build_handoff_retry_prompt(reason: str, produce: dict[str, Any] | None = None) -> str:
    """Prompt of the read-only `--resume` retry when a producing column's last step returned an invalid handoff.

    `reason` names what is wrong: the text of the block or its references (the same single retry fixes both)."""
    return (
        f"Your previous reply had an invalid <handoff> block: {reason}.\n"
        "Do not edit any files or run write commands. Reply ONLY with the corrected <handoff>{...}</handoff> block "
        "(drop any reference you cannot fix):\n\n"
        f"{build_handoff_instruction(produce)}"
    )


class Executor:
    def __init__(
        self,
        root_dir: Path,
        emit: Emit,
        agent_command: str = DEFAULT_AGENT_COMMAND,
        *,
        data_dir: Path | None = None,
        discover_command: str = DISCOVER_AGENT_COMMAND,
        policy: CommandPolicy = DEFAULT_POLICY,
        sleep_inhibitor: SleepInhibitor | None = None,
    ) -> None:
        # Folder holding the projects' clones, each at `<root>/<repo>` (D10).
        self.root_dir = root_dir
        self.emit = emit
        self.agent_command = agent_command
        if "{tool_flags}" not in agent_command:
            logger.warning(
                "AGENTIC_AGENT_COMMAND has no {tool_flags}: the actions and skills of restricted agents are not applied"
            )
        self.data_dir = data_dir or DEFAULT_DATA_DIR
        self.discover_command = discover_command
        # Shell commands of each agent mode, with the operator's permissions file (ADR-0020).
        self.policy = policy
        # Keeps the system awake while at least one job runs (epic 32e2969e, D4).
        self.sleep_inhibitor = sleep_inhibitor if sleep_inhibitor is not None else create_sleep_inhibitor()
        # Card and epic worktrees of each repository link, by repository_id (v16).
        self._job_worktrees: dict[str, JobWorktrees] = {}
        # Git origin locks keyed by resolved clone path, shared across repository_ids using the same clone.
        self._origin_locks: dict[Path, asyncio.Lock] = {}
        # The Runner's CODEX_HOME is synced on every Codex run; runs never sync it at the same time (D10).
        self._codex_home_lock = asyncio.Lock()
        # Values of the harness setup to redact from logs (D6): the Codex `auth.json` path and the `env` / header
        # values of the `agentic-dev` MCP entry copied for Codex or Claude Code.
        self._harness_secrets: list[str] = []
        # Clones already pruned in this run: stale worktree registrations go away on first use (FR-040).
        self._pruned: set[Path] = set()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        # Protocol 23 (epic 04edd5a0, D5, D10): the STEP_CONTEXT messages of each running card job, and the
        # AGENT_RUN_FINISHED of the step that waits for the next one, which is sent again after a reconnection.
        self._step_contexts: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self._awaiting_context: dict[str, dict[str, Any]] = {}
        self.step_context_timeout = STEP_CONTEXT_TIMEOUT
        # What `stop` shows of each running job (describe_job), by job id.
        self._described: dict[str, dict[str, str]] = {}
        # What each running job works on (job_target), for the lifecycle lines of the runner log.
        self._targets: dict[str, str] = {}
        # Card (project id, task id) of each running card job: a new job of the same card supersedes the older ones.
        self._cards: dict[str, tuple[str, str]] = {}
        # Repository links of each running job (v16): lets a CLONE_DELETE see the jobs that block it.
        # A multi-repository discover turn claims every repository in `submit()` before `resolve_clone()` awaits.
        self._repo_of: dict[str, set[str]] = {}
        # Clones of each running job (v11): keyed by normalized `repo_url`, holding each dispatch destination
        # (`<root>/<repo>`) until `resolve_clone()` replaces it with the real folder (renamed clones, #256).
        # A deletion of that folder is blocked even when it names another project, since two projects may
        # share the same clone (D9).
        self._clone_of: dict[str, dict[str, Path]] = {}
        self.supersede_timeout = SUPERSEDE_TIMEOUT
        # Called whenever a job starts or ends: the daemon rewrites state.json (D9, D11).
        self.on_jobs_change: Callable[[], None] = lambda: None
        # (project id, clone) of a job that reported its end: the client measures the clone's size in the
        # background (REPO_STATS, D13). Must not block: the next job waits for nothing.
        self.on_clone_used: Callable[[str, Path], None] = lambda _project_id, _clone: None
        # A job found the project's clone gone or unusable (v11, D6): (project_id, repo_url, reason, path).
        # The client sends RUNNER_REPOS and then CLONE_MISSING, outside the job slots.
        self.on_clone_missing: Callable[[str, str, str, Path | None], Awaitable[None]] = _ignore_clone_missing
        # WORKTREE_RELEASE / WORKTREE_SYNC run in the background, apart from jobs: JOB_CANCEL never
        # targets them and a cancelled job releases nothing (R4). Cancelled on shutdown.
        self._maintenance: set[asyncio.Task[None]] = set()
        # Card and epic jobs running at once; follows the machine's max_parallel (feature 028, R11; D6).
        self.slots = SlotLimiter()
        self.cancel_emit_timeout = CANCEL_EMIT_TIMEOUT
        # Planning workspace of each project's discover turns, by project_id (D4).
        self._workspaces: dict[str, PlanningWorkspace] = {}

    # ---------- projects (protocol v8) ----------

    @staticmethod
    def _clone_key(repo_url: str) -> str:
        return normalize_remote(repo_url) or repo_url

    async def resolve_clone(self, job: dict[str, Any]) -> Path:
        """The project's clone under the root, from the job's `repo_url`, with its `origin` checked (D10).

        `<root>/<repo>` is used when it exists; otherwise a first-level folder whose `origin` is the project's
        is accepted, so a clone renamed outside the platform keeps running jobs (#256)."""
        repo_url = str(job.get("repo_url") or "")
        expected, name = normalize_remote(repo_url), repo_name(repo_url)
        if expected is None or name is None:
            raise RepositoryError(f"URL de repositório inválida no job: {repo_url!r}")
        location = await locate_clone(self.root_dir, repo_url)
        if location.usable:
            assert location.path is not None  # a usable clone always has its folder
            job_id = str(job.get("job_id") or "")
            if job_id in self._tasks:
                # The clone may be a folder renamed outside the platform: record the real path so a deletion
                # of that folder sees this job, whatever its project (D9).
                self._clone_of.setdefault(job_id, {})[self._clone_key(repo_url)] = location.path
            return location.path
        path = location.path
        assert path is not None  # only an unrecognizable URL has no path, refused above
        if location.reason == "missing" or not is_clone(path):
            # D6: gone, or there but not a usable clone. The message is the same either way.
            raise RepositoryError(
                f"Repositório não encontrado em {path}. Clone o projeto nesse caminho: git clone {repo_url} {path}",
                reason="missing" if location.reason == "missing" else "invalid_git",
                path=path,
            )
        if location.remote is None:
            # A `.git` without an origin cannot fetch, push or prove it is the project's clone.
            raise RepositoryError(
                f"O clone em {path} aponta para nenhum origin, esperado {expected}", reason="invalid_git", path=path
            )
        raise RepositoryError(
            f"O clone em {path} aponta para {location.remote}, esperado {expected}",
            reason="origin_mismatch",
            path=path,
        )

    @staticmethod
    def _repository_id(job: dict[str, Any]) -> str:
        raw = job.get("repository_id") or job.get("project_id")
        if not raw:
            raise RepositoryError("Job sem repository_id: o servidor precisa do protocolo v16")
        try:
            return canonical_repository_id(raw)
        except ValueError as exc:
            raise RepositoryError(f"repository_id inválido no job: {raw!r}") from exc

    def _origin_lock(self, origin: Path) -> asyncio.Lock:
        """Shared git lock for a physical clone folder across all repository_ids that use it."""
        return self._origin_locks.setdefault(origin.resolve(), asyncio.Lock())

    def worktrees_of(self, repository_id: str, origin: Path) -> JobWorktrees:
        """The repository's card and epic worktrees, created on first use; `origin` is its current clone."""
        repository_id = canonical_repository_id(repository_id)
        origin_lock = self._origin_lock(origin)
        worktrees = self._job_worktrees.get(repository_id)
        if worktrees is None:
            worktrees = self._job_worktrees[repository_id] = JobWorktrees(
                self.data_dir, origin, repository_id, origin_lock=origin_lock
            )
        else:
            worktrees.origin = origin
            worktrees.origin_lock = origin_lock
        return worktrees

    async def _project_worktrees(self, job: dict[str, Any]) -> JobWorktrees:
        """Resolves the job's clone and returns its repository's worktrees, pruning the clone on first use."""
        repository_id = self._repository_id(job)
        clone = await self.resolve_clone(job)
        worktrees = self.worktrees_of(repository_id, clone)
        if clone not in self._pruned:
            self._pruned.add(clone)
            try:
                await worktrees.prune()
            except git.GitError as exc:
                logger.warning("git worktree prune failed in %s: %s", clone, exc)
        return worktrees

    async def _known_worktrees(self, repository_id: str) -> JobWorktrees | None:
        """Worktrees of a repository for release/sync, which carry no `repo_url`: the instance of an earlier
        job, else one whose clone comes from a worktree left on disk; None when there is nothing to clean."""
        try:
            repository_id = canonical_repository_id(repository_id)
        except ValueError:
            logger.warning("Ignoring worktree maintenance of invalid repository_id %r", repository_id)
            return None
        if (known := self._job_worktrees.get(repository_id)) is not None:
            return known
        root = repository_worktrees_root(self.data_dir, repository_id)
        for folder in (root / sub for sub in FOLDERS.values()):
            if not folder.is_dir():
                continue
            for entry in sorted(folder.iterdir()):
                if (entry / ".git").exists() and (origin := await git.worktree_origin(entry)) is not None:
                    return self.worktrees_of(repository_id, origin)
        return None

    @staticmethod
    async def _note_partial_clone(clone: Path, log: Log) -> None:
        """A partial clone (`git clone --filter=blob:none`) fetches files and history on demand: one informative
        line in the job's log, nothing blocked (D14)."""
        if (spec := await git.partial_clone_filter(clone)) is not None:
            await log(
                "system",
                f"ℹ Clone parcial ({spec}) em {clone}: arquivos e histórico ainda não baixados exigem rede"
                " para serem buscados no origin.\n",
            )

    def _clone_used(self, job: dict[str, Any], clone: Path | None) -> None:
        """After the job's *_FINISHED went out (RNF-04): asks for its clone's size, if it was resolved."""
        if clone is not None:
            self.on_clone_used(self._repository_id(job), clone)

    async def _clone_missing(self, job: dict[str, Any], exc: RepositoryError) -> bool:
        """D6: tells the cloud the clone vanished or is unusable; True when it was that, not the job's own data."""
        raw_repo_id = job.get("repository_id") or job.get("project_id")
        if exc.reason is None or not raw_repo_id:
            return False
        try:
            canonical = canonical_repository_id(raw_repo_id)
        except ValueError:
            return False
        await self.on_clone_missing(canonical, str(job.get("repo_url") or ""), exc.reason, exc.path)
        return True

    @property
    def active_jobs(self) -> list[str]:
        return list(self._tasks)

    @property
    def described_jobs(self) -> list[dict[str, str]]:
        return [self._described[job_id] for job_id in self._tasks if job_id in self._described]

    def active_jobs_of(self, repository_id: str) -> list[dict[str, str]]:
        """Running jobs of the repository link, as CLONE_DELETE_RESULT.active_jobs (v11/v16, D4): job id, kind and label."""
        repository_id = canonical_repository_id(repository_id)
        jobs: list[dict[str, str]] = []
        for job_id in self._tasks:
            if repository_id not in self._repo_of.get(job_id, ()):
                continue
            info = self._described.get(job_id)
            if info is not None:
                jobs.append({"job_id": job_id, "kind": info["kind"], "label": info["label"]})
        return jobs

    def active_jobs_at(self, clone: Path | None) -> list[dict[str, str]]:
        """Running jobs whose destination clone is `clone`, whatever their project (v11, D4/D9).

        `<root>/<repo>` is not unique per project: two projects may share the same clone, so the jobs of the
        other project using that folder must block a deletion too."""
        if clone is None:
            return []
        jobs: list[dict[str, str]] = []
        for job_id in self._tasks:
            if not any(same_path(path, clone) for path in self._clone_of.get(job_id, {}).values()):
                continue
            info = self._described.get(job_id)
            if info is not None:
                jobs.append({"job_id": job_id, "kind": info["kind"], "label": info["label"]})
        return jobs

    def discover_turn_active(self, repository_id: str) -> bool:
        """Whether a discover turn is reading the repository in a workspace (v11/v16, D4): it blocks the deletion."""
        repository_id = canonical_repository_id(repository_id)
        return any(workspace.uses_repository(repository_id) for workspace in self._workspaces.values())

    def discover_turn_at(self, clone: Path | None) -> bool:
        """Whether a discover turn is reading a worktree of `clone`, whatever its project (v11, D4/D5)."""
        if clone is None:
            return False
        return any(workspace.uses_clone(clone) for workspace in self._workspaces.values())

    async def known_clone(self, repository_id: str) -> Path | None:
        """The repository's clone known from a job or a worktree left on disk; None when nothing is known (D11)."""
        repository_id = canonical_repository_id(repository_id)
        if (worktrees := self._job_worktrees.get(repository_id)) is not None:
            return worktrees.origin
        for workspace in self._workspaces.values():
            for member in workspace.members.values():
                if member.repository_id == repository_id:
                    return member.origin
        known = await self._known_worktrees(repository_id)
        return None if known is None else known.origin

    def forget_repository(self, repository_id: str, clone: Path | None = None) -> None:
        """Drops the caches of a repository whose clone was deleted (v11/v16), so the next job starts clean."""
        repository_id = canonical_repository_id(repository_id)
        self._job_worktrees.pop(repository_id, None)
        for workspace in self._workspaces.values():
            workspace.forget_repository(repository_id)
            if clone is not None:
                workspace.forget_clone(clone)
        if clone is not None:
            self._pruned.discard(clone)

    forget_project = forget_repository

    def submit(self, message: dict[str, Any]) -> None:
        job_id = str(message["job_id"])
        handlers = {
            "JOB_DISPATCH": self.run_card_job,
            "EPIC_DISPATCH": self.run_epic_job,
            "DISCOVER_DISPATCH": self.run_discover_job,
        }
        runner = handlers.get(str(message.get("type")))
        if runner is None:
            logger.error("Ignoring job %s of unknown type %r", job_id, message.get("type"))
            return
        target = job_target(message)
        logger.info("Job %s received: %s", job_id, target)
        raw_repo_id = message.get("repository_id") or message.get("project_id")
        clone = clone_destination(self.root_dir, str(message.get("repo_url") or ""))
        repository_id: str | None = None
        if raw_repo_id:
            try:
                repository_id = canonical_repository_id(raw_repo_id)
            except ValueError:
                # The job runs and fails in `_repository_id`, which reports the invalid id as a job error.
                logger.warning("Job %s has invalid repository_id %r", job_id, raw_repo_id)
        was_idle = not self._tasks
        if message.get("type") == "JOB_DISPATCH":
            # The card's older jobs, taken now: the new job cancels and waits for them before its slot (AD-160).
            card = (repository_id or str(raw_repo_id), str(message.get("task_id")))
            older = [task for other, task in self._tasks.items() if self._cards.get(other) == card]
            runner = functools.partial(self.run_card_job, supersedes=older)
            self._cards[job_id] = card
        repo_ids: set[str] = set()
        clones: dict[str, Path] = {}
        if repository_id is not None:
            repo_ids.add(repository_id)
        if clone is not None:
            clones[self._clone_key(str(message.get("repo_url") or ""))] = clone
        workspace_repos: list[dict[str, str]] = []
        if message.get("type") == "DISCOVER_DISPATCH":
            workspace_repos = discover_repositories(message)
        elif message.get("type") == "EPIC_DISPATCH" and message.get("action") == "generate_cards":
            workspace_repos = _workspace_repositories(message, fallback_ref=str(message.get("feature_branch") or ""))
        for repo in workspace_repos:
            raw_id = repo.get("repository_id")
            if raw_id:
                try:
                    repo_ids.add(canonical_repository_id(raw_id))
                except ValueError:
                    logger.warning("Job %s has invalid repository_id %r", job_id, raw_id)
            repo_url = repo.get("repo_url") or ""
            dest = clone_destination(self.root_dir, repo_url)
            if dest is not None:
                clones[self._clone_key(repo_url)] = dest
        task = asyncio.create_task(runner(message), name=f"job-{job_id}")
        self._tasks[job_id] = task
        if repo_ids:
            self._repo_of[job_id] = repo_ids
        if clones:
            self._clone_of[job_id] = clones
        self._described[job_id] = describe_job(message)
        self._targets[job_id] = target
        task.add_done_callback(lambda _: self._job_done(job_id))
        if was_idle:
            # First active job: keep the system awake until the last one ends (RF-04, D4).
            self.sleep_inhibitor.acquire()
        self.on_jobs_change()

    def _job_done(self, job_id: str) -> None:
        self._tasks.pop(job_id, None)
        if not self._tasks:
            # Back to zero active jobs: the system may sleep again (RF-05, D4).
            self.sleep_inhibitor.release()
        self._described.pop(job_id, None)
        self._cards.pop(job_id, None)
        self._repo_of.pop(job_id, None)
        self._clone_of.pop(job_id, None)
        target = self._targets.pop(job_id, "?")
        logger.info("Job %s left the runner: %s (slots %d/%d)", job_id, target, self.slots.active, self.slots.limit)
        # Only running card and epic jobs hold slots: more taken slots than them means one leaked.
        holders = sum(1 for info in self._described.values() if info["kind"] in ("card", "epic"))
        if self.slots.active > holders:
            logger.warning(
                "Slot count diverges: %d slot(s) taken but %d card/epic job(s) running", self.slots.active, holders
            )
        self.on_jobs_change()

    def cancel(self, job_id: str | None, reason: str | None = None) -> bool:
        task = self._tasks.get(str(job_id)) if job_id else None
        if task is None:
            logger.info("Cancel of job %s ignored: not running here", job_id)
            return False
        logger.info(
            "Cancelling job %s: %s%s", job_id, self._targets.get(str(job_id), "?"), f" ({reason})" if reason else ""
        )
        task.cancel()
        return True

    def deliver_step_context(self, message: dict[str, Any]) -> bool:
        """STEP_CONTEXT of the cloud: handed to the job waiting for it; a job that is not here (or that already moved
        on) ignores it, which is what makes a resent answer harmless."""
        queue = self._step_contexts.get(str(message.get("job_id")))
        if queue is None:
            logger.info("STEP_CONTEXT of job %s ignored: not waiting for it here", message.get("job_id"))
            return False
        queue.put_nowait(message)
        return True

    async def resend_awaiting_steps(self) -> None:
        """After a reconnection: the AGENT_RUN_FINISHED of each step still waiting for its context goes out again,
        and the cloud answers with the context it recorded (idempotent by `agent_run_id`, D10)."""
        for message in list(self._awaiting_context.values()):
            logger.info("Resending AGENT_RUN_FINISHED of job %s step %s", message.get("job_id"), message.get("step_index"))
            await self.emit(message)

    async def _wait_step_context(
        self, job_id: str, next_step: dict[str, Any]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """The context of `next_step`, as the cloud composed it from the versions of the moment (RF-09), and its
        platform notices (D8)."""
        queue = self._step_contexts[job_id]
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.step_context_timeout
        while True:
            remaining = deadline - loop.time()
            try:
                message = await asyncio.wait_for(queue.get(), max(remaining, 0))
            except TimeoutError as exc:
                raise RuntimeError(
                    f"The context of step {next_step['step_index']} did not arrive within "
                    f"{self.step_context_timeout:.0f} s"
                ) from exc
            if message.get("step_index") == next_step["step_index"] and (
                message.get("agent_run_id") in (None, next_step.get("agent_run_id"))
            ):
                text = message.get("context_text")
                notices = message.get("platform_notices")
                return (
                    text if isinstance(text, str) and text else None,
                    notices if isinstance(notices, list) else [],
                )

    @staticmethod
    def _log_finished(result: dict[str, Any], target: str) -> None:
        logger.info("Job %s finished as %s: %s", result.get("job_id"), result.get("status"), target)

    async def _report(self, message: dict[str, Any]) -> None:
        """Sends a step's or job's result; a cancelled one waits at most `cancel_emit_timeout` (AD-160)."""
        if message.get("status") != "cancelled":
            await self.emit(message)
            return
        try:
            await asyncio.wait_for(self.emit(message), self.cancel_emit_timeout)
        except TimeoutError:
            logger.warning(
                "Dropped %s of cancelled job %s: not sent within %.0f s",
                message.get("type"), message.get("job_id"), self.cancel_emit_timeout,
            )

    @property
    def maintenance_tasks(self) -> list[asyncio.Task[None]]:
        return list(self._maintenance)

    def _background(self, coro: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(coro, name=name)
        self._maintenance.add(task)
        task.add_done_callback(self._maintenance.discard)
        return task

    async def _remove_epic_workspace(self, project_id: str, epic_id: str) -> None:
        """Removes `workspaces/<project_id>/epics/<epic_id>/` and its cache entry when no turn is active."""
        try:
            canonical_project = canonical_project_id(project_id)
            path = epic_workspace_path(self.data_dir, canonical_project, epic_id)
        except ValueError:
            return
        key = _epic_workspace_key(canonical_project, path.name)
        workspace = self._workspaces.get(key)
        try:
            if workspace is not None:
                if not await workspace.remove_all():
                    logger.info("Epic workspace %s has an active turn; kept", path)
                    return
                if self._workspaces.get(key) is workspace and workspace.active == 0:
                    self._workspaces.pop(key, None)
            elif path.exists() or path.is_symlink():
                await PlanningWorkspace.remove_directory(path)
                logger.info("Removed epic workspace %s", path)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Could not remove epic workspace %s", path)

    async def _sync_epic_workspaces(self, project_id: str, epics: list[str]) -> None:
        """Removes epic workspaces of `project_id` whose epic id is not listed and that have no active turn."""
        try:
            canonical_project = canonical_project_id(project_id)
        except ValueError:
            return
        keep: set[str] = set()
        for raw_epic in epics:
            try:
                keep.add(str(uuid.UUID(str(raw_epic))))
            except (TypeError, ValueError):
                continue
        prefix = _epic_workspace_key(canonical_project, "")
        candidates = {key.removeprefix(prefix) for key in list(self._workspaces) if key.startswith(prefix)}
        epics_root = workspaces_root(self.data_dir, canonical_project) / "epics"
        if epics_root.is_dir():
            candidates |= {entry.name for entry in epics_root.iterdir()}
        for epic_id in sorted(candidates - keep):
            await self._remove_epic_workspace(canonical_project, epic_id)

    def release_worktree(
        self,
        project_id: str,
        kind: str,
        worktree_id: str,
        *,
        workspace_project_id: str | None = None,
    ) -> asyncio.Task[None] | None:
        """WORKTREE_RELEASE: removes the worktree in the background once its job (if any) ends (FR-038)."""
        if kind not in ("card", "epic") or not worktree_id or not project_id:
            logger.warning("Ignoring WORKTREE_RELEASE of %r %r in project %r", kind, worktree_id, project_id)
            return None
        resolved: WorktreeKind = "card" if kind == "card" else "epic"
        ws_project_id = workspace_project_id or project_id
        logger.info("Releasing %s worktree %s of project %s", kind, worktree_id, project_id)

        async def release() -> None:
            if (worktrees := await self._known_worktrees(project_id)) is not None:
                await worktrees.release(resolved, worktree_id)
            if resolved == "epic":
                await self._remove_epic_workspace(ws_project_id, worktree_id)

        return self._background(release(), f"release-{kind}-{worktree_id}")

    def sync_worktrees(
        self,
        project_id: str,
        cards: list[str],
        epics: list[str],
        *,
        workspace_project_id: str | None = None,
    ) -> asyncio.Task[None]:
        """WORKTREE_SYNC: removes, in the background, the project's worktrees of cards and epics no longer
        active (R2)."""
        ws_project_id = workspace_project_id or project_id
        logger.info(
            "Syncing worktrees of project %s: %d active card(s), %d active epic(s)", project_id, len(cards), len(epics)
        )

        async def sync() -> None:
            if (worktrees := await self._known_worktrees(project_id)) is not None:
                await worktrees.sync(cards, epics)
            await self._sync_epic_workspaces(ws_project_id, epics)

        return self._background(sync(), f"worktree-sync-{project_id}")

    async def shutdown(self, cancel: bool = True) -> None:
        """Ends the running jobs, then the maintenance tasks (D9).

        `cancel` takes the JOB_CANCEL path: each job kills its agent's process group (tools/process.py) and
        reports `cancelled`. Without it, waits for every job to end on its own, including jobs submitted while
        waiting. Worktrees stay on disk: WORKTREE_RELEASE / WORKTREE_SYNC and the next prune remove them."""
        try:
            if cancel:
                for job_id in list(self._tasks):
                    self.cancel(job_id)
            while self._tasks:
                await asyncio.wait(list(self._tasks.values()))
            maintenance = list(self._maintenance)
            for task in maintenance:
                task.cancel()
            for task in maintenance:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        finally:
            # Safety net: shutdown always lets the system sleep again (D4), even if a job's callback was skipped.
            self.sleep_inhibitor.release()

    # ---------- steps ----------

    def _command_override(self, adapter: HarnessAdapter, *, discover: bool = False) -> str | None:
        """Return `--agent-command` / `discover_command` only for `claude` (FR-016)."""
        if adapter.id != "claude":
            return None
        return self.discover_command if discover else self.agent_command

    def _ensure_adapter_available(self, adapter: HarnessAdapter, *, discover: bool = False) -> None:
        """Fail fast before spawning a subprocess when the harness CLI binary is absent from `PATH`."""
        custom_claude_override = adapter.id == "claude" and (
            (self.discover_command != DISCOVER_AGENT_COMMAND)
            if discover
            else (self.agent_command != DEFAULT_AGENT_COMMAND)
        )
        if not custom_claude_override and not adapter.is_available():
            raise AgentFailed(_missing_binary_message(adapter))

    async def _prepare_harness(
        self,
        adapter: HarnessAdapter | None,
        step: Mapping[str, Any],
        emit_log: Log,
        *,
        force_read_only: bool = False,
        discover: bool = False,
    ) -> HarnessRunContext | None:
        """What the harness needs prepared before its command is built: the Codex home or the Claude MCP config."""
        if adapter is not None and adapter.id == "claude":
            return await self._prepare_claude(step, emit_log)
        return await self._prepare_codex(adapter, step, emit_log, force_read_only=force_read_only, discover=discover)

    async def _prepare_claude(self, step: Mapping[str, Any], emit_log: Log) -> ClaudeRunContext | None:
        """Copy the operator's user-scope `agentic-dev` MCP entry to the Runner's private config, for `--mcp-config`.

        `--setting-sources project,local` leaves the user scope out, so without it the agent has no platform action.
        None for a step with a command of its own. Without the entry the run goes on without the server, with a
        warning when the step selected actions."""
        if step.get("command"):
            return None
        result = sync_claude_mcp_config(self.data_dir)
        self._harness_secrets.extend(s for s in result.secrets if s not in self._harness_secrets)
        for warning in result.warnings:
            await emit_log("system", f"⚠ {redact_secrets(warning, self._harness_secrets)}\n")
        if result.config is None and not result.warnings and step.get("card_job") and step.get("actions"):
            await emit_log(
                "system",
                "⚠ O servidor MCP agentic-dev não está no escopo de usuário do Claude Code "
                "(claude mcp add ... -s user): o agente roda sem as ações da plataforma.\n",
            )
        return ClaudeRunContext(result.config)

    async def _prepare_codex(
        self,
        adapter: HarnessAdapter | None,
        step: Mapping[str, Any],
        emit_log: Log,
        *,
        force_read_only: bool = False,
        discover: bool = False,
    ) -> CodexRunContext | None:
        """Sync the Runner's CODEX_HOME for a Codex run and tell the adapter what to block (epic 0a700664, D4, D6).

        None for any other harness and for a step with a command of its own. Fails closed: a writing agent does not
        run when the operator forbids commands and this Codex has no rules to apply that; without `disabled_tools`
        support, or a readable personal entry, the agent runs without the platform's actions, with a warning."""
        if adapter is None or adapter.id != "codex" or step.get("command"):
            return None
        writes = bool(step.get("can_write")) and not force_read_only and not discover
        async with self._codex_home_lock:
            result = await sync_codex_home(self.data_dir, write_deny=self.policy.write_deny, binary=adapter.binary)
        self._harness_secrets.extend(s for s in result.secrets if s not in self._harness_secrets)
        for warning in result.warnings:
            await emit_log("system", f"⚠ {redact_secrets(warning, self._harness_secrets)}\n")
        if writes and self.policy.write_deny and not result.rules_supported:
            raise AgentFailed(NO_RULES_MESSAGE)
        if not result.mcp_included:
            return CodexRunContext(result.home)
        if discover:
            blocked: tuple[str, ...] = (*LEGACY_BLOCKED_ACTIONS, *IDEA_ACTIONS)
        else:
            blocked = BLOCKED_ACTIONS if step.get("card_job") else LEGACY_BLOCKED_ACTIONS
        return CodexRunContext(result.home, tuple(dict.fromkeys(blocked)))

    @staticmethod
    async def _writable_dirs(
        adapter: HarnessAdapter, step: Mapping[str, Any], cwd: Path, force_read_only: bool
    ) -> list[Path]:
        """Folders outside the worktree a writing agent must reach: the common git dir of a linked worktree, where
        its commits, index and refs live (D5). Only for harnesses that sandbox writes (`codex`); empty otherwise."""
        if adapter.id != "codex" or not step.get("can_write") or force_read_only or step.get("command"):
            return []
        common = await git.common_dir(cwd)
        return [common] if common is not None else []

    def _splits_prompt(self, step: dict[str, Any], adapter: HarnessAdapter | None, prompt: "CardPrompt") -> bool:
        """Whether the fixed part goes to the system prompt (D10, D11): a Claude step without a command of its own,
        whose template has `{system_prompt_flags}`, and with a fixed part."""
        return bool(
            prompt.fixed
            and adapter is not None
            and adapter.id == "claude"
            and not step.get("command")
            and SYSTEM_PROMPT_PLACEHOLDER in self.agent_command
        )

    def _write_system_prompt(self, text: str) -> Path:
        """The fixed part in a private file of the runner's home, outside every worktree (D10); removed by the
        caller when the run ends."""
        folder = self.data_dir / "system-prompts"
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        fd, name = tempfile.mkstemp(dir=folder, prefix="prompt-", suffix=".md")
        path = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path

    async def _run_agent(
        self,
        step: dict[str, Any],
        prompt: str | CardPrompt,
        emit_log: Log,
        *,
        cwd: Path,
        command: str | None = None,
        stderr: list[str] | None = None,
        parser: OutputParser | None = None,
        extra_secrets: Sequence[str] = (),
        force_read_only: bool = False,
    ) -> OutputParser:
        adapter = _resolve_step_adapter(step)
        step_env = agent_env(step) if adapter is None else filter_agent_env(step, adapter.allowed_env_keys)
        # Both parts reach the agent concatenated, fixed first, unless the harness takes them apart (D10).
        joined = prompt.joined() if isinstance(prompt, CardPrompt) else prompt
        # In Claude the fixed part is the system prompt, in a file of the runner's home (D10): the message is the
        # variable part. Whatever else (agy, own command, template without the placeholder) gets both, joined.
        split = isinstance(prompt, CardPrompt) and command is None and self._splits_prompt(step, adapter, prompt)
        message = prompt.variable if isinstance(prompt, CardPrompt) and split else joined
        # A message too large for argv (E2BIG on exec) reaches the agent on stdin; the harness left it out of the
        # command (`claude -p` reads stdin, `agy` refuses it before the exec). `AGENTIC_PROMPT` always carries the
        # whole text, and is empty when that does not fit the environment.
        # A harness that always takes it on stdin (`codex exec -`) gets it there, whatever its size, unless the step
        # runs a command of its own.
        stdin_prompt = prompt_via_stdin(message) or bool(
            adapter is not None and adapter.prompt_on_stdin and not step.get("command")
        )
        # `AGENTIC_*` go last so they win over `agent_env` on a collision.
        env = {
            **step_env,
            "AGENTIC_AGENT_NAME": step["name"],
            "AGENTIC_AGENT_MODEL": step.get("model") or "",
            "AGENTIC_AGENT_EFFORT": step.get("effort") or "",
            "AGENTIC_SKILLS": ",".join(step.get("skills") or []),
            "AGENTIC_PROMPT": "" if prompt_via_stdin(joined) else joined,
            "AGENTIC_CAN_WRITE": "1" if step.get("can_write") and not force_read_only else "0",
        }
        if adapter is not None and adapter.id == "codex" and not step.get("command"):
            # Codex reads its settings from the Runner's own home, never the operator's (D4).
            env["CODEX_HOME"] = str(codex_home_path(self.data_dir))
        # The caller may own the parser, so a cancelled run still reports what it consumed.
        if parser is None:
            parser = (
                AgentOutputParser(cwd)
                if adapter is None
                else adapter.create_parser(cwd, model=step.get("model"))
            )
        # Secrets never reach a log or a failure message (D6). `extra_secrets` carries the other attempt's of a
        # step with a fallback, so neither model's token leaks through the other's logs (epic f80aaa16, D4).
        secrets = [*_step_secrets(step, adapter), *extra_secrets, *self._harness_secrets]
        # The coalescer re-applies redaction to the joined text, covering a secret split across chunks (D12).
        if isinstance(emit_log, LogCoalescer):
            emit_log.set_secrets(secrets)

        async def log(stream: str, chunk: str) -> None:
            await emit_log(stream, redact_secrets(chunk, secrets))

        async def on_output(stream: str, chunk: str) -> None:
            if stream == "stderr":
                # The fallback classifier reads the CLI's stderr through the parser (D3).
                parser.feed_stderr(chunk, secrets)
                if stderr is not None:
                    stderr.append(chunk)
            if stream != "stdout":
                await log(stream, chunk)
            elif (shown := parser.feed(chunk)) is not None:
                await log(stream, shown)

        await log("system", f"▶ Agent '{step['name']}' started\n")
        system_prompt_file: Path | None = None
        try:
            if command is None:
                if adapter is None:
                    command = str(step["command"])
                else:
                    try:
                        if split and isinstance(prompt, CardPrompt):
                            system_prompt_file = self._write_system_prompt(prompt.fixed)
                        harness_context = await self._prepare_harness(
                            adapter, step, log, force_read_only=force_read_only
                        )
                        secrets.extend(s for s in self._harness_secrets if s not in secrets)
                        if isinstance(emit_log, LogCoalescer):
                            emit_log.set_secrets(secrets)
                        command = adapter.build_command(
                            step,
                            message,
                            self.policy,
                            force_read_only=force_read_only,
                            command_override=self._command_override(adapter),
                            system_prompt_file=system_prompt_file,
                            writable_dirs=await self._writable_dirs(adapter, step, cwd, force_read_only),
                            harness_context=harness_context,
                        )
                    except AgentFailed as exc:
                        raise AgentFailed(str(exc), parser) from exc
                    except (ValueError, OSError) as exc:
                        raise AgentFailed(
                            f"Agent '{step['name']}' cannot run: {redact_secrets(str(exc), secrets)}",
                            parser,
                        ) from exc
                    try:
                        self._ensure_adapter_available(adapter)
                    except AgentFailed as exc:
                        raise AgentFailed(str(exc), parser) from exc
            code = await run_streaming(
                command,
                cwd,
                on_output,
                env=env,
                unset_env=RUNNER_CONFIG_ENV,
                stdin_text=message if stdin_prompt else None,
            )
        finally:
            # The file lives only as long as the run: it holds the agent's text, outside the worktree (D10).
            if system_prompt_file is not None:
                system_prompt_file.unlink(missing_ok=True)
        if code == 127 and adapter is not None and not step.get("command") and not adapter.is_available():
            # The shell could not find the CLI: it was removed after the detection and the check before the exec.
            raise AgentFailed(_missing_binary_message(adapter), parser)
        if code != 0:
            raise AgentFailed(
                _codex_login_failure(adapter, parser, f"Agent '{step['name']}' exited with code {code}", secrets),
                parser,
            )
        if parser.is_error:
            raise AgentFailed(
                _codex_login_failure(
                    adapter,
                    parser,
                    f"Agent '{step['name']}' reported an error: {redact_secrets(parser.output[:500], secrets)}",
                    secrets,
                ),
                parser,
            )
        await log("system", f"✔ Agent '{step['name']}' finished\n")
        return parser

    async def _run_step(
        self,
        job_id: str,
        step: dict[str, Any],
        context: str | None,
        build_prompt: PromptBuilder,
        log: Log,
        finish: StepFinisher | None = None,
        *,
        cwd: Path,
        workspace: PlanningWorkspace | None = None,
        force_read_only: bool = False,
        awaits_context: bool = False,
    ) -> str:
        """Runs one step in `cwd` (the job's worktree, or a planning workspace) and reports it; returns its
        final answer or raises. `awaits_context`: a card step that is followed by another, whose finished
        message is kept to be sent again if the connection drops while the cloud composes the next context."""
        # A planning workspace is read-only by contract (issue #456): never trust the caller to say so.
        force_read_only = force_read_only or workspace is not None
        index = step["step_index"]
        warnings: list[dict[str, str]] = []
        tool_flags_in_command = "{tool_flags}" in self.agent_command
        # Discovery walks the disk: off the event loop.
        step = await asyncio.to_thread(apply_skill_rule, step, cwd, warnings, tool_flags_in_command=tool_flags_in_command)
        result: dict[str, Any] = {
            "type": "AGENT_RUN_FINISHED",
            "job_id": job_id,
            "step_index": index,
            "warnings": warnings,
            "skills_called": [],
            "output": "",
        }
        if step.get("agent_run_id"):
            result["agent_run_id"] = step["agent_run_id"]
        await flush_log(log)
        await self.emit({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": index, "started_at": _now()})
        parsers: list[OutputParser] = []
        attempt_parts = _AttemptParts()
        fallback = step.get("fallback") if isinstance(step.get("fallback"), Mapping) else None
        fallback_step = build_fallback_step(step, fallback) if fallback is not None else None
        if fallback_step is not None and "skill_rule" not in step:
            # The primary was not Claude-restricted (other harness or own command), so it has no rule: a Claude
            # fallback still gets it, warning of missing skills only here.
            fallback_step = await asyncio.to_thread(
                apply_skill_rule, fallback_step, cwd, warnings, tool_flags_in_command=tool_flags_in_command
            )
        # Both attempts' secrets are redacted during the whole step (D4): an error of one may quote the other's.
        fallback_secrets = _fallback_secrets(fallback_step) if fallback_step is not None else []
        secrets = [*_step_secrets(step, None), *fallback_secrets]
        try:
            try:
                adapter = _resolve_step_adapter(step)
            except ValueError as exc:
                raise AgentFailed(str(exc)) from exc
            secrets = [*_step_secrets(step, adapter), *fallback_secrets]
            parser: OutputParser = (
                AgentOutputParser(cwd)
                if adapter is None
                else adapter.create_parser(cwd, model=step.get("model"))
            )
            parsers.append(parser)
            read_only = force_read_only or not step.get("can_write")
            attempt_step = step
            primary_logs: _PrimaryLogBuffer | None = None
            primary_log_fn: Log = log
            if fallback_step is not None:
                # `primary_log_fn` hides `LogCoalescer` from `_run_agent`, so set secrets here for cross-chunk
                # redaction during the primary attempt (D12).
                if isinstance(log, LogCoalescer):
                    log.set_secrets(secrets)
                primary_logs = _PrimaryLogBuffer(secrets)

                async def primary_log_fn(stream: str, text: str, _buf: _PrimaryLogBuffer = primary_logs) -> None:
                    _buf.append(text)
                    await log(stream, text)

            try:
                built = build_prompt(step, context, warnings)
                attempt_parts.primary = attempt_parts.current = built.parts
                await self._attempt(
                    step, built.prompt, primary_log_fn, warnings, cwd=cwd, parser=parser,
                    extra_secrets=fallback_secrets, workspace=workspace, force_read_only=force_read_only,
                )
            except AgentFailed as exc:
                if fallback_step is None or (trigger := self._fallback_trigger(exc, secrets)) is None:
                    raise
                # Read-only agents already had the primary's changes reverted by `_attempt`; write agents keep
                # the worktree as is and get the continuation section in the prompt (D4, RF-13).
                attempt_step = fallback_step
                parser = await self._run_fallback(
                    step, fallback_step, exc, trigger, context, build_prompt, log, warnings, parsers, result,
                    attempt_parts, cwd=cwd, secrets=secrets, primary_logs=primary_logs, workspace=workspace,
                    force_read_only=force_read_only,
                )
            if denials := parser.permission_denials:
                restricted = requires_write if read_only else None
                warnings.append({"code": "permission_denied", "detail": format_denials(denials, cwd, restricted)})
                await log("system", f"⛔ Agent '{step['name']}' was denied {len(denials)} action(s)\n")
                if not read_only:
                    # A write agent that was blocked did not finish its work: fail rather than auto-advance.
                    raise AgentFailed(
                        f"Agent '{step['name']}' was denied {len(denials)} action(s); see the permission_denied warning",
                        parser,
                    )
            output = parser.output
            # Feature 039: an error verdict turns into the existing step-failure path before the handoff
            # finisher, so the rest of the chain is skipped and no handoff retry runs (FR-002/003/007).
            try:
                verdict = extract_verdict(output)
            except VerdictError as exc:
                warnings.append({"code": "agent_status_invalid", "detail": str(exc)})
                await log("system", f"⚠ Invalid agent status block: {exc}\n")
            else:
                if verdict is not None:
                    result["outcome"] = verdict.status
                    if verdict.reason is not None:
                        result["outcome_reason"] = verdict.reason
                    if verdict.status == "error":
                        raise AgentFailed(verdict.reason or "Agent declared error", parser)
            # After a fallback, the handoff retry resumes the fallback's own session and harness (D4).
            extra = await finish(attempt_step, parser, warnings, parsers, secrets) if finish is not None else {}
            if "output" in extra:
                output = str(extra.pop("output"))
            result.update(
                extra,
                status="success",
                output=redact_secrets(output, secrets),
                skills_called=parser.skills_called,
            )
            return output
        except asyncio.CancelledError:
            result.update(status="cancelled", error="Job cancelled")
            report = result.get("fallback")
            if isinstance(report, dict) and report["status"] == "failed" and "error" not in report:
                # Cancelled between the primary's failure and the fallback's outcome (e.g. while announcing it):
                # the fallback never failed, so it is reported cancelled too (D4 §3).
                report["status"] = "cancelled"
            raise
        except Exception as exc:
            if isinstance(exc, AgentFailed) and exc.parser is not None:
                result.update(
                    output=redact_secrets(exc.parser.output, secrets),
                    skills_called=exc.parser.skills_called,
                )
            error = redact_secrets(str(exc), secrets)
            report = result.get("fallback")
            if isinstance(report, dict) and report["status"] == "success":
                # The fallback ran but the step still failed after it (denial, error verdict): both reasons (RF-15).
                report.update(status="failed", error=error)
                primary_error = result["primary_attempt"]["error"]
                error = compose_failure(primary_error, fallback_label(report), error)
                result.update(status="failed", error=error)
                raise AgentFailed(error, exc.parser if isinstance(exc, AgentFailed) else None) from exc
            result.update(status="failed", error=error)
            raise
        finally:
            result["finished_at"] = _now()
            if (usage := functools.reduce(merge_usage, (p.usage for p in parsers), None)) is not None:
                # The sizes of the prompt of the attempt that reports this usage (the handoff retry is left out, D8).
                result["usage"] = {**usage, "prompt_parts": attempt_parts.current} if attempt_parts.current else usage
            # The run's logs must reach the cloud before its result (issue #203).
            await flush_log(log)
            if awaits_context and result.get("status") == "success":
                self._awaiting_context[job_id] = result
            await self._report(result)

    async def _attempt(
        self,
        step: dict[str, Any],
        prompt: str | CardPrompt,
        log: Log,
        warnings: list[dict[str, str]],
        *,
        cwd: Path,
        parser: OutputParser,
        extra_secrets: Sequence[str] = (),
        workspace: PlanningWorkspace | None = None,
        force_read_only: bool = False,
    ) -> None:
        """One run of the step's agent; whatever a read-only agent changed is reverted when it ends, success or not.

        In a planning workspace (v16, D4) the snapshot covers every repository folder of it."""
        force_read_only = force_read_only or workspace is not None
        snap: workspace_guard.Snapshot | None = None
        ws_snap: workspace_guard.WorkspaceSnapshot | None = None
        if force_read_only or not step.get("can_write"):
            try:
                if workspace is not None:
                    ws_snap = await workspace_guard.snapshot_workspace(cwd, workspace.folders())
                else:
                    snap = await workspace_guard.snapshot(cwd)
            except workspace_guard.NotAGitRepository as exc:
                raise AgentFailed("Read-only agent requires a git repository") from exc
        try:
            await self._run_agent(
                step, prompt, log, cwd=cwd, parser=parser, extra_secrets=extra_secrets, force_read_only=force_read_only
            )
        finally:
            reverted: list[str] = []
            if ws_snap is not None and workspace is not None:
                reverted = await workspace_guard.restore_workspace(cwd, ws_snap, keep=workspace.folders())
            elif snap is not None:
                reverted = await workspace_guard.restore(cwd, snap)
            if reverted:
                warnings.append({"code": "write_attempt", "detail": "Reverted: " + ", ".join(reverted)})
                await log("system", f"↺ Reverted changes of read-only agent: {', '.join(reverted)}\n")

    @staticmethod
    def _fallback_trigger(exc: AgentFailed, secrets: Sequence[str]) -> FallbackTrigger | None:
        """Why the primary's failure lets the fallback run, or None (conservative classifier, D3)."""
        return classify_failure(parser=exc.parser, error_message=str(exc), exc=exc.__cause__, secrets=secrets)

    async def _run_fallback(
        self,
        step: dict[str, Any],
        fallback_step: dict[str, Any],
        primary_exc: AgentFailed,
        trigger: FallbackTrigger,
        context: str | None,
        build_prompt: PromptBuilder,
        log: Log,
        warnings: list[dict[str, str]],
        parsers: list[OutputParser],
        result: dict[str, Any],
        attempt_parts: _AttemptParts,
        *,
        cwd: Path,
        secrets: Sequence[str],
        primary_logs: _PrimaryLogBuffer | None = None,
        workspace: PlanningWorkspace | None = None,
        force_read_only: bool = False,
    ) -> OutputParser:
        """The step's single fallback attempt after an eligible primary failure (epic f80aaa16, D2/D4).

        It runs in the caller's slot, worktree lock and job, with no timeout of its own. Returns its parser on
        success; otherwise raises `AgentFailed` with both reasons. `result` gets `primary_attempt` and `fallback`.
        """
        force_read_only = force_read_only or workspace is not None
        fallback: Mapping[str, Any] = step["fallback"]
        label = fallback_label(fallback)
        primary_error = redact_secrets(str(primary_exc), secrets)
        primary: dict[str, Any] = {
            "model": step.get("model"),
            "harness": step.get("harness") or "claude",
            "error": primary_error,
            "reason_code": trigger.reason_code,
            "reason_summary": trigger.summary_pt_br,
        }
        if (usage := functools.reduce(merge_usage, (p.usage for p in parsers), None)) is not None:
            primary["usage"] = {**usage, "prompt_parts": attempt_parts.primary} if attempt_parts.primary else usage
        if primary_logs is not None:
            logs_text, logs_truncated = primary_logs.snapshot()
            if logs_text is not None:
                primary["logs"] = logs_text
                primary["logs_truncated"] = logs_truncated
        # From here on the step's `usage` is the fallback's; the primary's travels in `primary_attempt` (D2).
        parsers.clear()
        report: dict[str, Any] = {
            "status": "failed",
            "model": fallback.get("model"),
            "title": fallback.get("title"),
            "harness": fallback_step["harness"],
            "effort": fallback.get("effort"),
        }
        result.update(primary_attempt=primary, fallback=report)

        def unavailable(status: str, detail: str) -> AgentFailed:
            report.update(status=status, error=detail)
            return AgentFailed(compose_failure(primary_error, label, detail), primary_exc.parser)

        await log("system", f"↻ Primary model failed ({trigger.summary_pt_br}); trying fallback model {label} once\n")
        if fallback.get("profile_unavailable"):
            raise unavailable("profile_unavailable", FALLBACK_PROFILE_UNAVAILABLE)
        # The fallback's CLI is only required now, after the primary failed (RF-09, RF-14).
        try:
            adapter = get_adapter(fallback_step["harness"])
            self._ensure_adapter_available(adapter)
        except (ValueError, AgentFailed) as exc:
            raise unavailable(
                "unavailable_harness", _fallback_unavailable_detail(exc, str(fallback_step["harness"]), secrets)
            ) from exc
        # Same logical input as the primary; its warnings (e.g. truncation) were already recorded.
        built = build_prompt(fallback_step, context, [])
        prompt, fallback_parts = built.prompt, built.parts
        if step.get("can_write") and not force_read_only:
            prompt = (
                prompt.with_variable(FALLBACK_CONTINUATION_INSTRUCTION)
                if isinstance(prompt, CardPrompt)
                else f"{prompt}\n\n{FALLBACK_CONTINUATION_INSTRUCTION}"
            )
            if fallback_parts is not None:
                # The continuation is one more fixed instruction, without the separator (D8).
                fallback_parts = {
                    **fallback_parts, "instructions": fallback_parts["instructions"] + len(FALLBACK_CONTINUATION_INSTRUCTION)
                }
        attempt_parts.current = fallback_parts
        parser = adapter.create_parser(cwd, model=fallback_step.get("model"))
        parsers.append(parser)
        try:
            await self._attempt(
                fallback_step, prompt, log, warnings, cwd=cwd, parser=parser, extra_secrets=secrets,
                workspace=workspace, force_read_only=force_read_only,
            )
        except asyncio.CancelledError:
            # Cancelled by hand during the fallback: the step ends as cancelled, never with another attempt.
            report["status"] = "cancelled"
            raise
        except Exception as exc:
            detail = redact_secrets(str(exc), secrets)
            report.update(status="failed", error=detail)
            raise AgentFailed(compose_failure(primary_error, label, detail), parser) from exc
        report["status"] = "success"
        return parser

    async def _retry_handoff(
        self,
        step: dict[str, Any],
        session_id: str,
        reason: str,
        cwd: Path,
        log: Log,
        parsers: list[OutputParser],
        extra_secrets: Sequence[str] = (),
        produce: dict[str, Any] | None = None,
    ) -> OutputParser:
        """One read-only `--resume` turn to repair an invalid `<handoff>` block without modifying the worktree.

        `extra_secrets` are the step's other secrets (the other attempt's, D4), redacted from the retry too."""
        adapter = get_adapter(str(step.get("harness") or "claude"))
        secrets = [*_step_secrets(step, adapter), *extra_secrets]
        prompt = build_handoff_retry_prompt(reason, produce)
        try:
            harness_context = await self._prepare_harness(adapter, step, log, force_read_only=True)
            secrets.extend(s for s in self._harness_secrets if s not in secrets)
            command = adapter.build_command(
                step,
                prompt,
                self.policy,
                session_id=session_id,
                force_read_only=True,
                command_override=self._command_override(adapter),
                harness_context=harness_context,
            )
        except (ValueError, OSError) as exc:
            raise AgentFailed(f"Agent '{step['name']}' cannot run: {redact_secrets(str(exc), secrets)}") from exc
        self._ensure_adapter_available(adapter)
        try:
            snap = await workspace_guard.snapshot(cwd)
        except workspace_guard.NotAGitRepository as exc:
            raise AgentFailed("Handoff retry requires a git repository") from exc
        stderr: list[str] = []
        retry_parser = adapter.create_parser(cwd, model=step.get("model"))
        parsers.append(retry_parser)
        read_only_step = {**step, "can_write": False}
        try:
            await self._run_agent(
                read_only_step,
                prompt,
                log,
                cwd=cwd,
                command=command,
                stderr=stderr,
                parser=retry_parser,
                extra_secrets=extra_secrets,
            )
        except AgentFailed as exc:
            if adapter.is_session_not_found("".join(stderr), exc.parser, session_id):
                raise SessionNotFound(f"Session {session_id} not found", exc.parser) from exc
            raise
        finally:
            reverted = await workspace_guard.restore(cwd, snap)
            if reverted:
                await log("system", f"↺ Reverted changes of handoff retry: {', '.join(reverted)}\n")
        if adapter.is_session_not_found("".join(stderr), retry_parser, session_id):
            raise SessionNotFound(f"Session {session_id} not found", retry_parser)
        if denials := retry_parser.permission_denials:
            await log("system", f"⛔ {format_denials(denials, cwd, requires_write)}\n")
        return retry_parser

    @staticmethod
    async def collect_system_refs(job: dict[str, Any], cwd: Path) -> dict[str, Any]:
        """What the column committed, from git and `gh` (epic 3d19367b, D2): `files` changed since the base
        branch, `commits` and the branch's `pr_url`; keys without a value are left out. Uncommitted changes and
        `.agentic-tmp/` never count. Raises GitError when the base branch cannot be compared."""
        base = job["base_branch"]
        await git.fetch_base(cwd, base)
        since = await git.merge_base(cwd, base)
        files = await git.changed_files(cwd, since)
        commits = await git.commits_since(cwd, since)
        pr_url = await github.pull_request_url(cwd, job["branch_name"])
        refs: dict[str, Any] = {}
        if files:
            refs["files"] = [{"access": "changed", **entry} for entry in files]
        if commits:
            refs["commits"] = [{"sha": sha} for sha in commits]
        if pr_url:
            refs["pr_url"] = pr_url
        return refs

    @staticmethod
    def _handoff_warning(
        warnings: list[dict[str, str]], code: str, detail: str, reason: str | None = None
    ) -> None:
        warning = {"code": code, "detail": detail, **({"reason": reason} if reason else {})}
        if warning not in warnings:
            warnings.append(warning)

    @staticmethod
    async def _ref_problems(extracted: ExtractedHandoff, cwd: Path, system_refs: dict[str, Any] | None) -> list[RefProblem]:
        """Why the agent's references cannot be kept: their format, else their existence in the repository.

        A path must be tracked by git at the end of the column or appear as removed/renamed in the system's
        survey (D4, RF-11). When git cannot list the files the check is `unverifiable` and nothing is asked
        of the agent."""
        if extracted.problems:
            return extracted.problems
        if extracted.refs is None or not extracted.refs["files"]:
            return []
        try:
            tracked = await git.tracked_files(cwd)
        except Exception as exc:  # noqa: BLE001 - an unverifiable reference is dropped, never fails the column
            logger.warning("Tracked files not listed to check handoff references: %s", exc)
            return [
                RefProblem(
                    "unverifiable",
                    "files",
                    "files",
                    "the tracked files could not be listed",
                    "não foi possível listar os arquivos versionados do repositório",
                )
            ]
        return check_existence(extracted.refs, tracked, removed_paths(system_refs))

    async def _finish_handoff(
        self,
        cwd: Path,
        log: Log,
        collected: dict[str, Any],
        step: dict[str, Any],
        parser: OutputParser,
        warnings: list[dict[str, str]],
        parsers: list[OutputParser],
        step_secrets: Sequence[str],
        produce: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Extracts the producing step's `<handoff>` and checks the agent's references, with at most one read-only
        `--resume` retry that fixes the text and the references together (D4, RF-12).

        Text that stays invalid is forwarded as `handoff=None` + `handoff_unparsed`. Invalid references that
        persist, or that cannot be retried, are dropped from an otherwise valid handoff with the
        `handoff_refs_discarded` warning; they never fail the column (RF-13)."""
        adapter = _resolve_step_adapter(step)
        # Both attempts' secrets, not only this step's: the coalescer keeps the last list it was given (D4).
        secrets = [*_step_secrets(step, adapter), *step_secrets]
        system_refs = collected.get("refs")
        text_reason: str | None = None
        extracted: ExtractedHandoff | None = None
        try:
            extracted = extract_handoff(parser.output, produce)
        except HandoffError as exc:
            text_reason = str(exc)
        problems = [] if extracted is None else await self._ref_problems(extracted, cwd, system_refs)
        if extracted is not None and not problems:
            return self._accept_handoff(extracted, warnings)

        retry_reason = text_reason or f"invalid references: {describe_problems(problems)}"
        retried = False
        retry_extracted: ExtractedHandoff | None = None
        retry_problems: list[RefProblem] = []
        last_reason = text_reason or ""
        session_id = parser.session_id
        can_resume = (
            bool(session_id)
            and adapter is not None
            and adapter.supports_resume(step, command_override=self._command_override(adapter))
        )
        if can_resume and not (extracted is not None and problems[0].kind == "unverifiable"):
            assert session_id is not None
            if text_reason is not None:
                await log(
                    "system",
                    f"↻ Invalid handoff ({redact_secrets(text_reason, secrets)}); retrying once with --resume (read-only)\n",
                )
            else:
                await log(
                    "system",
                    f"↻ Referências do agente inválidas ({redact_secrets(describe_problems(problems, portuguese=True), secrets)}); "
                    "nova tentativa única com --resume (somente leitura)\n",
                )
            try:
                retry_parser = await self._retry_handoff(
                    step, session_id, retry_reason, cwd, log, parsers, extra_secrets=step_secrets, produce=produce
                )
            except SessionNotFound:
                await log("system", f"Session {session_id} not found; skipping handoff retry\n")
            except AgentFailed as exc:
                await log(
                    "system",
                    f"Handoff retry failed ({redact_secrets(str(exc), secrets)}); keeping original answer\n",
                )
            else:
                retried = True
                try:
                    retry_extracted = extract_handoff(retry_parser.output, produce)
                except HandoffError as retry_exc:
                    last_reason = str(retry_exc)
                else:
                    retry_problems = await self._ref_problems(retry_extracted, cwd, system_refs)

        if extracted is None:
            # The text was the problem: the retry's valid text is kept, its invalid references are not (no 2nd try).
            if retry_extracted is None:
                self._handoff_warning(warnings, "handoff_unparsed", redact_secrets(last_reason, secrets))
                return {"handoff": None}
            self._handoff_warning(warnings, "handoff_retried", redact_secrets(text_reason or "", secrets))
            if retry_problems:
                self._discard_refs(retry_problems, warnings, secrets, retried=True)
                retry_extracted = ExtractedHandoff(retry_extracted.content, warnings=retry_extracted.warnings)
                await log("system", "⚠ Referências do agente descartadas após a nova tentativa\n")
            result = self._accept_handoff(retry_extracted, warnings)
            result["output"] = self._combined_output(parser, retry_extracted)
            return result

        # The text was fine, only the references were not.
        if retry_extracted is not None and not retry_problems:
            self._handoff_warning(warnings, "handoff_retried", redact_secrets(retry_reason, secrets))
            result = self._accept_handoff(retry_extracted, warnings)
            result["output"] = self._combined_output(parser, retry_extracted)
            return result
        self._discard_refs(retry_problems or problems, warnings, secrets, retried=retried)
        await log("system", "⚠ Referências do agente descartadas; o handoff segue só com o texto e as referências do sistema\n")
        return self._accept_handoff(ExtractedHandoff(extracted.content, warnings=extracted.warnings), warnings)

    @staticmethod
    def _combined_output(parser: OutputParser, extracted: ExtractedHandoff) -> str:
        return f"{parser.output}\n\n<handoff>{json.dumps(extracted.payload(), ensure_ascii=False)}</handoff>"

    def _accept_handoff(self, extracted: ExtractedHandoff, warnings: list[dict[str, str]]) -> dict[str, Any]:
        if extracted.truncated and extracted.refs:
            self._handoff_warning(
                warnings,
                HANDOFF_NOTE_TRUNCATED,
                "Notas das referências acima de 200 caracteres foram cortadas em 200.",
            )
        for warning in extracted.warnings:
            self._handoff_warning(warnings, warning["code"], warning["detail"])
        return {"handoff": extracted.payload()}

    def _discard_refs(
        self, problems: list[RefProblem], warnings: list[dict[str, str]], secrets: Sequence[str], *, retried: bool
    ) -> None:
        """The `handoff_refs_discarded` warning (pt-BR, D12): what was wrong and why they were dropped."""
        why = {
            "format": "formato inválido",
            "existence": "arquivo inexistente ou não versionado",
            "unverifiable": "existência não verificável",
        }.get(problems[0].kind, problems[0].kind)
        outcome = (
            "o problema persistiu após a nova tentativa"
            if retried
            else "não havia como pedir correção ao agente"
            if problems[0].kind != "unverifiable"
            else "não foi possível conferir"
        )
        detail = f"Referências do agente descartadas ({why}; {outcome}): {describe_problems(problems, portuguese=True)}"
        self._handoff_warning(
            warnings, "handoff_refs_discarded", redact_secrets(detail, secrets), reason=problems[0].kind
        )

    def _handoff_finisher(
        self, job: dict[str, Any], cwd: Path, log: Log, collected: dict[str, Any] | None = None
    ) -> StepFinisher | None:
        """For a producing column: extracts the last step's `<handoff>`, retrying once read-only via `--resume`
        if needed, or forwards `handoff=None` with `handoff_unparsed` so the backend can normalize it.

        Also surveys the system references once, when the last step ends well, into `collected["refs"]` (for
        JOB_FINISHED); a failure only adds the `handoff_system_refs_failed` warning (D2, RNF-01)."""
        if not any(job_step_produce(job, s) for s in job.get("steps") or []):
            return None
        collected = collected if collected is not None else {}

        async def finish(
            step: dict[str, Any],
            parser: OutputParser,
            warnings: list[dict[str, str]],
            parsers: list[OutputParser],
            step_secrets: Sequence[str],
        ) -> dict[str, Any]:
            produce = job_step_produce(job, step)
            if produce is None:
                return {}
            # Each producing step surveys the system references when it ends: they travel with its own handoff (D12).
            collected.pop("refs", None)
            try:
                collected["refs"] = await self.collect_system_refs(job, cwd)
            except Exception as exc:  # noqa: BLE001 - a survey failure never fails the column
                detail = redact_secrets(str(exc), step_secrets)
                logger.warning("System references of job %s not collected: %s", job.get("job_id"), detail)
                warnings.append({"code": "handoff_system_refs_failed", "detail": detail})
                await log("system", f"⚠ Referências do sistema não levantadas: {detail}\n")
            extra = await self._finish_handoff(cwd, log, collected, step, parser, warnings, parsers, step_secrets, produce)
            if collected.get("refs") is not None:
                extra = {**extra, "handoff_system_refs": collected["refs"]}
            return extra

        return finish

    async def _run_steps(
        self,
        job: dict[str, Any],
        build_prompt: PromptBuilder,
        log: Log,
        finish: StepFinisher | None = None,
        *,
        cwd: Path,
        workspace: PlanningWorkspace | None = None,
        force_read_only: bool = False,
        step_context: bool = False,
    ) -> str:
        """Runs the job's steps in order. A card job (`step_context`, protocol 23) starts with the context of the
        dispatch and, after each step but the last, waits for the context the cloud composes for the next one:
        the finished step's handoff is already saved by then (epic 04edd5a0, D5, D7)."""
        job_id = str(job["job_id"])
        context: str | None = job.get("context_text") if step_context else None
        notices: list[dict[str, Any]] = (job.get("platform_notices") or []) if step_context else []
        steps = job["steps"]
        output = ""
        for position, step in enumerate(steps):
            has_next = step_context and position < len(steps) - 1
            output = await self._run_step(
                job_id,
                {**step, "platform_notices": notices} if notices else step,
                context,
                build_prompt,
                log,
                finish,
                cwd=cwd,
                workspace=workspace,
                force_read_only=force_read_only,
                awaits_context=has_next,
            )
            if has_next:
                try:
                    context, notices = await self._wait_step_context(job_id, steps[position + 1])
                finally:
                    self._awaiting_context.pop(job_id, None)
        return output

    # ---------- card jobs ----------

    @staticmethod
    async def _prepare_worktree(worktrees: JobWorktrees, job: dict[str, Any], path: Path, log: Log) -> None:
        """Runs the project's setup command if needed (feature 028, US4): inside the job's slot and worktree
        lock, outside the `origin_lock`, before JOB_STARTED. A failure ends the job before any agent."""
        await worktrees.prepare(path, job.get("setup_command"), log)

    async def _supersede(self, job_id: str, older: Sequence[asyncio.Task[None]]) -> None:
        """Cancels the card's older jobs and waits for them to leave, so two jobs of a card never run at once
        nor hold two slots (AD-160). A job already being cancelled (JOB_CANCEL) is only waited for."""
        pending = [task for task in older if not task.done()]
        if not pending:
            return
        for task in pending:
            if not task.cancelling():
                logger.info("Job %s supersedes %s of the same card: cancelling it", job_id, task.get_name())
                task.cancel()
        _, left = await asyncio.wait(pending, timeout=self.supersede_timeout)
        if left:
            logger.warning(
                "Job %s goes on while %s of the same card did not end within %.0f s",
                job_id, ", ".join(task.get_name() for task in left), self.supersede_timeout,
            )

    async def run_card_job(self, job: dict[str, Any], supersedes: Sequence[asyncio.Task[None]] = ()) -> None:
        task_id, job_id = job["task_id"], job["job_id"]
        # Marks every step as a card job's, so the harnesses deny the fixed blocks even when the backend did not
        # send `restricted`; the fallback copies the step and inherits the mark (epic 1cc2aba3, D5, D18).
        job = {**job, "steps": [{**step, "card_job": True} for step in job["steps"]]}

        log = LogCoalescer(self.emit, {"task_id": task_id, "job_id": job_id})

        result: dict[str, Any] = {"type": "JOB_FINISHED", "task_id": task_id, "job_id": job_id}
        collected: dict[str, Any] = {}  # the system references the producing step surveyed (sent with its handoff)
        clone: Path | None = None
        self._step_contexts[str(job_id)] = asyncio.Queue()
        try:
            await self._supersede(str(job_id), supersedes)
            # Order of contracts/runner-protocol.md: slot -> clone -> worktree lock -> worktree -> JOB_STARTED -> steps.
            # The clone is resolved inside the slot so jobs keep their dispatch order (a first prune takes time).
            async with self.slots:
                worktrees = await self._project_worktrees(job)
                clone = worktrees.origin
                await self._note_partial_clone(clone, log)
                path = worktrees.card_path(str(task_id))
                async with worktrees.lock(path):
                    await worktrees.ensure_card_worktree(str(task_id), job["branch_name"], job["base_branch"], log)
                    await self._prepare_worktree(worktrees, job, path, log)
                    await log.flush()
                    await self.emit({"type": "JOB_STARTED", "task_id": task_id, "job_id": job_id})
                    result.update(await self._card_actions(job, path, log))
                    await self._run_steps(
                        job,
                        lambda step, chained, warnings: build_card_prompt_with_parts(job, step, chained, warnings),
                        log,
                        self._handoff_finisher(job, path, log, collected),
                        cwd=path,
                        step_context=True,
                    )
                    result.update(
                        status="success",
                        commit_hash=await git.head_commit(path),
                        summary=f"{len(job['steps'])} agent(s) completed in column {column_label(job)}",
                    )
        except asyncio.CancelledError:
            result.update(status="cancelled", summary="Job cancelled")
        except RepositoryError as exc:
            await log("stderr", f"✖ {exc}\n")
            if await self._clone_missing(job, exc):
                result["error_code"] = "clone_missing"
            result.update(status="failed", error=str(exc))
        except BuiltinActionError as exc:
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc), error_code=exc.code)
        except Exception as exc:  # noqa: BLE001 - any failure is reported to the control plane
            logger.exception("Job %s failed", job_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        # Everything logged before the result, including the error/cancel reasons above (issue #203).
        await log.flush()
        self._log_finished(result, job_target(job))
        self._step_contexts.pop(str(job_id), None)
        self._awaiting_context.pop(str(job_id), None)
        await self._report(result)
        self._clone_used(job, clone)

    async def _card_actions(self, job: dict[str, Any], path: Path, log: Log) -> dict[str, Any]:
        """The column's built-in actions, before its agents: `ensure_pull_request`, then `merge_pull_request`
        (final column of an epic card with a feature branch, research R9). Returns the JOB_FINISHED fields."""
        actions = job.get("actions", [])
        branch, base = job["branch_name"], job["base_branch"]
        title = job["title"]
        body = build_pr_body(job.get("description") or "", job.get("github_issue_number"))
        out: dict[str, Any] = {}
        try:
            if "ensure_pull_request" in actions:
                out["pr_url"] = await github.ensure_pull_request(path, branch, base, title, body)
                await log("system", f"Pull request: {out['pr_url']}\n")
            if "merge_pull_request" in actions:
                url = await github.merge_pull_request(path, branch, base, title, body)
                if url is None:
                    await log("system", f"Nada a mergear em {base}: o branch não tem commits novos\n")
                else:
                    out.update(pr_url=url, pr_merged=True)
                    await log("system", f"Pull request mergeado em {base}: {url}\n")
                    epic = job.get("epic") or {}
                    feature_branch = epic.get("feature_branch")
                    if feature_branch and base == feature_branch:
                        await self._sync_feature_pr_body(path, feature_branch, epic.get("feature_pr_body"), log)
        except github.MergeConflictError as exc:
            raise BuiltinActionError("merge_conflict", str(exc)) from exc
        except github.GitHubError as exc:
            raise BuiltinActionError("pr_failed", str(exc)) from exc
        return out

    # ---------- epic jobs (feature 029) ----------

    async def run_epic_job(self, job: dict[str, Any]) -> None:
        """One action on the epic's feature branch, in the epic's worktree (contracts/runner-protocol.md).

        `prepare`, `update_adrs` and `generate_cards` take a slot and hold the worktree's lock, like card
        jobs. Any git or gh failure ends the job as failed with the reason.
        """
        epic_id, job_id, action = job["epic_id"], job["job_id"], job.get("action")

        log = LogCoalescer(self.emit, {"epic_id": epic_id, "job_id": job_id})
        # Principal and fallback credentials, redacted from the final error handling too (RNF-01).
        job_secrets = _job_secrets(job)
        log.set_secrets(job_secrets)

        handlers: dict[str, Callable[[dict[str, Any], Path, Log], Awaitable[dict[str, Any]]]] = {
            "prepare": self._epic_prepare,
            "update_adrs": self._epic_update_adrs,
        }
        result: dict[str, Any] = {"type": "EPIC_FINISHED", "epic_id": epic_id, "job_id": job_id, "action": action}
        clone: Path | None = None
        workspace_repos: list[WorkspaceRepository] = []
        try:
            if action == "generate_cards":
                # D14: card generation reads all affected repositories in a detached, read-only workspace
                # without running setup commands.
                async with self.slots:
                    workspace, workspace_repos = await self._epic_workspace(job)
                    async with workspace.turn(workspace_repos):
                        await workspace.prepare(workspace_repos, log)
                        output = await self._run_steps(
                            job,
                            lambda step, chained, warnings: BuiltPrompt(build_card_generation_prompt(job, step)),
                            log,
                            cwd=workspace.path,
                            workspace=workspace,
                            force_read_only=True,
                        )
                        result["output"] = output
            elif action == "comment_adrs":
                # "Publicar de novo" (epic 3d2480e6, D5): only upserts the PR comment through `gh`; no worktree is
                # created and no setup command runs. The epic's worktree lock still serialises it with the epic's
                # other jobs.
                async with self.slots:
                    worktrees = await self._project_worktrees(job)
                    clone = worktrees.origin
                    await self._note_partial_clone(clone, log)
                    async with worktrees.lock(worktrees.epic_path(str(epic_id))):
                        result.update(await self._sync_adr_comment(job, clone, job.get("pr_url"), log))
            else:
                handler = handlers.get(str(action))
                if handler is None:
                    raise EpicJobError(f"Ação de épico ainda não suportada por este runner: {action}")
                async with self.slots:
                    worktrees = await self._project_worktrees(job)
                    clone = worktrees.origin
                    await self._note_partial_clone(clone, log)
                    path = worktrees.epic_path(str(epic_id))
                    if job.get("repository_label"):
                        # One job per affected repository (epic 1e9a218d, D12): the log names the one being prepared.
                        await log(
                            "system",
                            f"Repositório {job['repository_label']}: branch {job['feature_branch']} "
                            f"a partir de {job['base_branch']}\n",
                        )
                    async with worktrees.lock(path):
                        await worktrees.ensure_epic_worktree(str(epic_id), job["feature_branch"], job["base_branch"], log)
                        result.update(await handler(job, path, log))
            result["status"] = "success"
        except asyncio.CancelledError:
            result.update(status="cancelled", error="Job cancelled")
        except RepositoryError as exc:
            await log("stderr", f"✖ {redact_secrets(str(exc), job_secrets)}\n")
            missing = exc.reason is not None if exc.reported else await self._clone_missing(job, exc)
            if missing:
                result["error_code"] = "clone_missing"
            result.update(status="failed", error=redact_secrets(str(exc), job_secrets))
        except Exception as exc:  # noqa: BLE001 - any failure is reported to the control plane
            logger.exception("Epic job %s (%s) failed", job_id, action)
            await log("stderr", f"✖ {redact_secrets(str(exc), job_secrets)}\n")
            result.update(status="failed", error=redact_secrets(str(exc), job_secrets))
        await log.flush()
        self._log_finished(result, job_target(job))
        await self._report(result)
        if workspace_repos:
            for repo in workspace_repos:
                self.on_clone_used(repo.repository_id, repo.origin)
        else:
            self._clone_used(job, clone)

    @staticmethod
    def _adr_files(job: dict[str, Any]) -> list[tuple[str, str]]:
        return [(str(adr["path"]), str(adr["content"])) for adr in job.get("adrs") or []]

    async def _sync_feature_pr_body(self, path: Path, branch: str | None, body: str | None, log: Log) -> None:
        """Updates the epic feature PR body best-effort; a failure warns and never aborts the job."""
        if not branch or not body:
            return
        try:
            await github.edit_pull_request_body(path, branch, body)
        except github.GitHubError as exc:
            logger.warning("Failed to sync feature PR body for %s: %s", branch, exc)
            await log("stderr", f"Aviso: não foi possível atualizar o corpo do PR de {branch}: {exc}\n")

    async def _epic_prepare(self, job: dict[str, Any], path: Path, log: Log) -> dict[str, Any]:
        """Feature branch with the approved ADRs, pushed, and a draft PR to the base branch.

        With ADR writing off (epic 3d2480e6, D3) no ADR file is written: the branch starts with an empty commit
        and the ADRs go in the PR's single comment."""
        branch, base = job["feature_branch"], job["base_branch"]
        writes = job.get("write_adrs", True) is not False
        message = job.get("commit_message") or "docs(adr): decisões técnicas do épico"
        if writes and await git.write_files_and_commit(path, self._adr_files(job), message):
            await log("system", f"ADRs gravadas e commitadas: {len(job.get('adrs') or [])}\n")
        elif await git.branch_exists(path, f"origin/{base}") and await git.commits_ahead(path, f"origin/{base}") == 0:
            # A PR needs a commit beyond the base: an epic without ADRs starts with an empty one.
            await git.commit_empty(path, message)
            await log("system", "Nenhuma ADR a gravar; commit vazio para abrir o PR\n")
        await git.push(path, branch)
        await log("system", f"Branch {branch} enviado para o origin\n")
        pr = job.get("pr") or {}
        url = await github.ensure_pull_request(
            path, branch, base, pr.get("title") or branch, pr.get("body") or "", draft=True
        )
        await self._sync_feature_pr_body(path, branch, pr.get("body"), log)
        await log("system", f"Pull request: {url}\n")
        return {"pr_url": url, "pr_state": "open", **await self._sync_adr_comment(job, path, url, log)}

    async def _epic_update_adrs(self, job: dict[str, Any], path: Path, log: Log) -> dict[str, Any]:
        """The re-approved ADRs on the feature branch: committed and pushed only when something changed. With ADR
        writing off, nothing is committed: the PR's single ADR comment is updated instead."""
        branch = job["feature_branch"]
        await git.pull_ff_only(path, branch)
        message = job.get("commit_message") or "docs(adr): atualiza decisões técnicas do épico"
        comment_only = job.get("write_adrs", True) is False
        if comment_only:
            await log("system", "ADRs sem arquivos: nada a commitar\n")
        elif await git.write_files_and_commit(path, self._adr_files(job), message):
            await git.push(path, branch)
            await log("system", "ADRs atualizadas e enviadas\n")
        else:
            await log("system", "ADRs sem mudanças; nada a commitar\n")
        pr = job.get("pr") or {}
        await self._sync_feature_pr_body(path, branch, pr.get("body"), log)
        if comment_only:
            return await self._sync_adr_comment(job, path, await github.pull_request_url(path, branch), log)
        return {}

    async def _sync_adr_comment(self, job: dict[str, Any], path: Path, pr_url: str | None, log: Log) -> dict[str, Any]:
        """Publishes, updates or removes the PR's single ADR comment (ADR writing off, epic 3d2480e6, D3, D4).

        Never fails the job: an error becomes `adr_comment_status = "failed"` with a message in pt-BR, and the
        epic goes on. Nothing is published partially."""
        if job.get("write_adrs", True) is not False:
            return {}
        body, comment_id = job.get("adr_comment"), job.get("adr_comment_id")
        try:
            if body:
                if not pr_url:
                    raise github.GitHubError("o PR da branch não foi encontrado")
                comment = await github.upsert_adr_comment(path, pr_url, body, comment_id)
                await log("system", f"Comentário de ADRs publicado: {comment.url}\n")
                return {"adr_comment_status": "published", "adr_comment_id": comment.id, "adr_comment_url": comment.url}
            if comment_id is not None:
                await github.delete_adr_comment(path, int(comment_id))
                await log("system", "Comentário de ADRs removido: não há mais ADRs aplicáveis\n")
                return {"adr_comment_status": "deleted"}
            return {"adr_comment_status": "skipped"}
        except github.CommentTooLargeError as exc:
            error = (
                f"O comentário de ADRs excede o limite de {github.MAX_GITHUB_COMMENT_CHARS:,} caracteres do GitHub "
                f"e não foi publicado ({exc})"
            ).replace(",", ".")
        except (github.GitHubError, OSError) as exc:
            error = f"Não foi possível publicar o comentário de ADRs no PR: {exc}"
        await log("stderr", f"Aviso: {error}\n")
        return {"adr_comment_status": "failed", "adr_comment_error": error[:2000]}

    # ---------- discover turns ----------

    def _workspace_of(self, project_id: str) -> PlanningWorkspace:
        return self._cached_workspace(
            _discover_workspace_key(project_id), lambda: discover_workspace_path(self.data_dir, project_id)
        )

    def _cached_workspace(self, key: str, path: Callable[[], Path]) -> PlanningWorkspace:
        """The only writer of `_workspaces`: the entry of `key`, created on first use (issue #456)."""
        workspace = self._workspaces.get(key)
        if workspace is None:
            workspace = self._workspaces[key] = PlanningWorkspace(path())
        return workspace

    async def _resolve_workspace_repositories(
        self, job: dict[str, Any], requested: list[dict[str, str]]
    ) -> list[WorkspaceRepository]:
        """Validates workspace folders and resolves every clone before a planning turn or card generation starts.

        Fails naming each repository whose clone is missing or unusable, and reports each one to the cloud (D6)."""
        seen: set[str] = set()
        for repo in requested:
            folder = repo["folder"]
            if not valid_folder(folder) or folder.lower() in seen:
                raise RepositoryError(f"Pasta inválida ou repetida no workspace: {folder!r} ({repo['label']})")
            seen.add(folder.lower())
        resolved: list[WorkspaceRepository] = []
        failures: list[tuple[dict[str, str], str, RepositoryError]] = []
        for repo in requested:
            try:
                repository_id = canonical_repository_id(repo["repository_id"])
            except ValueError as exc:
                raise RepositoryError(f"repository_id inválido no turno: {repo['repository_id']!r}") from exc
            try:
                # Pass job_id so each resolved (possibly renamed) clone replaces only its own entry in `_clone_of`.
                origin = await self.resolve_clone({"job_id": job.get("job_id"), "repo_url": repo["repo_url"]})
            except RepositoryError as exc:
                failures.append((repo, repository_id, exc))
                continue
            resolved.append(
                WorkspaceRepository(
                    repository_id=repository_id,
                    repo_url=repo["repo_url"],
                    ref=repo["base_branch"],
                    label=repo["label"],
                    folder=repo["folder"],
                    origin=origin,
                )
            )
        if failures:
            reason: str | None = None
            for repo, repository_id, failure in failures:
                if failure.reason is not None:
                    reason = reason or failure.reason
                    await self.on_clone_missing(repository_id, repo["repo_url"], failure.reason, failure.path)
            raise RepositoryError(
                "; ".join(f"Clone de {repo['label']} indisponível: {failure}" for repo, _, failure in failures),
                reason=reason,
                path=failures[0][2].path,
                reported=True,
            )
        return resolved

    async def _epic_workspace(self, job: dict[str, Any]) -> tuple[PlanningWorkspace, list[WorkspaceRepository]]:
        """The epic's read-only card generation workspace at `workspaces/<project_id>/epics/<epic_id>/` (D14)."""
        raw_project = job.get("project_id") or job.get("repository_id")
        try:
            project_id = canonical_project_id(raw_project)
        except ValueError as exc:
            raise RepositoryError(f"project_id inválido no job de épico: {raw_project!r}") from exc
        try:
            path = epic_workspace_path(self.data_dir, project_id, job.get("epic_id"))
        except ValueError as exc:
            raise RepositoryError(str(exc)) from exc
        requested = _workspace_repositories(job, fallback_ref=str(job.get("feature_branch") or ""))
        resolved = await self._resolve_workspace_repositories(job, requested)
        workspace = self._cached_workspace(_epic_workspace_key(project_id, path.name), lambda: path)
        return workspace, resolved

    async def _discover_workspace(self, job: dict[str, Any]) -> tuple[PlanningWorkspace, list[WorkspaceRepository]]:
        """The project's planning workspace and its repositories, each with its clone under the root (D4, D10)."""
        raw_project = job.get("project_id") or job.get("repository_id")
        try:
            project_id = canonical_project_id(raw_project)
        except ValueError as exc:
            raise RepositoryError(f"project_id inválido no turno: {raw_project!r}") from exc
        resolved = await self._resolve_workspace_repositories(job, discover_repositories(job))
        workspace = self._workspace_of(project_id)
        # The single-repository worktrees of older runners go away on the first free mount (D4).
        legacy = {project_worktrees_root(self.data_dir, project_id) / "discover"}
        legacy |= {repository_worktrees_root(self.data_dir, r.repository_id) / "discover" for r in resolved}
        workspace.legacy = sorted(legacy)
        return workspace, resolved

    async def _discover_attempt(
        self,
        job: dict[str, Any],
        workspace: PlanningWorkspace,
        session_id: str | None,
        log: Log,
        parsers: list[OutputParser],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Sequence[str] = (),
    ) -> OutputParser:
        """One run of the discover agent, read-only: whatever it changes in the workspace is reverted.

        Its parser is appended to `parsers` before it runs, so the turn reports the usage of every attempt.
        """
        cwd = workspace.path
        step = step_override if step_override is not None else job["step"]
        prompt = build_discover_prompt(job, with_context=session_id is None)
        try:
            adapter = _resolve_step_adapter(step)
        except ValueError as exc:
            raise AgentFailed(str(exc)) from exc
        secrets = [*_step_secrets(step, adapter), *extra_secrets]
        if adapter is None:
            command = str(step["command"])
            parser: OutputParser = AgentOutputParser(cwd)
        else:
            try:
                harness_context = await self._prepare_harness(adapter, step, log, force_read_only=True, discover=True)
                secrets.extend(s for s in self._harness_secrets if s not in secrets)
                command = adapter.build_command(
                    step,
                    prompt,
                    self.policy,
                    session_id=session_id,
                    force_read_only=True,
                    discover=True,
                    command_override=self._command_override(adapter, discover=True),
                    harness_context=harness_context,
                )
            except (ValueError, OSError) as exc:
                raise AgentFailed(f"Agent '{step['name']}' cannot run: {redact_secrets(str(exc), secrets)}") from exc
            self._ensure_adapter_available(adapter, discover=True)
            parser = adapter.create_parser(cwd, model=step.get("model"))
        try:
            snap = await workspace_guard.snapshot_workspace(cwd, workspace.folders())
        except workspace_guard.NotAGitRepository as exc:
            raise AgentFailed(f"A worktree of the discover workspace is not a git repository: {exc}") from exc
        stderr: list[str] = []
        parsers.append(parser)
        try:
            await self._run_agent(
                step,
                prompt,
                log,
                cwd=cwd,
                command=command,
                stderr=stderr,
                parser=parser,
                extra_secrets=extra_secrets,
                force_read_only=True,
            )
        except AgentFailed as exc:
            if adapter is not None and adapter.is_session_not_found("".join(stderr), exc.parser, session_id):
                raise SessionNotFound(f"Session {session_id} not found", exc.parser) from exc
            raise
        finally:
            # Worktrees another turn mounted meanwhile are part of the workspace, not the agent's writes.
            reverted = await workspace_guard.restore_workspace(cwd, snap, keep=workspace.folders())
            if reverted:
                await log("system", f"↺ Reverted changes of the discover agent: {', '.join(reverted)}\n")
        if adapter is not None and adapter.is_session_not_found("".join(stderr), parser, session_id):
            raise SessionNotFound(f"Session {session_id} not found", parser)
        if denials := parser.permission_denials:
            await log("system", f"⛔ {format_denials(denials, cwd, requires_write)}\n")
        return parser

    async def _run_discover_fallback(
        self,
        job: dict[str, Any],
        workspace: PlanningWorkspace,
        step: dict[str, Any],
        fallback_step: dict[str, Any],
        primary_exc: AgentFailed,
        trigger: FallbackTrigger,
        log: Log,
        parsers: list[OutputParser],
        result: dict[str, Any],
        *,
        secrets: Sequence[str],
        primary_logs: _PrimaryLogBuffer | None = None,
    ) -> OutputParser:
        """The turn's single fallback attempt after an eligible primary failure (epic 3d2a411e, D2).

        Always runs read-only in a fresh session (`session_id=None`, full transcript and context).
        Separates `primary_attempt.usage` from the fallback's `usage` and composes errors on failure.
        """
        fallback: Mapping[str, Any] = step["fallback"]
        label = fallback_label(fallback)
        primary_error = redact_secrets(str(primary_exc), secrets)
        primary: dict[str, Any] = {
            "model": step.get("model"),
            "harness": step.get("harness") or "claude",
            "error": primary_error,
            "reason_code": trigger.reason_code,
            "reason_summary": trigger.summary_pt_br,
        }
        if (usage := functools.reduce(merge_usage, (p.usage for p in parsers), None)) is not None:
            primary["usage"] = usage
        if primary_logs is not None:
            logs_text, logs_truncated = primary_logs.snapshot()
            if logs_text is not None:
                primary["logs"] = logs_text
                primary["logs_truncated"] = logs_truncated
        # From here on the turn's `usage` is the fallback's; the primary's travels in `primary_attempt` (D2).
        parsers.clear()
        report: dict[str, Any] = {
            "status": "failed",
            "model": fallback.get("model"),
            "title": fallback.get("title"),
            "harness": fallback_step["harness"],
            "effort": fallback.get("effort"),
        }
        result.update(primary_attempt=primary, fallback=report)

        def unavailable(status: str, detail: str) -> AgentFailed:
            report.update(status=status, error=detail)
            return AgentFailed(compose_failure(primary_error, label, detail), primary_exc.parser)

        await log("system", f"↻ Primary model failed ({trigger.summary_pt_br}); trying fallback model {label} once\n")
        if fallback.get("profile_unavailable"):
            raise unavailable("profile_unavailable", FALLBACK_PROFILE_UNAVAILABLE)
        # Validate the fallback's CLI only now, after the primary failed (RF-09, RF-14).
        try:
            adapter = get_adapter(fallback_step["harness"])
            self._ensure_adapter_available(adapter, discover=True)
        except (ValueError, AgentFailed) as exc:
            raise unavailable(
                "unavailable_harness", _fallback_unavailable_detail(exc, str(fallback_step["harness"]), secrets)
            ) from exc
        try:
            parser = await self._discover_attempt(
                job,
                workspace,
                None,
                log,
                parsers,
                step_override=fallback_step,
                extra_secrets=secrets,
            )
        except asyncio.CancelledError:
            # Cancelled by hand during the fallback: the turn ends as cancelled, never with another attempt.
            report["status"] = "cancelled"
            raise
        except Exception as exc:
            detail = redact_secrets(str(exc), secrets)
            report.update(status="failed", error=detail)
            err_parser = exc.parser if isinstance(exc, AgentFailed) else None
            raise AgentFailed(compose_failure(primary_error, label, detail), err_parser) from exc
        report["status"] = "success"
        return parser

    async def run_discover_job(self, job: dict[str, Any]) -> None:
        job_id, idea_id = job["job_id"], job["idea_id"]

        log = LogCoalescer(self.emit, {"job_id": job_id, "idea_id": idea_id})

        result: dict[str, Any] = {
            "type": "DISCOVER_FINISHED",
            "job_id": job_id,
            "idea_id": idea_id,
            "turn_id": job["turn_id"],
            "status": "failed",
            "output": "",
            "error": None,
            "session_id": None,
            "session_reset": False,
        }
        parsers: list[OutputParser] = []
        repositories: list[WorkspaceRepository] = []
        step = job.get("step") or {}
        fallback_raw = step.get("fallback") if isinstance(step, Mapping) else None
        fallback_step = build_fallback_step(step, fallback_raw) if isinstance(fallback_raw, Mapping) else None
        try:
            adapter = _resolve_step_adapter(step)
        except ValueError:
            adapter = None
        fallback_secrets = _fallback_secrets(fallback_step) if fallback_step is not None else []
        secrets = [*_step_secrets(step, adapter), *fallback_secrets]
        primary_logs: _PrimaryLogBuffer | None = None
        primary_log_fn: Log = log
        if fallback_step is not None:
            log.set_secrets(secrets)
            primary_logs = _PrimaryLogBuffer(secrets)

            async def primary_log_fn(stream: str, text: str, _buf: _PrimaryLogBuffer = primary_logs) -> None:
                _buf.append(text)
                await log(stream, text)

        try:
            # No slot: the turn reads its own workspace and never waits for a card or epic job (R4, FR-011).
            # Every clone is ready before the turn starts (D4); the turn claims them all at once.
            workspace, repositories = await self._discover_workspace(job)
            async with workspace.turn(repositories):
                await workspace.prepare(repositories, log)
                session_id = job.get("session_id") or None
                try:
                    try:
                        parser = await self._discover_attempt(
                            job,
                            workspace,
                            session_id,
                            primary_log_fn,
                            parsers,
                            extra_secrets=fallback_secrets,
                        )
                    except SessionNotFound:
                        # Resuming failed (the session lived in the legacy worktree, or this machine never had it):
                        # redo the turn once from the transcript in a new session (R3, D4).
                        await log(
                            "system",
                            f"Session {session_id} not found; restarting the conversation from its history\n",
                        )
                        result["session_reset"] = True
                        parser = await self._discover_attempt(
                            job,
                            workspace,
                            None,
                            primary_log_fn,
                            parsers,
                            extra_secrets=fallback_secrets,
                        )
                except AgentFailed as exc:
                    if fallback_step is None or (trigger := self._fallback_trigger(exc, secrets)) is None:
                        raise
                    parser = await self._run_discover_fallback(
                        job,
                        workspace,
                        step,
                        fallback_step,
                        exc,
                        trigger,
                        log,
                        parsers,
                        result,
                        secrets=secrets,
                        primary_logs=primary_logs,
                    )
            result.update(
                status="success",
                output=redact_secrets(parser.output, secrets),
                session_id=parser.session_id,
            )
        except asyncio.CancelledError:
            result.update(status="cancelled", error="Turn cancelled")
        except RepositoryError as exc:
            # D6: a clone of the turn's workspace is gone or unusable; the cloud reopens the clone confirmation.
            missing = exc.reason is not None if exc.reported else await self._clone_missing(job, exc)
            if missing:
                result["error_code"] = "clone_missing"
            error_text = redact_secrets(str(exc), secrets)
            await log("stderr", f"✖ {error_text}\n")
            result.update(status="failed", error=error_text)
        except Exception as exc:  # noqa: BLE001 - any failure is reported to the control plane
            logger.exception("Discover job %s failed", job_id)
            if isinstance(exc, AgentFailed) and exc.parser is not None:
                result.update(
                    output=redact_secrets(exc.parser.output, secrets),
                    session_id=exc.parser.session_id,
                )
            error_text = redact_secrets(str(exc), secrets)
            await log("stderr", f"✖ {error_text}\n")
            result.update(status="failed", error=error_text)
        if (usage := functools.reduce(merge_usage, (p.usage for p in parsers), None)) is not None:
            result["usage"] = usage
        await log.flush()
        self._log_finished(result, job_target(job))
        await self._report(result)
        for repo in repositories:
            self.on_clone_used(repo.repository_id, repo.origin)
