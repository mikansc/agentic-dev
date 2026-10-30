"""Cards run the agents of their own board's columns (feature 026, SC-004)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import AGENT, default_board, make_agent, make_project, set_card, set_column_pipelines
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


def test_delivery_cards_only_on_the_default_board(client: TestClient) -> None:
    project = make_project(client)
    spec = _board(client, project["id"])
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    body = {"title": "T", "delivery_id": delivery["id"], "board_id": spec["id"]}
    response = client.post(f"/api/v1/projects/{project['id']}/cards", json=body)
    assert (response.status_code, response.json()["code"]) == (422, "delivery_card_board")
    standalone = _card(client, project["id"], spec["id"])
    linked = client.patch(f"/api/v1/cards/{standalone['id']}", json={"delivery_id": delivery["id"]})
    assert (linked.status_code, linked.json()["code"]) == (422, "delivery_card_board")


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
