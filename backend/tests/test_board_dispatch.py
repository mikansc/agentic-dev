"""Cards run the agents of their own board's columns (feature 026, SC-004)."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.core.agent_actions import get_catalog
from tests.conftest import (
    AGENT,
    default_board,
    make_agent,
    make_project,
    set_card,
    set_column_pipelines,
    sync_runner,
)
from tests.test_websocket_protocol import register


def _board(client: TestClient, project_id: str, name: str = "Speckit", prefix: str = "SPEC") -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/boards", json={"name": name, "prefix": prefix})
    assert response.status_code == 201, response.text
    return response.json()


def _card(client: TestClient, project_id: str, board_id: str | None = None) -> dict[str, Any]:
    body = {"title": "Fix login", **({"board_id": board_id} if board_id else {})}
    response = client.post(f"/api/v1/projects/{project_id}/cards", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _columns(client: TestClient, board_id: str, columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    version = client.get(f"/api/v1/boards/{board_id}/columns").json()["columns_version"]
    response = client.put(f"/api/v1/boards/{board_id}/columns", json={"expected_version": version, "columns": columns})
    assert response.status_code == 200, response.text
    return response.json()["columns"]


def test_same_column_key_on_two_boards_dispatches_only_the_cards_board_agents(client: TestClient) -> None:
    project = make_project(client)
    main = default_board(client, project["id"])
    spec = _board(client, project["id"])
    dev = make_agent(client, project["id"], name="Dev")
    writer = make_agent(client, project["id"], name="Spec Writer")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)}, board_id=main["id"])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": writer["id"]}], False)}, board_id=spec["id"])
    card = _card(client, project["id"], spec["id"])

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
    assert dispatch["type"] == "JOB_DISPATCH"
    assert [s["name"] for s in dispatch["steps"]] == ["Spec Writer"]
    assert (dispatch["column"], dispatch["column_name"], dispatch["board_name"]) == ("doing", "Doing", "Speckit")


def test_custom_column_dispatch_carries_its_name_and_auto_advances_by_position(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    current = client.get(f"/api/v1/boards/{board['id']}/columns").json()["columns"]
    columns = [{"key": c["key"], "name": c["name"], "auto_advance": False} for c in current]
    columns.insert(1, {"key": None, "name": "Spec review", "auto_advance": True})
    saved = _columns(client, board["id"], columns)
    custom = saved[1]
    assert custom["key"].startswith("c_") and len(custom["key"]) == 10
    agent = make_agent(client, project["id"], **AGENT)
    set_column_pipelines(client, project["id"], {custom["key"]: ([{"agent_id": agent["id"]}], True)})
    card = _card(client, project["id"])

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": custom["key"]})
        dispatch = runner.receive_json()
        assert (dispatch["column"], dispatch["column_name"], dispatch["actions"]) == (custom["key"], "Spec review", [])
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    # The next column by position is "todo", which has no agents.
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "todo"


def test_move_to_a_column_of_another_board_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    spec = _board(client, project["id"])
    current = client.get(f"/api/v1/boards/{spec['id']}/columns").json()["columns"]
    columns = [{"key": c["key"], "name": c["name"]} for c in current]
    columns.insert(1, {"key": None, "name": "Spec"})
    custom = _columns(client, spec["id"], columns)[1]["key"]
    card = _card(client, project["id"], board["id"])
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": custom})
    assert (response.status_code, response.json()["code"]) == (422, "column_not_in_board")


def test_final_column_archives_and_is_the_only_one_that_can(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])
    set_card(card["id"], column="staging")
    assert client.post(f"/api/v1/cards/{card['id']}/archive").status_code == 409
    moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"}).json()
    # No agents in the final column: entering it archives the card.
    assert (moved["column"], moved["is_archived"]) == ("production", True)


def test_epic_cards_live_on_any_board(client: TestClient) -> None:
    """Feature 029 (FR-025) lifts the "delivery cards only on the default board" rule of feature 026."""
    project = make_project(client)
    spec = _board(client, project["id"])
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    body = {"title": "T", "epic_id": epic["id"], "board_id": spec["id"]}
    response = client.post(f"/api/v1/projects/{project['id']}/cards", json=body)
    assert response.status_code == 201, response.text
    assert (response.json()["board_id"], response.json()["epic_id"]) == (spec["id"], epic["id"])
    standalone = _card(client, project["id"], spec["id"])
    linked = client.patch(f"/api/v1/cards/{standalone['id']}", json={"epic_id": epic["id"]})
    assert linked.status_code == 200 and linked.json()["epic_id"] == epic["id"]


def test_board_lists_only_the_requested_board(client: TestClient) -> None:
    project = make_project(client)
    spec = _board(client, project["id"])
    on_default, on_spec = _card(client, project["id"]), _card(client, project["id"], spec["id"])
    default_cards = client.get(f"/api/v1/projects/{project['id']}/board").json()
    spec_cards = client.get(f"/api/v1/projects/{project['id']}/board", params={"board_id": spec["id"]}).json()
    assert [c["id"] for c in default_cards] == [on_default["id"]]
    assert [c["id"] for c in spec_cards] == [on_spec["id"]]


def test_card_by_key(client: TestClient) -> None:
    project = make_project(client)
    spec = _board(client, project["id"])
    card = _card(client, project["id"], spec["id"])
    found = client.get(f"/api/v1/projects/{project['id']}/cards/by-key/spec-1")
    assert found.status_code == 200 and found.json()["id"] == card["id"]
    for key in ("SPEC-2", "NOPE-1", "garbage"):
        missing = client.get(f"/api/v1/projects/{project['id']}/cards/by-key/{key}")
        assert (missing.status_code, missing.json()["code"]) == (404, "card_not_found")


def test_type_only_edit_does_not_dispatch_the_column_agents(client: TestClient) -> None:
    """The type edit in a non-Backlog column changes nothing but the type (D2): no job is started."""
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    card = _card(client, project["id"])
    set_card(card["id"], column="doing")

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = client.patch(f"/api/v1/cards/{card['id']}", json={"type": "bug"})
        assert response.status_code == 200, response.text
        sent = sync_runner(runner)

    assert [message for message in sent if message["type"] == "JOB_DISPATCH"] == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["type"]) == ("doing", "idle", "bug")
    assert client.get(f"/api/v1/cards/{card['id']}/runs").json() == []


def test_job_dispatch_carries_github_issue_number_or_null(client: TestClient) -> None:
    """D3: card dispatch includes github_issue_number when linked, null otherwise, leaving description intact."""
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    with_issue = client.post(
        f"/api/v1/projects/{project['id']}/cards",
        json={"title": "Linked", "description": "Original body", "github_issue_number": 123},
    ).json()
    without_issue = client.post(
        f"/api/v1/projects/{project['id']}/cards",
        json={"title": "Plain", "description": "Plain body"},
    ).json()

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{with_issue['id']}/move", json={"column": "doing"})
        dispatch_with = runner.receive_json()
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": with_issue["id"], "job_id": dispatch_with["job_id"], "status": "success"}
        )
        sync_runner(runner)
        client.post(f"/api/v1/cards/{without_issue['id']}/move", json={"column": "doing"})
        dispatch_without = runner.receive_json()

    assert dispatch_with["type"] == "JOB_DISPATCH"
    assert dispatch_with["github_issue_number"] == 123
    assert dispatch_with["card_key"] == with_issue["key"]
    assert dispatch_without["card_key"] == without_issue["key"]
    assert dispatch_with["description"] == "Original body"
    assert dispatch_without["type"] == "JOB_DISPATCH"
    assert dispatch_without["github_issue_number"] is None
    assert dispatch_without["description"] == "Plain body"


def _doing_card(client: TestClient, project: dict[str, Any], **agent: Any) -> dict[str, Any]:
    dev = make_agent(client, project["id"], name="Dev", **agent)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    return _card(client, project["id"])


def test_card_job_carries_the_selection_and_everything_else_denied(client: TestClient) -> None:
    catalog = get_catalog()
    project = make_project(client)
    card = _doing_card(client, project, actions=["get_card", "list_projects"])

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    [step] = dispatch["steps"]
    assert step["restricted"] is True
    assert step["actions"] == ["get_card", "list_projects"]
    # The expectation is built from the catalog file, not from the function under test.
    expected = sorted((catalog.selectable | catalog.blocked_names) - {"get_card", "list_projects"})
    assert step["denied_actions"] == expected
    assert {"get_card", "list_projects"}.isdisjoint(step["denied_actions"])
    assert {"delete_card", "approve_epic", "create_agent"} <= set(step["denied_actions"])
    assert "create_card" in step["denied_actions"] and "move_card" in step["denied_actions"]
    run = client.get(f"/api/v1/cards/{card['id']}/runs").json()[0]
    assert run["agent_snapshot"]["actions"] == ["get_card", "list_projects"]
    assert run["agent_snapshot"]["restricted"] is True


def test_card_job_of_an_agent_without_actions_is_restricted_with_the_whole_catalog_denied(client: TestClient) -> None:
    catalog = get_catalog()
    project = make_project(client)
    card = _doing_card(client, project)

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    [step] = dispatch["steps"]
    assert step["restricted"] is True and step["actions"] == []
    assert set(step["denied_actions"]) == catalog.selectable | catalog.blocked_names


def test_a_stale_selection_naming_a_blocked_action_still_denies_it() -> None:
    from app.core.agent_actions import denied_actions

    assert "delete_card" in denied_actions(["delete_card", "get_card"])
    assert "get_card" not in denied_actions(["delete_card", "get_card"])


def test_steps_of_other_jobs_carry_no_restriction_on_the_wire() -> None:
    """Discover, epic and card generation build their steps without `restrict`: the three keys are not sent, even
    when the agent has a selection (D6, D12)."""
    from app.schemas.agents import StepSpec

    base = {"step_index": 0, "agent_id": uuid.uuid4(), "version": 1, "name": "A", "prompt": "p"}
    plain = StepSpec(**base, actions=["get_card"]).model_dump(mode="json")
    assert {"restricted", "actions", "denied_actions"}.isdisjoint(plain)
    restricted = StepSpec(**base, actions=[], restricted=True, denied_actions=["x"]).model_dump(mode="json")
    assert (restricted["restricted"], restricted["actions"], restricted["denied_actions"]) == (True, [], ["x"])


def test_runner_at_v18_gets_no_card_job_and_the_card_waits_with_a_notice(client: TestClient) -> None:
    project = make_project(client)
    card = _doing_card(client, project)

    with client.websocket_connect("/ws/runners") as old:
        register(old, project["runner_token"], protocol_version=18)
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        assert [m["type"] for m in sync_runner(old)] == []
        queued = client.get(f"/api/v1/cards/{card['id']}").json()
        assert queued["status"] == "queued"
        assert "Runner desatualizado" in queued["last_error"]
        assert client.get(f"/api/v1/cards/{card['id']}/runs").json() == []

    with client.websocket_connect("/ws/runners") as current:
        register(current, project["runner_token"], name="new-laptop")
        dispatched = [m for m in sync_runner(current) if m["type"] == "JOB_DISPATCH"]
    assert len(dispatched) == 1 and dispatched[0]["task_id"] == card["id"]
    assert json.dumps(dispatched[0]["steps"][0]["restricted"]) == "true"
    assert client.get(f"/api/v1/cards/{card['id']}").json()["last_error"] is None
