"""contracts/agent-actions.json and its loader (epic 1cc2aba3 D2, D3)."""

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.agent_actions import CATALOG_PATH, AgentActionsError, get_catalog, load_catalog, parse_catalog

REPO_ROOT = Path(__file__).resolve().parents[2]


def _raw() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return result


def test_the_catalog_lives_in_the_contracts_folder() -> None:
    assert CATALOG_PATH == REPO_ROOT / "contracts" / "agent-actions.json"


def test_the_catalog_classifies_the_88_operations_of_d3() -> None:
    catalog = get_catalog()
    sizes = {group.id: len(group.actions) for group in catalog.groups}
    assert sizes == {
        "consulta": 23,
        "cards": 3,
        "movimentacao": 2,
        "execucao": 7,
        "epicos": 6,
        "discover": 14,
        "notas": 6,
    }
    by_reason: dict[str, set[str]] = {}
    for item in catalog.blocked:
        by_reason.setdefault(item.reason, set()).add(item.name)
    assert {reason: len(names) for reason, names in by_reason.items()} == {
        "irreversivel": 4,
        "configuracao": 14,
        "aprovacao": 9,
    }
    assert by_reason["irreversivel"] == {"delete_card", "delete_agent", "delete_agent_tag", "archive_epic"}
    assert {"create_agent_tag", "update_agent_tag"} <= by_reason["configuracao"]
    assert catalog.selectable.isdisjoint(catalog.blocked_names)
    assert len(catalog.selectable) + len(catalog.blocked_names) == 88


def test_agent_tag_actions_classification() -> None:
    catalog = get_catalog()
    consulta = next(group for group in catalog.groups if group.id == "consulta")
    assert "list_agent_tags" in consulta.actions
    assert "list_agent_tags" in catalog.selectable
    blocked = {item.name: item.reason for item in catalog.blocked}
    assert blocked["create_agent_tag"] == "configuracao"
    assert blocked["update_agent_tag"] == "configuracao"
    assert blocked["delete_agent_tag"] == "irreversivel"


def test_update_idea_title_is_a_discover_action_outside_blocked() -> None:
    catalog = get_catalog()
    discover = next(group for group in catalog.groups if group.id == "discover")
    assert "update_idea_title" in set(discover.actions)
    assert "update_idea_title" not in catalog.blocked_names
    assert "update_idea_title" in catalog.selectable


def test_list_agent_actions_is_in_consulta() -> None:
    consulta = next(group for group in get_catalog().groups if group.id == "consulta")
    assert "list_agent_actions" in consulta.actions


def test_the_loader_rejects_a_repeated_name() -> None:
    raw = _raw()
    raw["actions"].append({"name": "get_card", "group": "cards"})
    with pytest.raises(AgentActionsError, match="repeated action 'get_card'"):
        parse_catalog(raw)


def test_the_loader_rejects_an_unknown_group() -> None:
    raw = _raw()
    raw["actions"].append({"name": "brand_new", "group": "inexistente"})
    with pytest.raises(AgentActionsError, match="unknown group 'inexistente'"):
        parse_catalog(raw)


def test_the_loader_rejects_an_unknown_reason() -> None:
    raw = _raw()
    raw["actions"].append({"name": "brand_new", "blocked": True, "reason": "inexistente"})
    with pytest.raises(AgentActionsError, match="unknown reason"):
        parse_catalog(raw)


@pytest.mark.parametrize(
    "action",
    [
        {"name": "brand_new"},
        {"name": "brand_new", "group": "cards", "blocked": True, "reason": "irreversivel"},
        {"name": "Brand-New", "group": "cards"},
        {"name": "brand_new", "group": "cards", "extra": 1},
    ],
)
def test_the_loader_rejects_a_malformed_action(action: dict[str, Any]) -> None:
    raw = copy.deepcopy(_raw())
    raw["actions"].append(action)
    with pytest.raises(AgentActionsError):
        parse_catalog(raw)


def test_a_missing_file_fails_the_load(tmp_path: Path) -> None:
    with pytest.raises(AgentActionsError, match="cannot read"):
        load_catalog(tmp_path / "missing.json")


def test_the_image_copies_the_catalog_where_the_loader_reads_it() -> None:
    dockerfile = (REPO_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    copy_line = re.search(r"^COPY (contracts/agent-actions\.json) (\S+)$", dockerfile, re.MULTILINE)
    assert copy_line is not None
    # The code lands in /app/app/core/agent_actions.py: parents[3] is the filesystem root.
    assert copy_line.group(2) == "/" + CATALOG_PATH.relative_to(REPO_ROOT).as_posix()


def test_get_agent_actions_returns_groups_actions_and_blocked_with_reason(client: TestClient) -> None:
    resp = client.get("/api/v1/agent-actions")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    groups = {group["id"]: group for group in body["groups"]}
    assert list(groups) == ["consulta", "cards", "movimentacao", "execucao", "epicos", "discover", "notas"]
    assert groups["cards"] == {"id": "cards", "label": "Cards", "actions": ["create_card", "update_card", "update_card_handoff"]}
    assert "list_agent_actions" in groups["consulta"]["actions"]
    blocked = {item["name"]: item["reason"] for item in body["blocked"]}
    assert len(blocked) == 27
    assert blocked["delete_card"] == "irreversivel"
    assert blocked["delete_agent_tag"] == "irreversivel"
    assert blocked["update_agent"] == "configuracao"
    assert blocked["create_agent_tag"] == "configuracao"
    assert blocked["update_agent_tag"] == "configuracao"
    assert blocked["approve_epic"] == "aprovacao"
    assert {reason["id"] for reason in body["reasons"]} == {"irreversivel", "configuracao", "aprovacao"}
    listed = {name for group in body["groups"] for name in group["actions"]}
    assert listed.isdisjoint(blocked)


def test_get_agent_actions_exposes_the_sections_each_action_reads(client: TestClient) -> None:
    resp = client.get("/api/v1/agent-actions")
    assert resp.status_code == 200, resp.text
    reads = resp.json()["reads"]
    assert reads["get_card_chain"] == ["card", "handoff"]
    assert reads["get_epic"] == ["epic"]
    assert "list_agents" not in reads
    assert "delete_card" not in reads
    assert {section for sections in reads.values() for section in sections} <= {"card", "epic", "scope", "handoff"}


def test_get_agent_actions_requires_sign_in(anonymous_client: TestClient) -> None:
    assert anonymous_client.get("/api/v1/agent-actions").status_code == 401


def test_the_openapi_document_tags_the_route(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    assert schema["paths"]["/api/v1/agent-actions"]["get"]["tags"] == ["agent-actions"]
    assert "agent-actions" in {tag["name"] for tag in schema["tags"]}


def test_reads_metadata_maps_epic_card_and_handoff_actions() -> None:
    reads = get_catalog().reads
    assert reads["get_epic"] == reads["get_epic_report"] == reads["list_epic_cards"] == ("epic",)
    assert reads["get_card"] == ("card",)
    assert reads["get_card_handoff"] == ("handoff",)
    assert reads["get_kanban_board"] == reads["list_card_runs"] == reads["get_card_logs"] == ("card",)
    assert reads["get_card_chain"] == ("card", "handoff")
    assert reads["list_epics"] == ("epic",)
    assert set(reads) <= get_catalog().selectable


# Read-only actions that return no card, epic, scope or handoff data (the card context a manifest can exclude).
NO_CONTEXT_QUERIES = frozenset(
    {
        "get_current_user",
        "list_projects",
        "get_project",
        "list_project_repositories",
        "get_global_settings",
        "list_agents",
        "list_agent_tags",
        "get_agent",
        "list_models",
        "get_pipeline",
        "list_boards",
        "list_repo_templates",
        "list_agent_actions",
    }
)


def test_every_query_action_declares_reads_or_is_listed_as_reading_no_context() -> None:
    catalog = get_catalog()
    consulta = next(group for group in catalog.groups if group.id == "consulta")
    undeclared = {name for name in consulta.actions if name not in catalog.reads and name not in NO_CONTEXT_QUERIES}
    assert undeclared == set()
    assert NO_CONTEXT_QUERIES <= set(consulta.actions)
    assert NO_CONTEXT_QUERIES.isdisjoint(catalog.reads)


@pytest.mark.parametrize("reads", [[], ["inexistente"], ["card", "card"], "card"])
def test_the_loader_rejects_an_invalid_reads(reads: Any) -> None:
    raw = copy.deepcopy(_raw())
    raw["actions"].append({"name": "brand_new", "group": "cards", "reads": reads})
    with pytest.raises(AgentActionsError, match="invalid 'reads'"):
        parse_catalog(raw)


def test_the_loader_rejects_reads_on_a_blocked_action() -> None:
    raw = copy.deepcopy(_raw())
    raw["actions"].append({"name": "brand_new", "blocked": True, "reason": "irreversivel", "reads": ["card"]})
    with pytest.raises(AgentActionsError, match="invalid 'reads'"):
        parse_catalog(raw)
