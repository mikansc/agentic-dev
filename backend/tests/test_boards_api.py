"""Boards of a project: list, create, edit, default and delete (feature 026, contracts/rest-api.md)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import default_board, make_agent, make_project, set_card, set_column_pipelines
from tests.test_websocket_protocol import receive_until


def _create(client: TestClient, project_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/projects/{project_id}/boards", json={"name": "Speckit", "prefix": "spec", **body})


def _boards(client: TestClient, project_id: str) -> list[dict[str, Any]]:
    return client.get(f"/api/v1/projects/{project_id}/boards").json()


# ---------- reads ----------


def test_new_project_has_one_default_board(client: TestClient) -> None:
    project = make_project(client, name="agentic-dev")
    [board] = _boards(client, project["id"])
    assert (board["name"], board["prefix"], board["is_default"], board["active_cards"]) == (
        "Kanban - agentic-dev",
        "AD",
        True,
        0,
    )
    columns = client.get(f"/api/v1/boards/{board['id']}/columns").json()
    assert columns["columns_version"] == 0
    assert [(c["key"], c["name"], c["role"]) for c in columns["columns"]] == [
        ("backlog", "Backlog", "initial"),
        ("todo", "To Do", "free"),
        ("doing", "Doing", "free"),
        ("review", "Review", "free"),
        ("staging", "Staging", "free"),
        ("production", "Production", "final"),
    ]


def test_list_is_default_first_then_by_creation_with_active_cards(client: TestClient) -> None:
    project = make_project(client)
    b = _create(client, project["id"], name="B", prefix="BB").json()
    a = _create(client, project["id"], name="A", prefix="AA").json()
    client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "x", "board_id": a["id"]})
    boards = _boards(client, project["id"])
    assert [x["prefix"] for x in boards] == ["DE", "BB", "AA"]
    assert [x["active_cards"] for x in boards] == [0, 0, 1]


def test_by_prefix_ignores_case(client: TestClient) -> None:
    project = make_project(client)
    created = _create(client, project["id"]).json()
    found = client.get(f"/api/v1/projects/{project['id']}/boards/by-prefix/spec")
    assert found.status_code == 200 and found.json()["id"] == created["id"]
    other = make_project(client, name="Other")
    missing = client.get(f"/api/v1/projects/{other['id']}/boards/by-prefix/SPEC")
    assert (missing.status_code, missing.json()["code"]) == (404, "board_not_found")


# ---------- create and edit ----------


def test_create_copies_the_default_columns_without_agents_and_the_global_auto_advance(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], True)})
    settings = client.get("/api/v1/settings").json()
    client.put(
        "/api/v1/settings",
        json={**settings, "new_project_auto_advance": {**settings["new_project_auto_advance"], "review": True}},
    )
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        response = _create(client, project["id"], description="  Fluxo speckit  ")
        assert response.status_code == 201, response.text
        event = receive_until(browser, lambda m: m["type"] == "BOARDS_UPDATED")
        assert event == {"type": "BOARDS_UPDATED", "project_id": project["id"]}
    board = response.json()
    assert (board["prefix"], board["description"], board["is_default"]) == ("SPEC", "Fluxo speckit", False)
    columns = client.get(f"/api/v1/boards/{board['id']}/columns").json()["columns"]
    assert {c["key"]: c["auto_advance"] for c in columns}["review"] is True
    pipeline = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()["columns"]
    assert all(steps == [] for steps in pipeline.values())


def test_create_validates_name_prefix_and_description(client: TestClient) -> None:
    project = make_project(client, name="Demo")
    _create(client, project["id"])
    cases = [
        ({"name": "speckit", "prefix": "XY"}, "board_name_taken"),
        ({"name": "Kanban - DEMO", "prefix": "XY"}, "board_name_taken"),
        ({"name": "Outro", "prefix": "SPEC"}, "prefix_taken"),
        ({"name": "Outro", "prefix": "S"}, "prefix_invalid"),
        ({"name": "Outro", "prefix": "S9"}, "prefix_invalid"),
        ({"name": "  ", "prefix": "XY"}, "board_name_invalid"),
        ({"name": "x" * 61, "prefix": "XY"}, "board_name_invalid"),
        ({"name": "Outro", "prefix": "XY", "description": "d" * 161}, "board_description_too_long"),
    ]
    for body, code in cases:
        response = _create(client, project["id"], **body)
        assert (response.status_code, response.json()["code"]) == (422, code), body
    assert len(_boards(client, project["id"])) == 2


def test_patch_edits_name_and_description_but_never_the_prefix(client: TestClient) -> None:
    project = make_project(client)
    board = _create(client, project["id"]).json()
    url = f"/api/v1/boards/{board['id']}"
    edited = client.patch(url, json={"name": "Speckit flow", "description": ""}).json()
    assert (edited["name"], edited["description"], edited["prefix"]) == ("Speckit flow", None, "SPEC")
    assert client.patch(url, json={"prefix": "NEW"}).status_code == 422
    assert client.patch(url, json={"is_default": False}).status_code == 422


# ---------- default and delete (US5) ----------


def test_make_default_switches_atomically_without_moving_cards(client: TestClient) -> None:
    project = make_project(client)
    old = default_board(client, project["id"])
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "stays"}).json()
    new = _create(client, project["id"]).json()
    assert client.patch(f"/api/v1/boards/{new['id']}", json={"is_default": True}).json()["is_default"] is True
    boards = _boards(client, project["id"])
    assert [(b["id"], b["is_default"]) for b in boards] == [(new["id"], True), (old["id"], False)]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["board_id"] == old["id"]

    # Epic cards created without a board go to the new default.
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    linked = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "t"}).json()
    assert linked["board_id"] == new["id"]


def test_delete_rules(client: TestClient) -> None:
    project = make_project(client)
    default = default_board(client, project["id"])
    response = client.delete(f"/api/v1/boards/{default['id']}")
    assert (response.status_code, response.json()["code"]) == (409, "board_is_default")

    board = _create(client, project["id"]).json()
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "x", "board_id": board["id"]}).json()
    response = client.delete(f"/api/v1/boards/{board['id']}")
    assert (response.status_code, response.json()["code"], response.json()["active_cards"]) == (
        409,
        "board_has_cards",
        1,
    )

    # Archived cards do not block, and go with the board.
    set_card(card["id"], is_archived=True)
    agent = make_agent(client, project["id"])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)}, board_id=board["id"])
    assert client.delete(f"/api/v1/boards/{board['id']}").status_code == 204
    assert [b["id"] for b in _boards(client, project["id"])] == [default["id"]]
    assert client.get(f"/api/v1/cards/{card['id']}").status_code == 404
    # Its agents are free again.
    assert client.delete(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").status_code == 204


def test_board_pipeline_accepts_global_agents_and_rejects_foreign_locals(client: TestClient) -> None:
    proj_a = make_project(client, name="A")
    proj_b = make_project(client, name="B")
    global_agent = make_agent(client, proj_a["id"], name="Global Worker", is_global=True)
    foreign_local = make_agent(client, proj_a["id"], name="Foreign Local", is_global=False)

    board_b = default_board(client, proj_b["id"])
    board_url = f"/api/v1/boards/{board_b['id']}/pipeline"

    saved = client.put(board_url, json={"columns": {"doing": [{"agent_id": global_agent["id"]}]}})
    assert saved.status_code == 200, saved.text
    steps = saved.json()["columns"]["doing"]
    assert len(steps) == 1
    assert steps[0]["agent_id"] == global_agent["id"]
    assert steps[0]["agent"]["is_global"] is True

    rejected = client.put(board_url, json={"columns": {"doing": [{"agent_id": foreign_local["id"]}]}})
    assert rejected.status_code == 422
    assert rejected.json()["errors"] == [
        {"loc": ["columns", "doing", 0, "agent_id"], "msg": "Agent not found in project"}
    ]
