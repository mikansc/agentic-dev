"""OpenAI Codex (`codex`) CLI harness: `codex exec --json` JSONL parser (epic 0a700664, D1)."""

import json
import logging
import re
import shlex
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from agentic_runner.harnesses.base import (
    CodexRunContext,
    HarnessRunContext,
    OutputParser,
    StderrBuffer,
    binary_available,
    record_error_details,
    redact_text,
    validate_effort,
    validate_model_identifier,
)
from agentic_runner.harnesses.codex_home import MCP_SERVER
from agentic_runner.tools.agent_output import (
    MAX_STEP_TOOLS,
    MAX_STEPS,
    MAX_TOOL_TARGET_CHARS,
    _count,
    _model_entry,
    _usage,
    build_steps_usage,
)
from agentic_runner.tools.command_policy import CommandPolicy
from agentic_runner.tools.step_summary import describe_target

logger = logging.getLogger(__name__)

# Reasoning effort scale of `model_reasoning_effort`, in ascending order (D3). Not the scale of the other CLIs.
CODEX_EFFORT_LEVELS: tuple[str, ...] = ("none", "minimal", "low", "medium", "high", "xhigh")

# What `codex exec resume <id>` prints when the thread is gone (D15): the wording is not a stable contract, so the
# adapter also treats a thread id that differs from the requested one as a lost session.
_SESSION_NOT_FOUND_RE = re.compile(
    r"no\s+(?:saved\s+)?(?:session|conversation|thread|rollout)s?\b[^\n]*(?:found|with)"
    r"|(?:session|conversation|thread|rollout)\b[^\n]*not\s+found",
    re.IGNORECASE,
)

# Longest reasoning summary line shown in the live log.
MAX_REASONING_LOG_CHARS = 200
# Longest unparsed stdout line quoted in the "unexpected output" error.
MAX_MALFORMED_CHARS = 200

# Names under which Codex items are recorded as tools, the same the other harnesses use for the equivalent action
# so the step summary reads the same (`Bash` → the command, `Edit` → the file).
TOOL_SHELL = "Bash"
TOOL_EDIT = "Edit"
TOOL_WEB_SEARCH = "WebSearch"


def _codex_event(line: str) -> dict[str, Any] | None:
    """The JSON object of one stdout line when it is a Codex event (has a string `type`), else None."""
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and isinstance(value.get("type"), str) else None


def _unwrap_shell(command: str) -> str:
    """`/bin/zsh -lc 'git status'` → `git status`: Codex reports the login-shell wrapper it ran the command with."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    if len(parts) >= 3 and Path(parts[0]).name in {"bash", "zsh", "sh"} and parts[1] in {"-c", "-lc"}:
        return parts[2]
    return command


def _message(value: Any) -> str | None:
    """The text of an error payload: `{"message": ...}` or a plain string."""
    if isinstance(value, Mapping):
        value = value.get("message")
    return value.strip() if isinstance(value, str) and value.strip() else None


class CodexOutputParser:
    """Parses `codex exec --json` JSONL into `OutputParser` fields.

    Tolerant by design (D1): an event or item type it does not know is skipped, never an error. Output that is not
    JSONL at all (no event ever seen) is reported as an error that quotes its first line."""

    def __init__(self, repo: Path | None = None, *, model: str | None = None) -> None:
        self._repo = repo
        self._model_name = model or "codex"
        self.mode: str | None = None
        self.skills_called: list[str] = []
        self.is_error = False
        self.permission_denials: list[dict[str, Any]] = []
        self.session_id: str | None = None
        self.has_result = False
        self.error_subtype: str | None = None
        self.error_details: list[str] = []
        self._secrets: list[str] = []
        self._stderr = StderrBuffer()
        self._raw: list[str] = []
        self._failed = False
        self._malformed = False
        self._error_message: str | None = None
        self._final_message: str | None = None
        self._started_at: float | None = None
        self._tokens = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}
        self._reasoning_tokens = 0
        self._turns = 0
        self._duration_ms = 0
        self._steps: dict[str, dict[str, Any]] = {}
        self._last_step_key: str | None = None
        self._seen_tools: set[str] = set()
        self._step_seq = 0
        self._steps_truncated = False

    @property
    def output(self) -> str:
        """The last `agent_message`; the error message when the run failed (a non-JSONL stdout included)."""
        if self.is_error and self._error_message:
            return self._error_message
        if self.mode == "raw":
            return "".join(self._raw).strip()
        return (self._final_message or "").strip()

    @property
    def usage(self) -> dict[str, Any] | None:
        """Normalized `RunUsage`: Codex reports tokens only at the end of a turn, and never a cost (D10)."""
        if self._turns == 0:
            return None
        models = [_model_entry(self._model_name, self._tokens, None)]
        base = _usage("complete", self._tokens, None, self._duration_ms, self._turns, models)
        steps = build_steps_usage(self._steps, self.output, self._steps_truncated)
        return {**base, "reasoning_tokens": self._reasoning_tokens, **steps}

    @property
    def error_text(self) -> str | None:
        """Redacted failure message when the run ended in error."""
        if not self.is_error or not self._error_message:
            return None
        return redact_text(self._error_message, self._secrets)

    @property
    def stderr_text(self) -> str:
        """Buffered redacted stderr lines captured during the run."""
        return self._stderr.text

    def set_secrets(self, secrets: Sequence[str]) -> None:
        """Register explicit secret values to redact from captured error metadata and stderr."""
        added = False
        for secret in secrets:
            if secret and secret not in self._secrets:
                self._secrets.append(secret)
                added = True
        if added:
            self._stderr.set_secrets(self._secrets)
            if self.error_subtype is not None:
                self.error_subtype = redact_text(self.error_subtype, self._secrets)
            if self.error_details:
                self.error_details = [redact_text(item, self._secrets) for item in self.error_details]

    def feed_stderr(self, line: str, secrets: Sequence[str] = ()) -> None:
        """Redact and record a stderr line emitted by the CLI process."""
        if secrets:
            self.set_secrets(secrets)
        self._stderr.feed(line, self._secrets)

    def feed(self, line: str, secrets: Sequence[str] = ()) -> str | None:
        """Consume one stdout line and return text to emit to the live log, if any."""
        if secrets:
            self.set_secrets(secrets)
        if not line.strip():
            return line if self.mode is None else None
        event = _codex_event(line)
        if event is None:
            return self._feed_unparsed(line)
        if self.mode != "json":
            self.mode = "json"
            self._raw.clear()
            self._malformed = False
            self._refresh_error()
        if self._started_at is None:
            self._started_at = time.monotonic()
        try:
            return self._handle(event)
        except Exception:  # noqa: BLE001 - an event shape this version does not expect never fails the run
            logger.warning("Could not read codex event %r", event.get("type"), exc_info=True)
            return None

    def _feed_unparsed(self, line: str) -> str | None:
        """A stdout line that is not an event: noise between events, or the whole output when no event comes."""
        if self.mode == "json":
            return line
        self.mode = "raw"
        self._raw.append(line)
        if not self._malformed:
            shown = line.strip()[:MAX_MALFORMED_CHARS]
            self._malformed = True
            self._error_message = redact_text(
                f"Saída inesperada do Codex: esperava eventos JSONL de `codex exec --json`, recebeu: {shown}",
                self._secrets,
            )
            self._refresh_error()
        return line

    def _refresh_error(self) -> None:
        self.is_error = self._failed or self._malformed
        if not self.is_error:
            self._error_message = None

    def _fail(self, message: str | None, raw: Any) -> None:
        self._failed = True
        self.is_error = True
        if message:
            self._error_message = redact_text(message, self._secrets)
        if raw is not None:
            record_error_details(self.error_details, raw, self._secrets)
        if isinstance(raw, Mapping):
            for key in ("code", "type", "status"):
                if isinstance(sub := raw.get(key), str) and sub.strip():
                    self.error_subtype = redact_text(sub.strip(), self._secrets)
                    break

    def _handle(self, event: dict[str, Any]) -> str | None:
        kind = event["type"]
        if kind == "thread.started":
            if thread_id := event.get("thread_id"):
                self.session_id = str(thread_id)
            return None
        if kind in {"item.started", "item.completed"}:
            item = event.get("item")
            return self._handle_item(kind, item) if isinstance(item, dict) else None
        if kind == "turn.completed":
            self._complete_turn(event.get("usage"))
            return None
        if kind == "turn.failed":
            self._fail(_message(event.get("error")) or "O Codex encerrou o turno com falha", event.get("error"))
            return None
        if kind == "error":
            # A transient `error` (e.g. "Reconnecting...") is followed by a good `turn.completed`, which clears it.
            self._fail(_message(event) or "O Codex reportou um erro", event.get("message"))
            return None
        return None

    def _complete_turn(self, usage: Any) -> None:
        self.has_result = True
        self._turns += 1
        # A turn that completes after an `error` event recovered from it.
        self._failed = False
        self.error_subtype = None
        self.error_details.clear()
        self._refresh_error()
        if self._started_at is not None:
            self._duration_ms = int((time.monotonic() - self._started_at) * 1000)
        if not isinstance(usage, dict):
            return
        cached = _count(usage.get("cached_input_tokens")) or 0
        # `input_tokens` counts the cached ones too; the platform prices them apart (D21).
        self._tokens["input_tokens"] += max((_count(usage.get("input_tokens")) or 0) - cached, 0)
        self._tokens["cache_read_tokens"] += cached
        self._tokens["output_tokens"] += _count(usage.get("output_tokens")) or 0
        self._reasoning_tokens += _count(usage.get("reasoning_output_tokens")) or 0

    def _handle_item(self, kind: str, item: dict[str, Any]) -> str | None:
        item_type = item.get("type")
        completed = kind == "item.completed"
        if item_type == "agent_message":
            if not completed or not isinstance(text := item.get("text"), str) or not text.strip():
                return None
            self._final_message = text
            step = self._open_step()
            if step is not None:
                step["text_chars"] += len(text)
            return text if text.endswith("\n") else text + "\n"
        if item_type == "reasoning":
            if not completed or not isinstance(text := item.get("text"), str) or not text.strip():
                return None
            first = text.strip().splitlines()[0].strip("*_ ")
            return f"💭 {first[:MAX_REASONING_LOG_CHARS]}\n" if first else None
        if item_type == "error":
            return None
        return self._handle_tool(item_type, item, completed)

    def _tool_of(self, item_type: Any, item: dict[str, Any]) -> tuple[str, Any] | None:
        """The tool name and input an item stands for, or None for an item that is not a tool call."""
        if item_type == "command_execution":
            command = item.get("command")
            return TOOL_SHELL, {"command": _unwrap_shell(command) if isinstance(command, str) else command}
        if item_type == "file_change":
            changes = item.get("changes")
            first = changes[0] if isinstance(changes, list) and changes and isinstance(changes[0], dict) else {}
            return TOOL_EDIT, {"file_path": first.get("path")}
        if item_type == "mcp_tool_call":
            return f"mcp__{item.get('server') or 'mcp'}__{item.get('tool') or 'tool'}", item.get("arguments")
        if item_type == "web_search":
            return TOOL_WEB_SEARCH, {"query": item.get("query")}
        return None

    def _handle_tool(self, item_type: Any, item: dict[str, Any], completed: bool) -> str | None:
        tool = self._tool_of(item_type, item)
        if tool is None:
            return None
        name, tool_input = tool
        key = str(item.get("id") or f"anon-{len(self._seen_tools)}")
        if key in self._seen_tools:
            return None
        self._seen_tools.add(key)
        try:
            target = self._record_tool(name, tool_input)
        except Exception:  # noqa: BLE001 - step telemetry never fails a run
            logger.warning("Could not record codex tool %s", name, exc_info=True)
            target = None
        if name == TOOL_WEB_SEARCH and isinstance(query := item.get("query"), str):
            target = query[:MAX_TOOL_TARGET_CHARS]
        return f"⚙ {name}{f': {target}' if target else ''}\n"

    def _open_step(self) -> dict[str, Any] | None:
        """A new step for an agent message; None once MAX_STEPS is reached."""
        if len(self._steps) >= MAX_STEPS:
            self._steps_truncated = True
            return None
        self._step_seq += 1
        key = f"step-{self._step_seq}"
        step: dict[str, Any] = {
            "position": len(self._steps) + 1,
            "model": self._model_name,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "text_chars": 0,
            "tools": [],
        }
        self._steps[key] = step
        self._last_step_key = key
        return step

    def _record_tool(self, name: str, tool_input: Any) -> str | None:
        step = self._steps.get(self._last_step_key) if self._last_step_key else None
        if step is None:
            step = self._open_step()
        if step is None:
            return None
        target: str | None = None
        if (summary := describe_target(name, tool_input, self._repo)) is not None:
            target = summary.text
            if len(target) > MAX_TOOL_TARGET_CHARS:
                target = target[:MAX_TOOL_TARGET_CHARS]
                self._steps_truncated = True
            if summary.truncated:
                self._steps_truncated = True
        if len(step["tools"]) >= MAX_STEP_TOOLS:
            self._steps_truncated = True
            return target
        step["tools"].append({"name": name, "target": target})
        return target


class CodexAdapter:
    """Harness adapter for the OpenAI Codex CLI (`codex exec --json`)."""

    id: str = "codex"
    binary: str = "codex"
    allowed_env_keys: tuple[str, ...] = ()
    secret_env_keys: tuple[str, ...] = ()
    effort_levels: tuple[str, ...] = CODEX_EFFORT_LEVELS
    # The prompt is always `-`: it reaches the CLI on stdin, so no size limit applies (D1).
    prompt_on_stdin: bool = True

    def is_available(self) -> bool:
        """Return whether the `codex` binary resolves on `PATH`."""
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
        """Build a shell-quoted `codex exec` invocation; the prompt is not part of it, it goes on stdin (`-`).

        Without write access the sandbox is `read-only` (the `workspace_guard` undoes what still got through);
        with it, `workspace-write` plus the dirs outside the worktree it must write to (a worktree's common gitdir)
        and network access, so `git push` works (D5). The operator's command policy is not applied here."""
        if step.get("command"):
            return str(step["command"])
        # FR-016: `--agent-command` / `discover_command` and the split system prompt are exclusive to `claude`; the
        # prompt itself is on stdin, so it does not enter the command.
        _ = prompt, policy, command_override, system_prompt_file
        model = validate_model_identifier(step.get("model"))
        effort = validate_effort(step.get("effort"), self.effort_levels)
        if session_id and session_id.startswith("-"):
            raise ValueError(f"Invalid session id {session_id!r}: it must not start with '-'")
        args: list[str] = ["codex", "exec", "--json", "--skip-git-repo-check"]
        if model:
            args.extend(["-m", model])
        args.extend(["-c", 'approval_policy="never"'])
        if isinstance(harness_context, CodexRunContext) and harness_context.disabled_tools is not None:
            # Fixed blocks of the platform connection (D6): by `-c`, so the shared config.toml never changes.
            tools = json.dumps(list(harness_context.disabled_tools))
            args.extend(["-c", f"mcp_servers.{MCP_SERVER}.disabled_tools={tools}"])
        if effort:
            args.extend(["-c", f"model_reasoning_effort={effort}"])
        if bool(step.get("can_write")) and not force_read_only and not discover:
            args.extend(["--sandbox", "workspace-write"])
            for directory in writable_dirs:
                args.extend(["--add-dir", str(directory)])
            args.extend(["-c", "sandbox_workspace_write.network_access=true"])
        else:
            args.extend(["--sandbox", "read-only"])
        # Options go before `resume`: they are the `exec` command's, shared by both forms (D15).
        if session_id:
            args.extend(["resume", session_id])
        args.append("-")
        return shlex.join(args)

    def supports_resume(
        self,
        step: dict[str, Any],
        *,
        command_override: str | None = None,
    ) -> bool:
        """`codex exec resume` is always available unless an explicit `step['command']` is set."""
        _ = command_override
        return not bool(step.get("command"))

    def create_parser(
        self,
        cwd: Path,
        *,
        model: str | None = None,
    ) -> OutputParser:
        """Create a `CodexOutputParser` for the run's worktree and configured model."""
        return CodexOutputParser(cwd, model=model)

    def is_session_not_found(
        self,
        stderr: str,
        parser: OutputParser | None,
        requested_session_id: str | None,
    ) -> bool:
        """A missing thread: the CLI says so on stderr, or answers with a thread id other than the requested one."""
        if not requested_session_id:
            return False
        # Only a line naming the requested thread counts: tool logs in stderr may say "no thread found" about anything.
        for line in stderr.splitlines():
            if requested_session_id in line and _SESSION_NOT_FOUND_RE.search(line):
                return True
        return parser is not None and parser.session_id is not None and parser.session_id != requested_session_id
