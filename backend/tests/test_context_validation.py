"""Chain validation and manifest alerts (epic 04edd5a0, D10-D13, D20)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PipelineScope, PipelineStep
from app.schemas.context_manifest import ContextManifest, ContextProduce
from app.services.context_validation import ChainAgent, agent_warnings, chain_errors
from tests.conftest import chain_card, default_board, make_agent, make_project, run_db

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
def test_editing_a_manifest_that_breaks_a_chain_is_blocked_with_usages(client: TestClient) -> None:
    project = make_project(client)
    producer = make_agent(client, project["id"], name="Producer", context_manifest=PRODUCES)
    reader = make_agent(client, project["id"], name="Reader", context_manifest=PREVIOUS)
    assert _pipeline(client, project, [{"agent_id": producer["id"]}, {"agent_id": reader["id"]}]).status_code == 200
    url = f"/api/v1/projects/{project['id']}/agents/{producer['id']}"
    blocked = client.patch(url, json={"context_manifest": {"produce": None}})
    assert blocked.status_code == 409, blocked.text
    body = blocked.json()
    assert body["code"] == "manifest_breaks_chain"
    usage = body["usages"][0]
    assert (usage["project_name"], usage["target"], usage["board_prefix"]) == (project["name"], "doing", usage["board_prefix"])
    assert usage["board_name"] and usage["target_name"]
    assert client.get(url).json()["version"] == 1
    # A change that keeps the chain valid goes through.
    ok = client.patch(url, json={"context_manifest": {"produce": {"default_fields": ["risks"]}}})
    assert ok.status_code == 200, ok.text


def test_a_global_agent_edit_is_blocked_by_a_chain_of_another_project(client: TestClient) -> None:
    owner = make_project(client)
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    producer = make_agent(client, owner["id"], name="Shared", is_global=True, context_manifest=PRODUCES)
    reader = make_agent(client, other["id"], name="Reader", context_manifest=PREVIOUS)
    assert _pipeline(client, other, [{"agent_id": producer["id"]}, {"agent_id": reader["id"]}]).status_code == 200
    resp = client.patch(
        f"/api/v1/projects/{owner['id']}/agents/{producer['id']}", json={"context_manifest": {"produce": None}}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["usages"][0]["project_name"] == "Other"


def test_an_already_broken_chain_does_not_block_unrelated_edits(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    reader = make_agent(client, project["id"], name="Reader", context_manifest=PREVIOUS)

    # Seed directly a chain that is already invalid: the reader is the first step, with nothing before it.
    async def seed(session: AsyncSession) -> None:
        session.add(
            PipelineStep(
                project_id=uuid.UUID(project["id"]),
                board_id=uuid.UUID(board["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                position=0,
                agent_id=uuid.UUID(reader["id"]),
            )
        )

    run_db(seed)
    url = f"/api/v1/projects/{project['id']}/agents/{reader['id']}"
    # The edit leaves the already invalid chain as it was, so it must not be blocked by it.
    resp = client.patch(url, json={"context_manifest": {**PREVIOUS, "produce": {"default_fields": ["risks"]}}})
    assert resp.status_code == 200, resp.text


def test_saving_a_column_is_not_blocked_by_an_invalid_chain_in_another_column(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    reader = make_agent(client, project["id"], name="Reader", context_manifest=PREVIOUS)
    plain = make_agent(client, project["id"], name="Plain")

    async def seed(session: AsyncSession) -> None:
        session.add(
            PipelineStep(
                project_id=uuid.UUID(project["id"]),
                board_id=uuid.UUID(board["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                position=0,
                agent_id=uuid.UUID(reader["id"]),
            )
        )

    run_db(seed)
    other = _pipeline(client, project, [{"agent_id": plain["id"]}], column="review")
    assert other.status_code == 200, other.text
    same = _pipeline(client, project, [{"agent_id": reader["id"]}], column="doing")
    assert same.status_code == 422, same.text


def test_agent_detail_warns_outside_kanban_and_command_without_prompt(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Solo", command="run.sh", context_manifest={"read": {"scope": True}})
    detail = client.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").json()
    assert {w["code"] for w in detail["warnings"]} == {"command_without_prompt", "outside_kanban"}
    plain = make_agent(client, project["id"], name="Plain")
    assert client.get(f"/api/v1/projects/{project['id']}/agents/{plain['id']}").json()["warnings"] == []


def test_removing_conflicting_actions_clears_the_warning_on_detail_and_pipeline(client: TestClient) -> None:
    """RF-12: the alert is derived on read, so saving without the conflict drops it everywhere."""
    project = make_project(client)
    agent = make_agent(
        client,
        project["id"],
        name="Reader",
        actions=["get_card", "get_epic"],
        context_manifest={"read": {"card": False}},
    )
    assert _pipeline(client, project, [{"agent_id": agent["id"]}]).status_code == 200
    board = default_board(client, project["id"])
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"

    def codes() -> tuple[set[str], set[str]]:
        detail = {w["code"] for w in client.get(url).json()["warnings"]}
        step = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()["columns"]["doing"][0]["warnings"]
        return detail, {w["code"] for w in step}

    assert codes() == ({"action_reads_excluded_section"}, {"action_reads_excluded_section"})
    saved = client.patch(url, json={"actions": ["get_epic"]})
    assert saved.status_code == 200, saved.text
    assert codes() == (set(), set())


def test_a_project_agent_cannot_be_edited_from_another_project(client: TestClient) -> None:
    owner = make_project(client)
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    agent = make_agent(client, owner["id"], name="Mine")
    resp = client.patch(f"/api/v1/projects/{other['id']}/agents/{agent['id']}", json={"context_manifest": {}})
    assert resp.status_code == 404
