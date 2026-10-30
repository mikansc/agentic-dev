"""Handoff flags of board columns (feature 027, US2, research R11)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import default_board, make_agent, make_project, set_column_pipelines


def _current(client: TestClient, board_id: str) -> dict[str, Any]:
    data: dict[str, Any] = client.get(f"/api/v1/boards/{board_id}/columns").json()
    return data


def _put(client: TestClient, board_id: str, **flags: dict[str, bool]) -> Any:
    """PUT /columns keeping every column as it is, with `flags[key]` merged into that column."""
    current = _current(client, board_id)
    columns = [
        {"key": c["key"], "name": c["name"], "auto_advance": c["auto_advance"], **flags.get(c["key"], {})}
        for c in current["columns"]
    ]
    return client.put(
        f"/api/v1/boards/{board_id}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    )


def _flags(client: TestClient, board_id: str) -> dict[str, tuple[bool, bool]]:
    return {c["key"]: (c["handoff_produces"], c["handoff_consumes"]) for c in _current(client, board_id)["columns"]}


def _with_agent(client: TestClient, project_id: str, *columns: str) -> None:
    agent = make_agent(client, project_id, name="Dev")
    set_column_pipelines(client, project_id, {c: ([{"agent_id": agent["id"]}], False) for c in columns})


def _error_msgs(response: Any) -> list[str]:
    return [e["msg"] for e in response.json()["errors"]]


def test_flags_default_to_off(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    assert set(_flags(client, board["id"]).values()) == {(False, False)}
    created = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Spec", "prefix": "SPEC"}).json()
    assert set(_flags(client, created["id"]).values()) == {(False, False)}


def test_producing_column_with_agents_and_consuming_final_column_persist(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    _with_agent(client, project["id"], "doing", "production")
    response = _put(
        client,
        board["id"],
        doing={"handoff_produces": True},
        review={"handoff_consumes": True},
        production={"handoff_consumes": True},
    )
    assert response.status_code == 200, response.text
    flags = _flags(client, board["id"])
    assert flags["doing"] == (True, False)
    assert flags["review"] == (False, True)
    assert flags["production"] == (False, True)


def test_producing_requires_agents(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    response = _put(client, board["id"], doing={"handoff_produces": True})
    assert (response.status_code, response.json()["code"]) == (422, "columns_invalid")
    assert _error_msgs(response) == ["column_handoff_requires_agents"]


def test_new_column_cannot_produce_before_it_has_agents(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    current = _current(client, board["id"])
    columns = [{"key": c["key"], "name": c["name"]} for c in current["columns"]]
    columns.insert(1, {"key": None, "name": "Spec", "handoff_produces": True})
    response = client.put(
        f"/api/v1/boards/{board['id']}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    )
    assert response.status_code == 422
    assert _error_msgs(response) == ["column_handoff_requires_agents"]


def test_initial_column_takes_no_handoff(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    for flag in ("handoff_produces", "handoff_consumes"):
        response = _put(client, board["id"], backlog={flag: True})
        assert response.status_code == 422
        assert _error_msgs(response) == ["column_handoff_initial"]


def test_custom_column_supports_the_flags(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    current = _current(client, board["id"])
    columns = [{"key": c["key"], "name": c["name"]} for c in current["columns"]]
    columns.insert(1, {"key": None, "name": "QA"})
    saved = client.put(
        f"/api/v1/boards/{board['id']}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    ).json()["columns"]
    custom = saved[1]["key"]
    _with_agent(client, project["id"], custom)
    response = _put(client, board["id"], **{custom: {"handoff_produces": True, "handoff_consumes": True}})
    assert response.status_code == 200, response.text
    assert _flags(client, board["id"])[custom] == (True, True)


def test_pipeline_cannot_empty_a_producing_column(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    _with_agent(client, project["id"], "doing")
    assert _put(client, board["id"], doing={"handoff_produces": True}).status_code == 200
    response = client.put(f"/api/v1/boards/{board['id']}/pipeline", json={"columns": {"doing": []}})
    assert response.status_code == 422
    assert _error_msgs(response) == ["column_handoff_requires_agents"]
    # Other columns can still be emptied.
    assert client.put(f"/api/v1/boards/{board['id']}/pipeline", json={"columns": {"review": []}}).status_code == 200
