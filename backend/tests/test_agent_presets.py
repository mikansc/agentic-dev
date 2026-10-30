"""PR writer preset (feature 027, US7, research R12)."""

from fastapi.testclient import TestClient

from app.services.agent_presets import PR_WRITER
from tests.conftest import default_board, make_agent, make_project


def test_creates_the_pr_writer_once(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/agents/presets/pr-writer"
    first = client.post(url)
    assert first.status_code == 200, first.text
    agent = first.json()
    assert (agent["name"], agent["can_write"], agent["prompt"]) == ("PR writer", True, PR_WRITER.prompt)
    again = client.post(url).json()
    assert again["id"] == agent["id"]
    names = [a["name"] for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()]
    assert names.count("PR writer") == 1


def test_keeps_the_users_agent_of_the_same_name(client: TestClient) -> None:
    project = make_project(client)
    own = make_agent(client, project["id"], name="PR writer", prompt="mine")
    agent = client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer").json()
    assert (agent["id"], agent["prompt"]) == (own["id"], "mine")


def test_does_not_touch_pipelines(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    before = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()
    client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer")
    assert client.get(f"/api/v1/boards/{board['id']}/pipeline").json() == before
