"""GET /projects/{project_id}/epics/{epic_id}/usage: the consumption of one epic over its whole history."""

from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import make_agent, make_epic, make_project
from tests.test_usage_summary import add_record

AT = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)


def usage(client: TestClient, project_id: str, epic_id: str) -> Any:
    return client.get(f"/api/v1/projects/{project_id}/epics/{epic_id}/usage")


def test_sums_discover_epic_and_card_records_without_a_period(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    epic, other = make_epic(client, project["id"]), make_epic(client, project["id"])
    add_record(project["id"], agent["id"], at=AT, source="discover", cost="0.5", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, source="epic", cost="1.0", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=datetime(2020, 1, 1, tzinfo=UTC), cost="2.0", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, cost="9.0", epic_id=other["id"])
    add_record(project["id"], agent["id"], at=AT, cost="9.0")

    response = usage(client, project["id"], epic["id"])
    assert response.status_code == 200, response.text
    assert response.json() == {
        "cost_usd": 3.5,
        "tokens": {"input": 300, "output": 600, "cache_read": 900, "cache_write": 1200, "total": 3000},
        "runs": 3,
        "no_data_runs": 0,
    }


def test_runs_without_cost_keep_their_tokens_and_are_counted_as_no_data(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    epic = make_epic(client, project["id"])
    add_record(project["id"], agent["id"], at=AT, cost="1.5", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, state="partial", cost=None, epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, state="none", cost=None, tokens=(0, 0, 0, 0), epic_id=epic["id"])

    body = usage(client, project["id"], epic["id"]).json()
    assert body["cost_usd"] == 1.5
    assert body["tokens"]["total"] == 2000
    assert body["runs"] == 3
    assert body["no_data_runs"] == 2


def test_epic_without_consumption_returns_zeros(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    response = usage(client, project["id"], epic["id"])
    assert response.status_code == 200
    assert response.json() == {
        "cost_usd": 0,
        "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0},
        "runs": 0,
        "no_data_runs": 0,
    }


def test_epic_of_another_project_is_not_found(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    epic = make_epic(client, other["id"])
    assert usage(client, project["id"], epic["id"]).status_code == 404
