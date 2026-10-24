"""Extracts an agent's final answer and the skills it called from its stdout.

The default agent command runs Claude Code with `--output-format stream-json`: one JSON event
per line, ending with a `result` event that carries the final answer. Any other output (custom
commands, other CLIs) falls back to "the whole stdout is the answer".
"""

import json
from typing import Any


class AgentOutputParser:
    def __init__(self) -> None:
        self.mode: str | None = None  # "json" | "raw", decided by the first non-empty line
        self.skills_called: list[str] = []
        self.is_error = False
        self._raw: list[str] = []
        self._texts: list[str] = []
        self._result: str | None = None

    @property
    def output(self) -> str:
        if self.mode == "json":
            return (self._result if self._result is not None else "\n".join(self._texts)).strip()
        return "".join(self._raw).strip()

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
            self._result = str(event.get("result") or "")
            self.is_error = bool(event.get("is_error")) or event.get("subtype", "success") != "success"
            return None
        return None


def _event(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and "type" in value else None
