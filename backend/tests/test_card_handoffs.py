"""REST API of card handoffs (feature 027, US3, contracts/rest-api.md)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import get_user, set_card
from tests.test_handoff_dispatch import CONTENT, _setup

FLAGS = {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}}


def _post(client: TestClient, card: dict[str, Any], column: str = "doing", **content: Any) -> Any:
    return client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": column, "content": {**CONTENT, **content}}
    )


def test_empty_card_lists_producers_only(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    assert data == {"producers": [{"key": "doing", "name": "Doing"}], "columns": []}


def test_create_versions_and_list_them_newest_first(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    first = _post(client, card)
    assert first.status_code == 201, first.text
    created = first.json()
    assert (created["version"], created["origin"], created["column_name"]) == (1, "human", "Doing")
    assert created["edited_by"]["id"] == str(get_user().id)
    assert created["agent_run_id"] is None
    second = _post(client, card, pending=[]).json()
    assert second["version"] == 2

    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    [column] = data["columns"]
    assert column["column_key"] == "doing" and column["latest"]["version"] == 2
    assert column["latest"]["content"]["pending"] == []
    assert [v["version"] for v in column["versions"]] == [2, 1]
    assert {v["origin"] for v in column["versions"]} == {"human"}


def test_read_one_version(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    _post(client, card)
    _post(client, card, summary="Second")
    old = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1")
    assert old.status_code == 200 and old.json()["content"]["summary"] == CONTENT["summary"]
    missing = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/9")
    assert (missing.status_code, missing.json()["code"]) == (404, "handoff_not_found")


def test_running_card_refuses_edits(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    set_card(card["id"], column="doing", status="running")
    response = _post(client, card)
    assert (response.status_code, response.json()["code"]) == (409, "card_running")


def test_only_active_producing_columns_take_versions(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    for column in ("review", "nope"):
        response = _post(client, card, column)
        assert (response.status_code, response.json()["code"]) == (422, "handoff_column_not_producer")


def test_invalid_content_is_refused(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    assert _post(client, card, summary="  ").status_code == 422
    assert _post(client, card, risks=[""]).status_code == 422
    response = client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": "doing", "content": {"summary": "S"}}
    )
    assert response.status_code == 422


def test_human_version_unblocks_a_consumer_and_is_broadcast(client: TestClient) -> None:
    project, card = _setup(client, FLAGS)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert _post(client, card).status_code == 201
        for _ in range(10):
            event = browser.receive_json()
            if event["type"] == "CARD_HANDOFF":
                break
    assert event == {"type": "CARD_HANDOFF", "card_id": card["id"], "column_key": "doing", "version": 1}


def test_unknown_card_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/cards/00000000-0000-0000-0000-000000000000/handoffs")
    assert response.status_code == 404
