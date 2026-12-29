"""Chain validation and manifest alerts (epic 04edd5a0, D10-D13, D20)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.schemas.context_manifest import ContextManifest, ContextProduce
from app.services.context_validation import ChainAgent, agent_warnings, chain_errors
from tests.conftest import default_board, make_agent, make_project

PREVIOUS = {"read": {"source": "previous_step"}}
PRODUCES = {"produce": {"default_fields": ["summary"], "extras": []}}


def _agent(name: str, manifest: ContextManifest | None = None, **kwargs: Any) -> ChainAgent:
    return ChainAgent(uuid.uuid4(), name, manifest or ContextManifest(), **kwargs)


def _pipeline(client: TestClient, project: dict[str, Any], steps: list[dict[str, Any]], column: str = "doing") -> Any:
    board = default_board(client, project["id"])
    return client.put(f"/api/v1/boards/{board['id']}/pipeline", json={"columns": {column: steps}})


def test_previous_step_needs_a_previous_producer() -> None:
    producer = _agent("Plan", ContextManifest(produce=ContextProduce()))
    silent = _agent("Silent")
    reader = _agent("Dev", ContextManifest.model_validate(PREVIOUS))
    assert chain_errors("doing", [producer, reader]) == []
    assert chain_errors("doing", [reader])[0].step_index == 0
    errors = chain_errors("doing", [silent, reader])
    assert [(e.step_index, e.agent_name) for e in errors] == [(1, "Dev")]
    assert "Silent" in errors[0].message and "handoff" in errors[0].message


def test_alerts_extra_without_producer_excluded_section_and_command() -> None:
    manifest = ContextManifest.model_validate({"read": {"card": False, "extras": ["plan"]}})
    agent = _agent("Dev", manifest, actions=("get_card", "get_epic"), command="run.sh")
    codes = sorted(w.code for w in agent_warnings(agent, board_extras=frozenset()))
    assert codes == ["action_reads_excluded_section", "command_without_prompt", "extra_without_producer"]
    assert agent_warnings(agent, board_extras=None) != []
    ok = _agent("Dev", manifest, actions=("get_epic",), command="run.sh {prompt}")
    assert agent_warnings(ok, board_extras=frozenset({"plan"})) == []


