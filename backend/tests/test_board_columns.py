"""Columns of a board: replace, version, fixed columns, removal rules (feature 026, research R9/R10)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import default_board, make_agent, make_project, set_card, set_column_pipelines


def _read(client: TestClient, board_id: str) -> dict[str, Any]:
    return client.get(f"/api/v1/boards/{board_id}/columns").json()


def _put(client: TestClient, board_id: str, columns: list[dict[str, Any]], version: int | None = None) -> Any:
    expected = _read(client, board_id)["columns_version"] if version is None else version
    return client.put(f"/api/v1/boards/{board_id}/columns", json={"expected_version": expected, "columns": columns})


def _writes(columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: c[k] for k in ("key", "name", "description", "auto_advance")} for c in columns]


def _setup(client: TestClient) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    project = make_project(client)
    board = default_board(client, project["id"])
    return project, board, _writes(_read(client, board["id"])["columns"])


def test_add_rename_describe_and_reorder(client: TestClient) -> None:
    _, board, columns = _setup(client)
    columns[1]["name"] = "A fazer"
    columns[2]["description"] = "  Em andamento  "
    columns.insert(1, {"key": None, "name": "Spec review", "description": None, "auto_advance": True})
    columns[3], columns[4] = columns[4], columns[3]
    response = _put(client, board["id"], columns)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["columns_version"] == 1
    assert [(c["name"], c["description"]) for c in saved["columns"]] == [
        ("Backlog", None),
        ("Spec review", None),
        ("A fazer", None),
        ("Review", None),
        ("Doing", "Em andamento"),
        ("Staging", None),
        ("Production", None),
    ]
    assert saved["columns"][1]["key"].startswith("c_") and saved["columns"][1]["auto_advance"] is True


def test_stale_version_is_rejected(client: TestClient) -> None:
    _, board, columns = _setup(client)
    assert _put(client, board["id"], columns, version=0).status_code == 200
    response = _put(client, board["id"], columns, version=0)
    assert (response.status_code, response.json()["code"]) == (409, "columns_changed")


def test_fixed_columns_limits_and_names(client: TestClient) -> None:
    _, board, columns = _setup(client)
    invalid = [
        columns[1:],  # no initial column
        columns[:-1],  # no final column
        [columns[1], columns[0], *columns[2:]],  # initial moved
        [*columns[:-2], columns[-1], columns[-2]],  # final moved
        [columns[0], *({"key": None, "name": f"C{i}"} for i in range(11)), columns[-1]],  # 13 columns
        [columns[0], {"key": None, "name": "backlog"}, columns[-1]],  # duplicated name (case-insensitive)
        [columns[0], {"key": "nope", "name": "X"}, columns[-1]],  # unknown key
        [columns[0], {"key": None, "name": "X", "description": "d" * 81}, columns[-1]],
    ]
    for body in invalid:
        response = _put(client, board["id"], body)
        assert (response.status_code, response.json()["code"]) == (422, "columns_invalid"), body
    # Renaming the fixed columns is allowed; the final column never auto-advances.
    columns[0]["name"], columns[-1]["name"], columns[-1]["auto_advance"] = "Entrada", "Prod", True
    saved = _put(client, board["id"], columns).json()["columns"]
    assert (saved[0]["name"], saved[-1]["name"], saved[-1]["auto_advance"]) == ("Entrada", "Prod", False)


def test_remove_column_with_active_cards_is_blocked(client: TestClient) -> None:
    project, board, columns = _setup(client)
    cards = [client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": f"t{i}"}).json() for i in range(3)]
    for card in cards:
        set_card(card["id"], column="todo")
    without_todo = [c for c in columns if c["key"] != "todo"]
    response = _put(client, board["id"], without_todo)
    assert (response.status_code, response.json()["code"], response.json()["active_cards"]) == (
        409,
        "column_has_cards",
        3,
    )
    assert "Há 3 cards ativos nesta coluna" in response.json()["detail"]
    assert next(c for c in _read(client, board["id"])["columns"] if c["key"] == "todo")["active_cards"] == 3


def test_removed_column_keeps_archived_cards_and_drops_its_agents(client: TestClient) -> None:
    project, board, columns = _setup(client)
    agent = make_agent(client, project["id"])
    set_column_pipelines(client, project["id"], {"todo": ([{"agent_id": agent["id"]}], False)})
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "t"}).json()
    set_card(card["id"], column="todo", is_archived=True)
    response = _put(client, board["id"], [c for c in columns if c["key"] != "todo"])
    assert response.status_code == 200, response.text
    assert "todo" not in client.get(f"/api/v1/boards/{board['id']}/pipeline").json()["columns"]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "todo"
    # The agent is no longer used, so it can be deleted.
    assert client.delete(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").status_code == 204


def test_board_pipeline_rejects_unknown_columns(client: TestClient) -> None:
    project, board, _ = _setup(client)
    agent = make_agent(client, project["id"])
    body = {"columns": {"nope": [{"agent_id": agent["id"]}]}}
    response = client.put(f"/api/v1/boards/{board['id']}/pipeline", json=body)
    assert response.status_code == 422
    assert response.json()["errors"] == [{"loc": ["columns", "nope"], "msg": "Column not found in board"}]
