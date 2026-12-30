"""Antigravity (`agy`) CLI harness adapter and NDJSON stream-json parser."""

import json
import logging
import re
import shlex
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from agentic_runner.harnesses.base import (
    CLI_EFFORT_LEVELS,
    HarnessRunContext,
    PROMPT_ARG_MAX_BYTES,
    OutputParser,
    StderrBuffer,
    binary_available,
    prompt_via_stdin,
    record_error_details,
    redact_text,
    validate_effort,
    validate_model_identifier,
)
from agentic_runner.harnesses.blocked_actions import BLOCKED_ACTIONS
from agentic_runner.tools.agent_output import (
    MAX_STEP_TOOLS,
    MAX_STEPS,
    MAX_TOOL_TARGET_CHARS,
    TOKEN_FIELDS,
    _count,
    _model_entry,
    _usage,
    build_steps_usage,
)
from agentic_runner.tools.command_policy import RTK_ONLY_READ_COMMANDS, CommandPolicy, with_rtk
from agentic_runner.tools.step_summary import describe_target

logger = logging.getLogger(__name__)

# Jobs that are not card jobs keep denying only the irreversible three (epic 1cc2aba3, D6).
AGY_LEGACY_MCP_DENIED: tuple[str, ...] = (
    "mcp(agentic-dev:delete_card)",
    "mcp(agentic-dev:delete_agent)",
    "mcp(agentic-dev:archive_epic)",
)
# Card jobs deny the fixed blocks, in reading and writing alike (D5): agy has no per-agent selection.
AGY_MCP_DENIED: tuple[str, ...] = tuple(f"mcp(agentic-dev:{op})" for op in BLOCKED_ACTIONS)
AGY_DISCOVER_MCP_DENIED: tuple[str, ...] = ("mcp(agentic-dev:*idea*)",)

_SESSION_NOT_FOUND_RE = re.compile(r'conversation\s+"[^"]+"\s+not found', re.IGNORECASE)
_TOKEN_KEYS: tuple[str, ...] = tuple(TOKEN_FIELDS.values())


def _command_rules(prefixes: Iterable[str]) -> list[str]:
    """Translate shell command prefixes to agy's `command(<prefix> *)` + `command(<prefix>)` rules."""
    rules: list[str] = []
    for prefix in prefixes:
        rules.append(f"command({prefix} *)")
        rules.append(f"command({prefix})")
    return rules


def _agy_tokens(values: dict[str, Any]) -> dict[str, int]:
    """Normalize an `agy` usage object into the control-plane `RunUsage` token fields."""
    return {
        "input_tokens": _count(values.get("input_tokens")) or 0,
        "output_tokens": _count(values.get("output_tokens")) or 0,
        "cache_read_tokens": _count(values.get("cache_read_tokens")) or 0,
        "cache_write_tokens": _count(values.get("cache_write_tokens")) or 0,
    }


def _agy_event(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and "event" in value else None


def _extract_subtype(raw: Any) -> str | None:
    """Normalize a string or numeric (non-bool) error code into a subtype string."""
    if isinstance(raw, str):
        stripped = raw.strip()
        return stripped if stripped else None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return str(raw)
    return None


class AgyOutputParser:
    """Parses `agy --output-format stream-json` NDJSON output into `OutputParser` fields."""

    def __init__(self, repo: Path | None = None, *, model: str | None = None) -> None:
        self._repo = repo
        self._model_name = model or "agy"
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
        self._texts: list[str] = []
        self._result: str | None = None
        # Structured CLI error message only; free-form `response` prose never feeds error metadata.
        self._error_message: str | None = None
        self._step_usage: dict[str, dict[str, int]] = {}
        self._final_usage: dict[str, Any] | None = None
        self._steps: dict[str, dict[str, Any]] = {}
        self._last_agent_step_key: str | None = None
        self._seen_tool_steps: set[str] = set()
        self._anon_tool_seq = 0
        self._steps_truncated = False

    @property
    def output(self) -> str:
        """Final response text when available, else accumulated streamed deltas or raw stdout."""
        if self.mode == "json":
            return (self._result if self._result is not None else "".join(self._texts)).strip()
        return "".join(self._raw).strip()

    @property
    def usage(self) -> dict[str, Any] | None:
        """Normalized `RunUsage` dictionary (`complete` or `partial`), or `None` if no usage was seen."""
        if self._final_usage is not None:
            return {**self._final_usage, **self._steps_usage()}
        if not self._step_usage:
            return None
        totals = {key: sum(u[key] for u in self._step_usage.values()) for key in _TOKEN_KEYS}
        models = [_model_entry(self._model_name, totals, None)]
        partial = _usage("partial", totals, None, None, None, models)
        return {**partial, **self._steps_usage()}

    def _steps_usage(self) -> dict[str, Any]:
        return build_steps_usage(self._steps, self.output, self._steps_truncated)

    @property
    def error_text(self) -> str | None:
        """Redacted structured error message when the run ended in error (never the free-form `response`)."""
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
        if self.mode is None:
            if not line.strip():
                return line
            self.mode = "json" if _agy_event(line) is not None else "raw"
        if self.mode == "raw":
            self._raw.append(line)
            return line
        event = _agy_event(line)
        if event is None:
            return line
        return self._handle(event)

    def _ensure_step(self, key: str) -> dict[str, Any] | None:
        step = self._steps.get(key)
        if step is not None:
            return step
        if len(self._steps) >= MAX_STEPS:
            self._steps_truncated = True
            return None
        step = {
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
        return step

    def _handle(self, event: dict[str, Any]) -> str | None:
        kind = event.get("event")
        if kind == "init":
            if conv_id := event.get("conversation_id"):
                self.session_id = str(conv_id)
            return None
        if kind == "step_update":
            update = event.get("step_update")
            if not isinstance(update, dict):
                return None
            return self._handle_step_update(update)
        if kind == "error":
            self.is_error = True
            err = event.get("error")
            source: Mapping[str, Any] = err if isinstance(err, Mapping) else event
            for key in ("error_code", "code", "error_type", "type", "subtype", "status"):
                if (sub := _extract_subtype(source.get(key))) is not None:
                    self.error_subtype = redact_text(sub, self._secrets)
                    break
            if err is not None:
                record_error_details(self.error_details, err, self._secrets)
            if event.get("errors") is not None:
                record_error_details(self.error_details, event.get("errors"), self._secrets)
            if message := event.get("message"):
                record_error_details(self.error_details, message, self._secrets)
            if self._result is None and self.error_details:
                self._result = self.error_details[0]
            if self._error_message is None and self.error_details:
                self._error_message = self.error_details[0]
            return None
        if kind == "result":
            res = event.get("result")
            if not isinstance(res, dict):
                return None
            self.has_result = True
            if not self.session_id and res.get("conversation_id"):
                self.session_id = str(res["conversation_id"])
            status = str(res.get("status") or "").upper()
            raw_error = res.get("error")
            if isinstance(raw_error, str):
                error_fallback = raw_error
            elif isinstance(raw_error, Mapping):
                error_fallback = str(raw_error.get("message") or raw_error.get("error") or raw_error.get("code") or "")
            else:
                error_fallback = str(raw_error) if raw_error is not None else ""
            self._result = str(res.get("response") or error_fallback or "")
            self.is_error = status != "SUCCESS"
            if self.is_error:
                for key in ("error_code", "error_type", "subtype"):
                    if (sub := _extract_subtype(res.get(key))) is not None:
                        self.error_subtype = redact_text(sub, self._secrets)
                        break
                if self.error_subtype is None and isinstance(raw_error, Mapping):
                    for key in ("code", "type", "status"):
                        if (sub := _extract_subtype(raw_error.get(key))) is not None:
                            self.error_subtype = redact_text(sub, self._secrets)
                            break
                if self.error_subtype is None and status:
                    self.error_subtype = redact_text(status, self._secrets)
                if raw_error is not None:
                    record_error_details(self.error_details, raw_error, self._secrets)
                if res.get("errors") is not None:
                    record_error_details(self.error_details, res.get("errors"), self._secrets)
                if res.get("message") is not None:
                    record_error_details(self.error_details, res.get("message"), self._secrets)
                if error_fallback:
                    self._error_message = error_fallback
            else:
                self.error_subtype = None
                self.error_details.clear()
                self._error_message = None
            if isinstance(res.get("usage"), dict):
                tokens = _agy_tokens(res["usage"])
                duration_sec = res.get("duration_seconds")
                duration_ms = (
                    int(round(float(duration_sec) * 1000))
                    if isinstance(duration_sec, (int, float))
                    and not isinstance(duration_sec, bool)
                    and duration_sec >= 0
                    else None
                )
                num_turns = _count(res.get("num_turns"))
                models = [_model_entry(self._model_name, tokens, None)]
                self._final_usage = _usage("complete", tokens, None, duration_ms, num_turns, models)
            return None
        return None

    def _handle_step_update(self, update: dict[str, Any]) -> str | None:
        if update.get("error") is not None or update.get("errors") is not None:
            raw_err = update.get("error")
            if isinstance(raw_err, Mapping) and self.error_subtype is None:
                for key in ("code", "type", "status"):
                    if (sub := _extract_subtype(raw_err.get(key))) is not None:
                        self.error_subtype = redact_text(sub, self._secrets)
                        break
            if raw_err is not None:
                record_error_details(self.error_details, raw_err, self._secrets)
            if update.get("errors") is not None:
                record_error_details(self.error_details, update.get("errors"), self._secrets)
        step_type = update.get("step_type")
        step_index = update.get("step_index")
        if step_type == "agent_response":
            key = f"agent-{step_index}" if step_index is not None else "agent-unknown"
            step = self._ensure_step(key)
            if step is not None:
                self._last_agent_step_key = key
            text_delta = update.get("text_delta")
            if isinstance(text_delta, str) and text_delta:
                self._texts.append(text_delta)
                if step is not None:
                    step["text_chars"] += len(text_delta)
            if isinstance(usage := update.get("usage"), dict):
                tokens = _agy_tokens(usage)
                self._step_usage[key] = tokens
                if step is not None:
                    step.update(tokens)
            return text_delta if isinstance(text_delta, str) and text_delta else None
        if step_type == "tool":
            if step_index is not None:
                tool_key = str(step_index)
            else:
                self._anon_tool_seq += 1
                tool_key = f"anon-{self._anon_tool_seq}"
            if tool_key in self._seen_tool_steps:
                return None
            self._seen_tool_steps.add(tool_key)
            raw_info = update.get("tool_info")
            tool_info = raw_info if isinstance(raw_info, dict) else {}
            tool_name = str(update.get("tool_name") or tool_info.get("name") or "tool")
            params = tool_info.get("parameters")
            try:
                self._record_tool(tool_key, tool_name, params)
            except Exception:  # noqa: BLE001 - step telemetry never fails a run
                logger.warning("Could not record agy tool step %s", tool_name, exc_info=True)
            return f"⚙ {tool_name}\n"
        return None

    def _record_tool(self, tool_key: str, tool_name: str, params: Any) -> None:
        target_step: dict[str, Any] | None = None
        if self._last_agent_step_key is not None:
            target_step = self._steps.get(self._last_agent_step_key)
        if target_step is None and self._steps:
            target_step = next(reversed(self._steps.values()))
        if target_step is None:
            synth_key = f"synthetic-{tool_key}"
            target_step = self._ensure_step(synth_key)
            if target_step is not None:
                self._last_agent_step_key = synth_key
        if target_step is None:
            return
        if len(target_step["tools"]) >= MAX_STEP_TOOLS:
            self._steps_truncated = True
            return
        target: str | None = None
        if (summary := describe_target(tool_name, params, self._repo)) is not None:
            target = summary.text
            if len(target) > MAX_TOOL_TARGET_CHARS:
                target = target[:MAX_TOOL_TARGET_CHARS]
                self._steps_truncated = True
            if summary.truncated:
                self._steps_truncated = True
        target_step["tools"].append({"name": tool_name, "target": target})


class AgyAdapter:
    """Harness adapter for the Antigravity (`agy`) CLI."""

    id: str = "agy"
    binary: str = "agy"
    allowed_env_keys: tuple[str, ...] = ()
    secret_env_keys: tuple[str, ...] = ()
    effort_levels: tuple[str, ...] = CLI_EFFORT_LEVELS
    prompt_on_stdin: bool = False

    def is_available(self) -> bool:
        """Return whether the `agy` binary resolves on `PATH`."""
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
        """Build a shell-quoted `agy` invocation with best-effort `--settings` permissions."""
        if step.get("command"):
            return str(step["command"])
        # FR-016: `--agent-command` / `discover_command` applies exclusively to `claude`.
        # `system_prompt_file` is Claude's: `agy` gets both parts of the prompt concatenated (epic 1cc2aba3, D10).
        _ = command_override, system_prompt_file
        model = validate_model_identifier(step.get("model"))
        effort = validate_effort(step.get("effort"), self.effort_levels)
        args: list[str] = ["agy", "--output-format", "stream-json"]
        if model:
            args.extend(["--model", model])
        if effort:
            args.extend(["--effort", effort])
        if session_id:
            args.extend(["--resume", session_id])

        is_write = bool(step.get("can_write")) and not force_read_only and not discover
        mcp_denied = AGY_MCP_DENIED if step.get("card_job") else AGY_LEGACY_MCP_DENIED
        if is_write:
            write_settings = {
                "toolPermission": "always-proceed",
                "permissions": {
                    "allow": [
                        "command(*)",
                        "write_file(*)",
                        "read_file(*)",
                        "mcp(agentic-dev)",
                    ],
                    "deny": [
                        *mcp_denied,
                        *_command_rules(with_rtk(policy.write_deny)),
                    ],
                },
            }
            args.extend(["--mode", "accept-edits", "--settings", json.dumps(write_settings)])
        else:
            read_only_settings = {
                "permissions": {
                    "allow": [
                        "mcp(agentic-dev)",
                        "read_file(*)",
                        *_command_rules([*with_rtk(policy.read_allow), *RTK_ONLY_READ_COMMANDS]),
                    ],
                    "deny": [
                        "write_file(*)",
                        *mcp_denied,
                        *(AGY_DISCOVER_MCP_DENIED if discover else ()),
                        *_command_rules(with_rtk(policy.read_deny)),
                    ],
                }
            }
            args.extend(["--sandbox", "--settings", json.dumps(read_only_settings)])

        if prompt_via_stdin(prompt):
            # `agy -p` takes the prompt only as an argument (`-p -` is sent literally): fail before the exec.
            raise ValueError(
                f"o prompt tem {len(prompt.encode())} bytes, acima do limite de {PROMPT_ARG_MAX_BYTES} bytes que o "
                "agy aceita como argumento de linha de comando; use o harness claude (que recebe o prompt por "
                "stdin) ou reduza o contexto"
            )
        args.extend(["-p", prompt])
        return shlex.join(args)

    def supports_resume(
        self,
        step: dict[str, Any],
        *,
        command_override: str | None = None,
    ) -> bool:
        """`agy` always supports `--resume` unless an explicit `step['command']` is set."""
        _ = command_override
        return not bool(step.get("command"))

    def create_parser(
        self,
        cwd: Path,
        *,
        model: str | None = None,
    ) -> OutputParser:
        """Create an `AgyOutputParser` for the run's worktree and configured model."""
        return AgyOutputParser(cwd, model=model)

    def is_session_not_found(
        self,
        stderr: str,
        parser: OutputParser | None,
        requested_session_id: str | None,
    ) -> bool:
        """Detect missing `--resume` sessions via stderr warning or mismatched new `conversation_id`."""
        if not requested_session_id:
            return False
        if _SESSION_NOT_FOUND_RE.search(stderr):
            return True
        if parser is not None and parser.session_id is not None and parser.session_id != requested_session_id:
            return True
        return False
