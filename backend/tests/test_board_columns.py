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
    keys = ("key", "name", "description", "auto_advance", "role", "auto_merge", "auto_archive", "open_pr")
    return [{k: c[k] for k in keys} for c in columns]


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


def test_limits_and_names(client: TestClient) -> None:
    _, board, columns = _setup(client)
    invalid = [
        [columns[0], *({"key": None, "name": f"C{i}"} for i in range(11)), columns[-1]],  # 13 columns
        [columns[0], {"key": None, "name": "backlog"}, columns[-1]],  # duplicated name (case-insensitive)
        [columns[0], {"key": "nope", "name": "X"}, columns[-1]],  # unknown key
        [columns[0], {"key": None, "name": "X", "description": "d" * 81}, columns[-1]],
    ]
    for body in invalid:
        response = _put(client, board["id"], body)
        assert (response.status_code, response.json()["code"]) == (422, "columns_invalid"), body
    # Renaming the initial and final columns is allowed; the final column never auto-advances.
    columns[0]["name"], columns[-1]["name"], columns[-1]["auto_advance"] = "Entrada", "Prod", True
    saved = _put(client, board["id"], columns).json()["columns"]
    assert (saved[0]["name"], saved[-1]["name"], saved[-1]["auto_advance"]) == ("Entrada", "Prod", False)


def _reasons(response: Any) -> list[str]:
    body = response.json()
    assert (response.status_code, body["code"]) == (422, "column_roles_invalid"), response.text
    return [e["reason"] for e in body["errors"]]


def test_roles_must_be_exactly_one_initial_and_one_final(client: TestClient) -> None:
    _, board, columns = _setup(client)
    by_key = {c["key"]: c for c in columns}
    # Left out: the initial column, the final column.
    assert _reasons(_put(client, board["id"], columns[1:])) == ["no_initial"]
    assert _reasons(_put(client, board["id"], columns[:-1])) == ["no_final"]
    # Demoted to free with no replacement.
    demoted = [{**c, "role": "free"} if c["key"] == "backlog" else c for c in columns]
    assert _reasons(_put(client, board["id"], demoted)) == ["no_initial"]
    # Two of the same role.
    two_initial = [{**c, "role": "initial"} if c["key"] == "todo" else c for c in columns]
    assert _reasons(_put(client, board["id"], two_initial)) == ["multiple_initial"]
    two_final = [{**c, "role": "final"} if c["key"] == "staging" else c for c in columns]
    assert _reasons(_put(client, board["id"], two_final)) == ["multiple_final"]
    # Nothing was saved by the rejected requests.
    assert _read(client, board["id"])["columns_version"] == 0
    assert by_key["backlog"]["role"] == "initial" and by_key["production"]["role"] == "final"


def test_roles_can_move_to_other_columns_and_positions(client: TestClient) -> None:
    _, board, columns = _setup(client)
    swapped = [
        {**c, "role": {"backlog": "free", "todo": "initial", "staging": "final", "production": "free"}.get(c["key"], c["role"])}
        for c in columns
    ]
    saved = _put(client, board["id"], swapped).json()["columns"]
    assert {c["key"]: c["role"] for c in saved if c["role"] != "free"} == {"todo": "initial", "staging": "final"}
    # The options follow the final role: they turn off on production and start off on staging.
    flags = {c["key"]: (c["auto_merge"], c["auto_archive"]) for c in saved}
    assert flags["production"] == (False, False) and flags["staging"] == (False, False)
    # A final column in the middle of the board never auto-advances.
    swapped = [{**c, "auto_advance": True} for c in _writes(saved)]
    final = next(c for c in _put(client, board["id"], swapped).json()["columns"] if c["role"] == "final")
    assert final["auto_advance"] is False


def test_final_options_are_independent_and_only_for_the_final_column(client: TestClient) -> None:
    _, board, columns = _setup(client)
    assert [(c["auto_merge"], c["auto_archive"]) for c in columns if c["role"] == "final"] == [(True, True)]
    only_merge = [{**c, "auto_archive": False, "auto_merge": True} if c["role"] == "final" else c for c in columns]
    saved = _put(client, board["id"], only_merge).json()["columns"]
    assert [(c["key"], c["auto_merge"], c["auto_archive"]) for c in saved if c["auto_merge"] or c["auto_archive"]] == [
        ("production", True, False)
    ]
    # Sent on a free column they are ignored.
    ignored = [{**c, "auto_merge": True, "auto_archive": True} if c["key"] == "todo" else c for c in _writes(saved)]
    saved = _put(client, board["id"], ignored).json()["columns"]
    assert next(c for c in saved if c["key"] == "todo")["auto_merge"] is False
    # Left out of the request they keep their current value.
    kept = [{k: v for k, v in c.items() if k not in ("auto_merge", "auto_archive")} for c in columns]
    saved = _put(client, board["id"], kept).json()["columns"]
    assert next(c for c in saved if c["role"] == "final")["auto_merge"] is True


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


def test_open_pr_defaults_to_review_and_allows_at_most_one_column(client: TestClient) -> None:
    _, board, columns = _setup(client)
    assert [c["key"] for c in columns if c["open_pr"]] == ["review"]

    two_open_pr = [{**c, "open_pr": True} if c["key"] == "todo" else c for c in columns]
    response = _put(client, board["id"], two_open_pr)
    body = response.json()
    assert (response.status_code, body["code"]) == (422, "column_open_pr_invalid"), response.text
    assert [e["reason"] for e in body["errors"]] == ["multiple_open_pr"]
    assert _read(client, board["id"])["columns_version"] == 0

    # Moving open_pr to a custom column (c_<hex>) works when review is turned off.
    moved = [{**c, "open_pr": False} if c["key"] == "review" else c for c in columns]
    moved.insert(2, {"key": None, "name": "PR Check", "description": None, "auto_advance": False, "open_pr": True})
    saved = _put(client, board["id"], moved)
    assert saved.status_code == 200, saved.text
    active = [c for c in saved.json()["columns"] if c["open_pr"]]
    assert len(active) == 1 and active[0]["key"].startswith("c_") and active[0]["name"] == "PR Check"

    # Disabling open_pr everywhere is also allowed.
    none_open = [{**c, "open_pr": False} for c in _writes(saved.json()["columns"])]
    cleared = _put(client, board["id"], none_open)
    assert cleared.status_code == 200, cleared.text
    assert [c["key"] for c in cleared.json()["columns"] if c["open_pr"]] == []
