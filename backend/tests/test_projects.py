from fastapi.testclient import TestClient

from tests.conftest import AGENT, make_project


def test_create_project_returns_runner_token(client: TestClient) -> None:
    project = make_project(client)
    assert project["runner_token"].startswith("proj_tok_")
    assert project["runner_token"].startswith(project["runner_token_prefix"])
    assert project["runner_online"] is False


def test_rejects_non_github_repo(client: TestClient) -> None:
    response = client.post("/api/v1/projects", json={"name": "x", "repo_url": "https://gitlab.com/a/b"})
    assert response.status_code == 422


def test_accepts_ssh_github_url(client: TestClient) -> None:
    make_project(client, repo_url="git@github.com:acme/demo.git")


def test_list_get_and_update_project(client: TestClient) -> None:
    project = make_project(client)
    listed = client.get("/api/v1/projects").json()
    assert [p["id"] for p in listed] == [project["id"]]
    assert "runner_token" not in listed[0]

    response = client.patch(f"/api/v1/projects/{project['id']}", json={"name": "Renamed", "default_branch": "develop"})
    assert response.status_code == 200
    fetched = client.get(f"/api/v1/projects/{project['id']}").json()
    assert fetched["name"] == "Renamed"
    assert fetched["default_branch"] == "develop"


def test_get_unknown_project_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/projects/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_rotating_token_changes_prefix(client: TestClient) -> None:
    project = make_project(client)
    rotated = client.post(f"/api/v1/projects/{project['id']}/runner-token").json()
    assert rotated["runner_token"] != project["runner_token"]
    fetched = client.get(f"/api/v1/projects/{project['id']}").json()
    assert fetched["runner_token_prefix"] == rotated["runner_token_prefix"]


def test_default_pipeline_covers_all_phases_and_columns(client: TestClient) -> None:
    project = make_project(client)
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert list(pipeline["phases"]) == [
        "discovery",
        "technical_studies",
        "technical_decisions",
        "task_breakdown",
        "execution",
    ]
    assert list(pipeline["columns"]) == ["backlog", "todo", "doing", "review", "staging", "production"]
    assert all(c == {"agents": [], "auto_advance": False} for c in pipeline["columns"].values())


def test_pipeline_order_and_auto_advance_are_persisted(client: TestClient) -> None:
    project = make_project(client)
    second = {**AGENT, "name": "Test Writer"}
    body = {
        "phases": {"discovery": [{"name": "Analyst", "prompt": "Gather requirements"}]},
        "columns": {"doing": {"agents": [second, AGENT], "auto_advance": True}},
    }
    response = client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body)
    assert response.status_code == 200, response.text

    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [a["name"] for a in pipeline["columns"]["doing"]["agents"]] == ["Test Writer", "Backend Senior Developer"]
    assert pipeline["columns"]["doing"]["auto_advance"] is True
    assert pipeline["phases"]["discovery"][0]["name"] == "Analyst"
    # Partial update leaves other entries untouched.
    assert pipeline["columns"]["review"]["agents"] == []

    # Reorder.
    body["columns"]["doing"]["agents"] = [AGENT, second]
    client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body)
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [a["name"] for a in pipeline["columns"]["doing"]["agents"]] == ["Backend Senior Developer", "Test Writer"]


def test_toggle_auto_advance_endpoint(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/columns/review/auto-advance"
    assert client.put(url, json={"auto_advance": True}).json()["columns"]["review"]["auto_advance"] is True
    assert client.put(url, json={"auto_advance": False}).json()["columns"]["review"]["auto_advance"] is False
    bad = client.put(f"/api/v1/projects/{project['id']}/columns/nope/auto-advance", json={"auto_advance": True})
    assert bad.status_code == 422


def test_pipeline_rejects_unknown_agent_fields(client: TestClient) -> None:
    project = make_project(client)
    body = {"columns": {"doing": {"agents": [{"name": "x", "bogus": 1}]}}}
    assert client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body).status_code == 422
