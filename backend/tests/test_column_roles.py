"""Initial and final columns chosen by role, with optional merge and archive on the final one (issue #681).

The rules read `board_columns.role`: moving the roles of a board moves where cards land and are editable, and
what a card reaching the final column does.
"""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import default_board, edit_columns, make_project

API = "/api/v1"


def _new_board(client: TestClient) -> tuple[dict[str, Any], str]:
    project = make_project(client)
    return project, default_board(client, project["id"])["id"]


def _card(client: TestClient, project_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Fix login", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _move(client: TestClient, card: dict[str, Any], column: str) -> dict[str, Any]:
    response = client.post(f"{API}/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text
    return response.json()


def test_new_cards_land_in_the_initial_column_and_only_there_can_be_edited(client: TestClient) -> None:
    project, board = _new_board(client)
    in_backlog = _card(client, project["id"])
    assert in_backlog["column"] == "backlog"

    edit_columns(client, board, {"backlog": {"role": "free"}, "todo": {"role": "initial"}})

    landed = _card(client, project["id"], title="Novo")
    assert landed["column"] == "todo"
    assert client.patch(f"{API}/cards/{landed['id']}", json={"title": "Editado"}).status_code == 200
    # The card still sitting in the old initial column is no longer editable or deletable.
    assert client.patch(f"{API}/cards/{in_backlog['id']}", json={"title": "Editado"}).status_code == 409
    assert client.request("DELETE", f"{API}/cards/{in_backlog['id']}").status_code == 409
    assert client.request("DELETE", f"{API}/cards/{landed['id']}").status_code == 204


def test_the_final_column_is_the_one_with_the_role(client: TestClient) -> None:
    project, board = _new_board(client)
    edit_columns(client, board, {"staging": {"role": "final", "auto_archive": True}, "production": {"role": "free"}})
    card = _card(client, project["id"])

    # `production` is a free column now: reaching it archives nothing and a manual archive is refused.
    assert _move(client, card, "production")["is_archived"] is False
    assert client.post(f"{API}/cards/{card['id']}/archive").status_code == 409
    assert _move(client, card, "staging")["is_archived"] is True


def test_archive_option_off_keeps_the_card_in_the_final_column_until_archived_by_hand(client: TestClient) -> None:
    project, board = _new_board(client)
    edit_columns(client, board, {"production": {"auto_archive": False}})
    card = _card(client, project["id"])

    kept = _move(client, card, "production")
    assert (kept["column"], kept["is_archived"]) == ("production", False)
    archived = client.post(f"{API}/cards/{card['id']}/archive")
    assert archived.status_code == 200 and archived.json()["is_archived"] is True


def test_archive_option_on_archives_when_the_card_reaches_the_final_column(client: TestClient) -> None:
    project, _ = _new_board(client)
    card = _card(client, project["id"])
    assert _move(client, card, "production")["is_archived"] is True


def test_moving_to_the_final_column_of_another_board_is_still_refused_by_role(client: TestClient) -> None:
    project, board = _new_board(client)
    edit_columns(client, board, {"staging": {"role": "final"}, "production": {"role": "free"}})
    other = client.post(f"{API}/projects/{project['id']}/boards", json={"name": "Outro", "prefix": "OUT"}).json()
    edit_columns(client, other["id"], {"staging": {"role": "final"}, "production": {"role": "free"}})
    card = _card(client, project["id"])
    refused = client.post(f"{API}/cards/{card['id']}/move", json={"board_id": other["id"], "column": "staging"})
    assert refused.status_code == 422
    allowed = client.post(f"{API}/cards/{card['id']}/move", json={"board_id": other["id"], "column": "production"})
    assert allowed.status_code == 200, allowed.text


def test_set_column_auto_advance_keeps_the_last_column_off_even_when_free(client: TestClient) -> None:
    _, board = _new_board(client)
    edit_columns(client, board, {"staging": {"role": "final"}, "production": {"role": "free"}})
    response = client.put(f"{API}/boards/{board}/columns/production/auto-advance", json={"auto_advance": True})
    assert response.status_code == 200, response.text
    by_key = {col["key"]: col for col in response.json()["columns"]}
    assert by_key["production"]["auto_advance"] is False
