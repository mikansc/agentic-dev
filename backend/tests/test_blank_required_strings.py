"""Required text fields of input schemas reject whitespace-only strings with 422 (issue #432)."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import make_epic, make_project

BLANKS = ["   ", "\n\t "]


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_create_epic_rejects_blank_title(client: TestClient, blank: str) -> None:
    project = make_project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/epics",
        json={"title": blank, "objective": "Login with GitHub", "prd": "# PRD"},
    )
    assert response.status_code == 422, response.text
    assert client.get(f"/api/v1/projects/{project['id']}/epics").json() == []


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_update_epic_rejects_blank_title(client: TestClient, blank: str) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    response = client.patch(f"/api/v1/projects/{project['id']}/epics/{epic['id']}", json={"title": blank})
    assert response.status_code == 422, response.text
    stored = client.get(f"/api/v1/projects/{project['id']}/epics/{epic['id']}").json()
    assert stored["title"] == epic["title"]
    assert stored["cards"][0]["title"] == epic["title"]


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_create_project_rejects_blank_default_branch(client: TestClient, blank: str) -> None:
    response = client.post(
        "/api/v1/projects",
        json={"name": "Demo", "repo_url": "https://github.com/acme/demo", "default_branch": blank},
    )
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/projects").json() == []


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_update_project_rejects_blank_default_branch(client: TestClient, blank: str) -> None:
    project = make_project(client)
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"default_branch": blank})
    assert response.status_code == 422, response.text
    stored = client.get(f"/api/v1/projects/{project['id']}").json()
    assert stored["default_branch"] == project["default_branch"]
