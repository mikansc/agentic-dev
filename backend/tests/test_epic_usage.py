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
    tokens = {"input": 300, "output": 600, "cache_read": 900, "cache_write": 1200, "total": 3000}
    assert response.json() == {
        "cost_usd": 3.5,
        "tokens": tokens,
        "runs": 3,
        "no_data_runs": 0,
        # Records without a repository are the project level (planning).
        "by_repository": [{
            "repository_id": None, "label": None, "project_id": None, "project_name": None, "unlinked": False,
            "cost_usd": 3.5, "tokens": tokens, "runs": 3, "no_data_runs": 0,
        }],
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
        "by_repository": [],
    }


def test_epic_of_another_project_is_not_found(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    epic = make_epic(client, other["id"])
    assert usage(client, project["id"], epic["id"]).status_code == 404


def test_reconfirmed_prd_keeps_the_usage_of_the_archived_technical_epic(client: TestClient) -> None:
    from tests.conftest import finish_discover_turn, runner_online
    from tests.test_epic_technical import TEXT_REPLY, confirm, conversation, reopen_product, start

    turn_usage = {"state": "complete", "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 0,
                  "cache_write_tokens": 0, "cost_usd": 0.5, "models": []}
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, usage=turn_usage)
        before = usage(client, project["id"], epic["id"]).json()
        assert confirm(client, reopen_product(epic)).status_code == 201

    # RF-16 / CA-14: the archived technical turn still counts for the epic.
    assert before["runs"] == 1 and before["cost_usd"] == 0.5
    assert usage(client, project["id"], epic["id"]).json() == before


# ---------- per repository (epic 1e9a218d, D18) ----------


def two_repo_project(client: TestClient) -> dict[str, Any]:
    return make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api"},
            {"repo_url": "https://github.com/acme/web", "alias": "web"},
        ],
    )


def test_splits_the_epic_usage_per_repository_and_keeps_the_totals(client: TestClient) -> None:
    project = two_repo_project(client)
    api, web = (repo["id"] for repo in project["repositories"])
    agent = make_agent(client, project["id"])
    epic = make_epic(client, project["id"])
    add_record(project["id"], agent["id"], at=AT, source="discover", cost="0.5", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, cost="1.0", epic_id=epic["id"], repository_id=web)
    add_record(project["id"], agent["id"], at=AT, cost="2.0", epic_id=epic["id"], repository_id=api)
    add_record(project["id"], agent["id"], at=AT, state="partial", cost=None, epic_id=epic["id"], repository_id=api)

    body = usage(client, project["id"], epic["id"]).json()
    assert (body["cost_usd"], body["runs"], body["no_data_runs"]) == (3.5, 4, 1)
    # Repositories in the project's order, then the project level (planning).
    assert [
        (r["repository_id"], r["label"], r["project_name"], r["cost_usd"], r["runs"], r["no_data_runs"])
        for r in body["by_repository"]
    ] == [(api, "api", "Demo", 2.0, 2, 1), (web, "web", "Demo", 1.0, 1, 0), (None, None, None, 0.5, 1, 0)]
    assert sum(r["tokens"]["total"] for r in body["by_repository"]) == body["tokens"]["total"]


def test_filters_the_epic_usage_by_repository_or_project_level(client: TestClient) -> None:
    project = two_repo_project(client)
    api, web = (repo["id"] for repo in project["repositories"])
    agent = make_agent(client, project["id"])
    epic = make_epic(client, project["id"])
    add_record(project["id"], agent["id"], at=AT, source="epic", cost="0.5", epic_id=epic["id"])
    add_record(project["id"], agent["id"], at=AT, cost="2.0", epic_id=epic["id"], repository_id=api)

    url = f"/api/v1/projects/{project['id']}/epics/{epic['id']}/usage"
    assert client.get(url, params={"repository_id": api}).json()["cost_usd"] == 2.0
    assert client.get(url, params={"repository_id": "none"}).json()["cost_usd"] == 0.5
    assert client.get(url, params={"repository_id": web}).json()["runs"] == 0
    response = client.get(url, params={"repository_id": "nope"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["query", "repository_id"]
