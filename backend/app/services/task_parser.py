"""Extracts task definitions from the Task Breakdown artifact.

Accepted sources, in order of precedence:
1. `artifacts["tasks"]` — a list of {"title", "description"} (or plain strings);
2. a JSON array embedded in the content (same shape);
3. a Markdown list in the content: each top-level bullet / checkbox / numbered item
   becomes a task, and indented lines below it become its description.
"""

import json
import re
from typing import Any, TypedDict

_ITEM_RE = re.compile(r"^(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)(?P<title>.+)$")
_JSON_ARRAY_RE = re.compile(r"\[\s*[\[{\"].*\]", re.DOTALL)


class ParsedTask(TypedDict):
    title: str
    description: str


def _from_items(items: list[Any]) -> list[ParsedTask]:
    tasks: list[ParsedTask] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            tasks.append({"title": item.strip()[:300], "description": ""})
        elif isinstance(item, dict) and str(item.get("title", "")).strip():
            tasks.append(
                {"title": str(item["title"]).strip()[:300], "description": str(item.get("description", "")).strip()}
            )
    return tasks


def _from_markdown(content: str) -> list[ParsedTask]:
    tasks: list[ParsedTask] = []
    description: list[str] = []
    for raw in content.splitlines():
        if not raw.strip():
            continue
        indented = raw[:1] in (" ", "\t")
        match = None if indented else _ITEM_RE.match(raw.strip())
        if match:
            if tasks:
                tasks[-1]["description"] = "\n".join(description).strip()
            description = []
            tasks.append({"title": match["title"].strip()[:300], "description": ""})
        elif tasks and indented:
            description.append(raw.strip())
    if tasks:
        tasks[-1]["description"] = "\n".join(description).strip()
    return tasks


def parse_tasks(content: str, artifacts: dict[str, Any] | None = None) -> list[ParsedTask]:
    if artifacts and isinstance(artifacts.get("tasks"), list):
        tasks = _from_items(artifacts["tasks"])
        if tasks:
            return tasks
    match = _JSON_ARRAY_RE.search(content)
    if match:
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            data = None
        if isinstance(data, list):
            tasks = _from_items(data)
            if tasks:
                return tasks
    return _from_markdown(content)
