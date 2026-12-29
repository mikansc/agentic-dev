"""Catalog of the operations of the Agentic Dev MCP server (contracts/agent-actions.json, epic 1cc2aba3 D2).

The file is the single source of the groups an agent can select and of the always-blocked operations. It is
read and validated once; a repeated name, an unknown group or reason, an action with neither or both of `group`
and `blocked`, an invalid name or an extra field fail the load, so the backend refuses to start on a bad file.
"""

import json
import re
from dataclasses import dataclass, field
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

# backend/app/core/agent_actions.py -> repository root (the image copies the file to /contracts, same depth).
CATALOG_PATH = Path(__file__).resolve().parents[3] / "contracts" / "agent-actions.json"
# Sections of a card's context an action can read (epic 04edd5a0, D10/D17); the manifest can exclude them.
# No action maps `scope` today; the section stays valid so a future action can declare it.
READ_SECTIONS = ("card", "epic", "scope", "handoff")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class AgentActionsError(ValueError):
    """The catalog file is missing or invalid."""


@dataclass(frozen=True)
class ActionGroup:
    id: str
    label: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class BlockedAction:
    name: str
    reason: str


@dataclass(frozen=True)
class Reason:
    id: str
    label: str


@dataclass(frozen=True)
class AgentActionCatalog:
    groups: tuple[ActionGroup, ...]
    blocked: tuple[BlockedAction, ...]
    reasons: tuple[Reason, ...]
    # Sections of the card context each selectable action reads; absent means it reads none.
    reads: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def selectable(self) -> frozenset[str]:
        return frozenset(name for group in self.groups for name in group.actions)

    @property
    def blocked_names(self) -> frozenset[str]:
        return frozenset(item.name for item in self.blocked)


def _fail(message: str) -> AgentActionsError:
    return AgentActionsError(f"{CATALOG_PATH.name}: {message}")


def _entries(raw: Any, key: str, fields: set[str]) -> list[dict[str, Any]]:
    items = raw.get(key)
    if not isinstance(items, list) or not items:
        raise _fail(f"'{key}' must be a non-empty list")
    for item in items:
        if not isinstance(item, dict):
            raise _fail(f"'{key}' entries must be objects")
        extra = set(item) - fields
        if extra:
            raise _fail(f"unexpected field(s) {sorted(extra)} in '{key}'")
    return items


def _labelled(raw: Any, key: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in _entries(raw, key, {"id", "label"}):
        ident, label = item.get("id"), item.get("label")
        if not isinstance(ident, str) or not ID_RE.match(ident) or not isinstance(label, str) or not label:
            raise _fail(f"invalid entry in '{key}': {item}")
        if ident in result:
            raise _fail(f"repeated id '{ident}' in '{key}'")
        result[ident] = label
    return result


def parse_catalog(raw: Any) -> AgentActionCatalog:
    if not isinstance(raw, dict):
        raise _fail("the root must be an object")
    extra = set(raw) - {"groups", "reasons", "actions"}
    if extra:
        raise _fail(f"unexpected field(s) {sorted(extra)}")
    group_labels = _labelled(raw, "groups")
    reason_labels = _labelled(raw, "reasons")
    by_group: dict[str, list[str]] = {group: [] for group in group_labels}
    blocked: list[BlockedAction] = []
    reads: dict[str, tuple[str, ...]] = {}
    seen: set[str] = set()
    for item in _entries(raw, "actions", {"name", "group", "blocked", "reason", "reads"}):
        name = item.get("name")
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise _fail(f"invalid action name: {name!r}")
        if name in seen:
            raise _fail(f"repeated action '{name}'")
        seen.add(name)
        group, is_blocked, reason = item.get("group"), item.get("blocked"), item.get("reason")
        action_reads = item.get("reads")
        if action_reads is not None:
            if (
                group is None
                or not isinstance(action_reads, list)
                or not action_reads
                or len(set(action_reads)) != len(action_reads)
                or any(r not in READ_SECTIONS for r in action_reads)
            ):
                raise _fail(f"action '{name}' has invalid 'reads' (only selectable actions, from {READ_SECTIONS})")
            reads[name] = tuple(action_reads)
        if (group is None) == (is_blocked is None):
            raise _fail(f"action '{name}' must have exactly one of 'group' or 'blocked'")
        if group is not None:
            if reason is not None:
                raise _fail(f"action '{name}' has a reason but is not blocked")
            if group not in by_group:
                raise _fail(f"action '{name}' has unknown group '{group}'")
            by_group[group].append(name)
        else:
            if is_blocked is not True:
                raise _fail(f"action '{name}': 'blocked' must be true")
            if reason not in reason_labels:
                raise _fail(f"action '{name}' has unknown reason {reason!r}")
            blocked.append(BlockedAction(name, reason))
    return AgentActionCatalog(
        groups=tuple(ActionGroup(gid, group_labels[gid], tuple(names)) for gid, names in by_group.items()),
        blocked=tuple(blocked),
        reasons=tuple(Reason(rid, label) for rid, label in reason_labels.items()),
        reads=reads,
    )


def load_catalog(path: Path = CATALOG_PATH) -> AgentActionCatalog:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AgentActionsError(f"cannot read {path}: {exc}") from exc
    return parse_catalog(raw)


@lru_cache(maxsize=1)
def get_catalog() -> AgentActionCatalog:
    return load_catalog()


def denied_actions(actions: Iterable[str]) -> list[str]:
    """What a card job keeps out of an agent's reach (epic 1cc2aba3, D11): the whole catalog (selectable and
    blocked operations) minus the actions the agent selected. Blocked operations stay denied even if a stale
    selection still names them. Sorted, so the same selection always yields the same list."""
    catalog = get_catalog()
    allowed = set(actions) - catalog.blocked_names
    return sorted((catalog.selectable | catalog.blocked_names) - allowed)
