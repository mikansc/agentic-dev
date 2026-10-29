"""Extracts an agent's final answer and the skills it called from its stdout.

The default agent command runs Claude Code with `--output-format stream-json`: one JSON event
per line, ending with a `result` event that carries the final answer and the actions denied for
lack of permission. Any other output (custom commands, other CLIs) falls back to "the whole stdout
is the answer", with no denials.
"""

import json
from pathlib import Path
from typing import Any

# Bounds of the permission_denied warning: it lists what was denied without flooding the run history.
MAX_DENIALS_LISTED = 20
MAX_DENIAL_TARGET_CHARS = 200


class AgentOutputParser:
    def __init__(self) -> None:
        self.mode: str | None = None  # "json" | "raw", decided by the first non-empty line
        self.skills_called: list[str] = []
        self.is_error = False
        self.permission_denials: list[dict[str, Any]] = []
        # Claude Code session of this run (from the `system`/`init` event); used to `--resume` it later.
        self.session_id: str | None = None
        self.has_result = False
        self._raw: list[str] = []
        self._texts: list[str] = []
        self._result: str | None = None

    @property
    def output(self) -> str:
        if self.mode == "json":
            return (self._result if self._result is not None else "\n".join(self._texts)).strip()
        return "".join(self._raw).strip()

    @property
    def error_text(self) -> str | None:
        """The `result` text of a run that reported an error (e.g. "No conversation found ...")."""
        return self._result if self.is_error else None

    def feed(self, line: str) -> str | None:
        """Consumes one stdout line; returns the text to show in the live log (None to hide it)."""
        if self.mode is None:
            if not line.strip():
                return line
            self.mode = "json" if _event(line) is not None else "raw"
        if self.mode == "raw":
            self._raw.append(line)
            return line
        event = _event(line)
        if event is None:
            return line
        return self._handle(event)

    def _handle(self, event: dict[str, Any]) -> str | None:
        kind = event.get("type")
        if kind == "system":
            if event.get("subtype") == "init" and event.get("session_id"):
                self.session_id = str(event["session_id"])
            return None
        if kind == "assistant":
            lines: list[str] = []
            for block in (event.get("message") or {}).get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    self._texts.append(block["text"])
                    lines.append(block["text"])
                elif block.get("type") == "tool_use":
                    name = block.get("name", "tool")
                    tool_input = block.get("input") or {}
                    if name == "Skill":
                        skill = str(tool_input.get("skill") or tool_input.get("command") or "?")
                        self.skills_called.append(skill)
                        lines.append(f"⚙ Skill: {skill}")
                    else:
                        lines.append(f"⚙ {name}")
            return "".join(f"{text}\n" for text in lines) or None
        if kind == "result":
            self.has_result = True
            self._result = str(event.get("result") or "")
            self.is_error = bool(event.get("is_error")) or event.get("subtype", "success") != "success"
            self.permission_denials = [d for d in event.get("permission_denials") or [] if isinstance(d, dict)]
            return None
        return None


def format_denials(denials: list[dict[str, Any]], repo: Path) -> str:
    """`Denied N action(s): Write specs/a.md; Bash git push …`, paths relative to the repository."""
    items = [_denial_text(d, repo) for d in denials[:MAX_DENIALS_LISTED]]
    if len(denials) > MAX_DENIALS_LISTED:
        items.append(f"… (+{len(denials) - MAX_DENIALS_LISTED} more)")
    return f"Denied {len(denials)} action(s): " + "; ".join(items)


def _denial_text(denial: dict[str, Any], repo: Path) -> str:
    tool_input = denial.get("tool_input") or {}
    name = str(denial.get("tool_name") or "tool")
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if path:
        target = Path(str(path))
        if target.is_relative_to(repo):
            target = target.relative_to(repo)
        text = str(target)
    else:
        text = str(tool_input.get("command") or "")
    return f"{name} {text[:MAX_DENIAL_TARGET_CHARS]}" if text else name


def _event(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and "type" in value else None
