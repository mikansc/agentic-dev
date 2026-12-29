"""Chain validation and manifest alerts (epic 04edd5a0, D10-D13, D20)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.schemas.context_manifest import ContextManifest, ContextProduce
from app.services.context_validation import ChainAgent, agent_warnings, chain_errors
from tests.conftest import chain_card, default_board, make_agent, make_project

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


def test_saving_a_chain_with_previous_step_without_producer_is_blocked(client: TestClient) -> None:
    project = make_project(client)
    plain = make_agent(client, project["id"], name="Plain")
    reader = make_agent(client, project["id"], name="Reader", context_manifest=PREVIOUS)
    first = _pipeline(client, project, [{"agent_id": reader["id"]}])
    assert first.status_code == 422 and first.json()["code"] == "chain_invalid", first.text
    second = _pipeline(client, project, [{"agent_id": plain["id"]}, {"agent_id": reader["id"]}])
    assert second.status_code == 422
    assert second.json()["errors"][0]["loc"] == ["columns", "doing", 1]
    assert "Plain" in second.json()["errors"][0]["msg"]
    producer = make_agent(client, project["id"], name="Producer", context_manifest=PRODUCES)
    ok = _pipeline(client, project, [{"agent_id": producer["id"]}, {"agent_id": reader["id"]}])
    assert ok.status_code == 200, ok.text


def test_pipeline_alerts_do_not_block_and_show_on_the_step(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(
        client, project["id"], name="Cmd", command="run.sh", context_manifest={"read": {"extras": ["plan"]}}
    )
    response = _pipeline(client, project, [{"agent_id": agent["id"]}])
    assert response.status_code == 200, response.text
    codes = {w["code"] for w in response.json()["columns"]["doing"][0]["warnings"]}
    assert codes == {"extra_without_producer", "command_without_prompt"}
    board = default_board(client, project["id"])
    again = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()["columns"]["doing"][0]["warnings"]
    assert {w["code"] for w in again} == codes




def test_card_chain_view_carries_the_alerts_of_each_step(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Cmd", command="run.sh")
    plain = make_agent(client, project["id"], name="Plain")
    assert _pipeline(client, project, [{"agent_id": agent["id"]}, {"agent_id": plain["id"]}]).status_code == 200
    card = chain_card(client, project["id"])
    steps = client.get(f"/api/v1/cards/{card['id']}/chain").json()["steps"]
    assert [w["code"] for w in steps[0]["warnings"]] == ["command_without_prompt"]
    assert steps[1]["warnings"] == []
