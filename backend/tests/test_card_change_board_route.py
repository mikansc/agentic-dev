"""Route contract of moving a card to another board (D7)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import make_project, set_card

API = "/api/v1"


def _board(client: TestClient, project_id: str, name: str = "Speckit", prefix: str = "SPK") -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/boards", json={"name": name, "prefix": prefix})
    assert response.status_code == 201, response.text
    return response.json()


def _card(client: TestClient, project_id: str, title: str = "Card") -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def test_route_without_board_id_moves_within_the_card_board(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])
    set_card(card["id"], agentic_execution=False)

    response = client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"})
    assert response.status_code == 200, response.text
    moved = response.json()
    assert moved["board_id"] == card["board_id"]
    assert moved["number"] == card["number"]
    assert moved["key"] == card["key"]
    assert moved["column"] == "doing"
    assert moved["agentic_execution"] is False


def test_route_with_the_current_board_id_moves_within_the_card_board(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])
    set_card(card["id"], agentic_execution=False)

    response = client.post(
        f"{API}/cards/{card['id']}/move",
        json={"column": "doing", "board_id": card["board_id"]},
    )
    assert response.status_code == 200, response.text
    moved = response.json()
    assert moved["board_id"] == card["board_id"]
    assert moved["number"] == card["number"]
    assert moved["key"] == card["key"]
    assert moved["column"] == "doing"
    assert moved["agentic_execution"] is False


def test_route_with_another_board_id_changes_the_board(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    set_card(card["id"], branch_name="feature/old", commit_hash="abc123")

    response = client.post(
        f"{API}/cards/{card['id']}/move",
        json={"column": "doing", "board_id": target["id"]},
    )
    assert response.status_code == 200, response.text
    moved = response.json()
    assert moved["board_id"] == target["id"]
    assert moved["number"] == 1
    assert moved["key"] == f"{target['prefix']}-1"
    assert moved["key"] != card["key"]
    assert moved["column"] == "doing"
    assert moved["position"] == 0
    assert moved["agentic_execution"] is False
    assert moved["branch_name"] == "feature/old"
    assert moved["commit_hash"] == "abc123"
