"""Execução agêntica por card: the flag blocks only automatic dispatches (RF-12/14/15/16/20, D2-D4)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import make_project

API = "/api/v1"


def _create(client: TestClient, project_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Fix login", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _epic(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/epics", json={"title": "Auth"})
    assert response.status_code == 201, response.text
    return response.json()


# ---------- reads and creation ----------


def test_card_reads_expose_the_flag_true_by_default(client: TestClient) -> None:
    project = make_project(client)
    epic = _epic(client, project["id"])
    card = _create(client, project["id"], epic_id=epic["id"])

    assert card["agentic_execution"] is True
    detail = client.get(f"{API}/cards/{card['id']}").json()
    assert detail["agentic_execution"] is True
    board = client.get(f"{API}/projects/{project['id']}/board").json()
    assert [c["agentic_execution"] for c in board] == [True]
    epic_cards = client.get(f"{API}/epics/{epic['id']}/cards").json()
    assert [c["agentic_execution"] for c in epic_cards] == [True]
    by_key = client.get(f"{API}/projects/{project['id']}/cards/by-key/{card['key'].lower()}").json()
    assert by_key["agentic_execution"] is True


def test_create_card_accepts_the_flag_off(client: TestClient) -> None:
    project = make_project(client)
    card = _create(client, project["id"], agentic_execution=False)

    assert card["agentic_execution"] is False
    assert client.get(f"{API}/cards/{card['id']}").json()["agentic_execution"] is False
