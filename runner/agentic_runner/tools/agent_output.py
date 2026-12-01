"""Extracts an agent's final answer and the skills it called from its stdout.

The default agent command runs Claude Code with `--output-format stream-json`: one JSON event
per line, ending with a `result` event that carries the final answer and the actions denied for
lack of permission. Any other output (custom commands, other CLIs) falls back to "the whole stdout
is the answer", with no denials.

The parser also collects the run's Claude usage (feature 020, ADR-0013): the `result` event's
tokens, cost and per-model breakdown ("complete"), or, when the run never reached it, the tokens of
the `assistant` events seen so far ("partial", cost unknown). Other output reports no usage.

Alongside the totals it records one step per assistant message (ADR D3, D4): model, the four token
kinds, the size of its text and the tools it called, never the text itself (RF-06). The steps are
deduplicated by `message.id` and are not guaranteed to add up to the `result` totals, which also count
the calls of subagents.
"""

import json
import logging
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agentic_runner.tools.step_summary import summarize_target

logger = logging.getLogger(__name__)

# Caps of the per-step record (ADR D3); beyond them the excess is cut and the usage is marked `truncated`.
MAX_STEPS = 500
MAX_STEP_TOOLS = 20
MAX_TOOL_TARGET_CHARS = 200

# Bounds of the permission_denied warning: it lists what was denied without flooding the run history.
MAX_DENIALS_LISTED = 20
MAX_DENIAL_TARGET_CHARS = 200
# Appended to a denied shell command that only agents with write access run (ADR-0020).
WRITE_REQUIRED_SUFFIX = " (exige agente com escrita)"

# Claude Code's token fields → the names sent to the control plane.
TOKEN_FIELDS = {
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cache_read_input_tokens": "cache_read_tokens",
    "cache_creation_input_tokens": "cache_write_tokens",
}
# `modelUsage` uses camelCase.
MODEL_TOKEN_FIELDS = {
    "inputTokens": "input_tokens",
    "outputTokens": "output_tokens",
    "cacheReadInputTokens": "cache_read_tokens",
    "cacheCreationInputTokens": "cache_write_tokens",
}


_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+\S", re.MULTILINE)


class AgentOutputParser:
    def __init__(self, repo: Path | None = None) -> None:
        # Repository the agent runs in: file targets of a step are recorded relative to it.
        self._repo = repo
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
        # message id → (model, usage): Claude Code repeats a message's usage on each of its events.
        self._message_usage: dict[str, tuple[str, dict[str, Any]]] = {}
        self._final_usage: dict[str, Any] | None = None
        # message id → step; only the first MAX_STEPS messages, the totals above still count every one.
        self._steps: dict[str, dict[str, Any]] = {}
        self._tool_ids: dict[str, set[str]] = {}
        self._steps_truncated = False

    @property
    def output(self) -> str:
        if self.mode == "json":
            return (self._result if self._result is not None else "\n".join(self._texts)).strip()
        return "".join(self._raw).strip()

    @property
    def usage(self) -> dict[str, Any] | None:
        """The run's usage in the protocol's `RunUsage` shape, or None when nothing was reported."""
        if self._final_usage is not None:
            return {**self._final_usage, **self._steps_usage()}
        if not self._message_usage:
            return None
        models: dict[str, dict[str, Any]] = {}
        for model, usage in self._message_usage.values():
            entry = models.setdefault(model, _model_entry(model, {}, None))
            for key, value in _tokens(usage, TOKEN_FIELDS).items():
                entry[key] += value
        partial = _usage("partial", _sum_tokens(models.values()), None, None, None, list(models.values()))
        return {**partial, **self._steps_usage()}

    def _steps_usage(self) -> dict[str, Any]:
        """The additive `RunUsage` fields (steps, output size and kind, tool signature); empty without steps."""
        return build_steps_usage(self._steps, self.output, self._steps_truncated)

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
            message = event.get("message") or {}
            if isinstance(message.get("usage"), dict):
                key = str(message.get("id") or f"anonymous-{len(self._message_usage)}")
                self._message_usage[key] = (str(message.get("model") or "unknown"), message["usage"])
                try:
                    self._collect_step(key, message)
                except Exception:  # noqa: BLE001 - the step record never fails a run (D21)
                    logger.warning("Could not record a step of the agent's output", exc_info=True)
            lines: list[str] = []
            for block in message.get("content") or []:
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
            if isinstance(event.get("usage"), dict):
                self._final_usage = _result_usage(event)
            return None
        return None


    def _collect_step(self, key: str, message: dict[str, Any]) -> None:
        """Records (or updates) the step of an assistant message; Claude Code emits one event per content block."""
        step = self._steps.get(key)
        if step is None:
            if len(self._steps) >= MAX_STEPS:
                self._steps_truncated = True
                return
            step = {"position": len(self._steps) + 1, "model": str(message.get("model") or "unknown"), "text_chars": 0, "tools": []}
            self._steps[key] = step
        # The usage is repeated on each event of the message; the last one wins.
        step.update(_tokens(message["usage"], TOKEN_FIELDS))
        seen = self._tool_ids.setdefault(key, set())
        for block in message.get("content") or []:
            if block.get("type") == "text":
                step["text_chars"] += len(str(block.get("text") or ""))
            elif block.get("type") == "tool_use":
                block_id = block.get("id")
                if block_id is not None:
                    if str(block_id) in seen:
                        continue
                    seen.add(str(block_id))
                if len(step["tools"]) >= MAX_STEP_TOOLS:
                    self._steps_truncated = True
                    continue
                name = str(block.get("name") or "tool")
                target = summarize_target(name, block.get("input"), self._repo)
                if target is not None and len(target) > MAX_TOOL_TARGET_CHARS:
                    target = target[:MAX_TOOL_TARGET_CHARS]
                    self._steps_truncated = True
                step["tools"].append({"name": name, "target": target})


def build_steps_usage(steps_map: Mapping[str, dict[str, Any]], output: str, truncated: bool) -> dict[str, Any]:
    """The additive `RunUsage` fields (steps, output size and kind, tool signature); empty without steps."""
    if not steps_map:
        return {}
    steps = [{**step, "tools": list(step["tools"])} for step in steps_map.values()]
    return {
        "steps": steps,
        "output_chars": len(output),
        "output_kind": _output_kind(output),
        "tool_signature": _tool_signature(steps),
        "truncated": truncated,
    }


def merge_usage(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any] | None:
    """Usage of two runs that count as one (a discover turn replayed after a lost session)."""
    if a is None or b is None:
        return a or b
    complete = a["state"] == "complete" and b["state"] == "complete"
    models: dict[str, dict[str, Any]] = {}
    for m in [*a["models"], *b["models"]]:
        entry = models.setdefault(m["model"], _model_entry(m["model"], {}, None))
        for key in TOKEN_FIELDS.values():
            entry[key] += m[key]
        entry["cost_usd"] = _add(entry["cost_usd"], m["cost_usd"]) if complete else None
    merged = _usage(
        "complete" if complete else "partial",
        {key: a[key] + b[key] for key in TOKEN_FIELDS.values()},
        _add(a["cost_usd"], b["cost_usd"]) if complete else None,
        _add(a["duration_ms"], b["duration_ms"]),
        _add(a["num_turns"], b["num_turns"]),
        list(models.values()),
    )
    return {**merged, **_merge_steps(a, b)}


def _merge_steps(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """The steps of both runs one after the other, renumbered from 1 and cut at MAX_STEPS.

    The answer is the second run's (the replayed turn), so its output size and kind win when it has them.
    """
    if not a.get("steps") and not b.get("steps"):
        return {}
    steps = [{**step} for step in [*(a.get("steps") or []), *(b.get("steps") or [])]]
    truncated = bool(a.get("truncated") or b.get("truncated")) or len(steps) > MAX_STEPS
    steps = steps[:MAX_STEPS]
    for position, step in enumerate(steps, start=1):
        step["position"] = position
    later = b if b.get("steps") else a
    return {
        "steps": steps,
        "output_chars": later.get("output_chars"),
        "output_kind": later.get("output_kind"),
        "tool_signature": _tool_signature(steps),
        "truncated": truncated,
    }


def _tool_signature(steps: list[dict[str, Any]]) -> list[str]:
    return sorted({tool["name"] for step in steps for tool in step["tools"]})


def _output_kind(output: str) -> str | None:
    """`json` for a JSON document, `markdown` for text with headings (the fixed sections of the agents' reports), else `text`."""
    if not output:
        return None
    if output[0] in "{[":
        try:
            json.loads(output)
            return "json"
        except ValueError:
            pass
    return "markdown" if _MARKDOWN_HEADING.search(output) else "text"


def _result_usage(event: dict[str, Any]) -> dict[str, Any]:
    model_usage = event.get("modelUsage")
    models = [
        _model_entry(str(name), _tokens(values, MODEL_TOKEN_FIELDS), _cost(values.get("costUSD")))
        for name, values in (model_usage.items() if isinstance(model_usage, dict) else [])
        if isinstance(values, dict)
    ]
    return _usage(
        "complete",
        _tokens(event["usage"], TOKEN_FIELDS),
        _cost(event.get("total_cost_usd")),
        _count(event.get("duration_ms")),
        _count(event.get("num_turns")),
        models,
    )


def _usage(
    state: str,
    tokens: dict[str, int],
    cost: float | None,
    duration_ms: int | None,
    num_turns: int | None,
    models: list[dict[str, Any]],
) -> dict[str, Any]:
    return {"state": state, **tokens, "cost_usd": cost, "duration_ms": duration_ms, "num_turns": num_turns, "models": models}


def _model_entry(model: str, tokens: dict[str, int], cost: float | None) -> dict[str, Any]:
    return {"model": model, **{key: tokens.get(key, 0) for key in TOKEN_FIELDS.values()}, "cost_usd": cost}


def _tokens(values: dict[str, Any], fields: dict[str, str]) -> dict[str, int]:
    return {ours: _count(values.get(theirs)) or 0 for theirs, ours in fields.items()}


def _sum_tokens(models: Any) -> dict[str, int]:
    return {key: sum(m[key] for m in models) for key in TOKEN_FIELDS.values()}


def _count(value: Any) -> int | None:
    """A non-negative integer, or None for anything else (invalid numbers never fail a run)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


def _cost(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return float(value)


def _add(a: Any, b: Any) -> Any:
    if a is None or b is None:
        return a if b is None else b
    return round(a + b, 6) if isinstance(a, float) or isinstance(b, float) else a + b


def format_denials(
    denials: list[dict[str, Any]], repo: Path, requires_write: Callable[[str], bool] | None = None
) -> str:
    """`Denied N action(s): Write specs/a.md; Bash git push …`, paths relative to the repository.

    With `requires_write`, a shell command it matches gets `WRITE_REQUIRED_SUFFIX`.
    """
    items = [_denial_text(d, repo, requires_write) for d in denials[:MAX_DENIALS_LISTED]]
    if len(denials) > MAX_DENIALS_LISTED:
        items.append(f"… (+{len(denials) - MAX_DENIALS_LISTED} more)")
    return f"Denied {len(denials)} action(s): " + "; ".join(items)


def _denial_text(denial: dict[str, Any], repo: Path, requires_write: Callable[[str], bool] | None) -> str:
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
    suffix = WRITE_REQUIRED_SUFFIX if text and requires_write is not None and requires_write(text) else ""
    return f"{name} {text[:MAX_DENIAL_TARGET_CHARS]}{suffix}" if text else name


def _event(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and "type" in value else None
