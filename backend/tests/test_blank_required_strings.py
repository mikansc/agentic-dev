"""Required text fields of input schemas reject whitespace-only strings with 422 (issue #432)."""

from collections.abc import Callable

import pydantic
import pytest
from fastapi.testclient import TestClient

from app.schemas.handoff import CardHandoffCreate, DispatchHandoff, HandoffContent
from app.schemas.task_card import CardMove
from app.schemas.tech_decision import ReviewItem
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


def _repo(**fields: str) -> dict[str, str]:
    return {"repo_url": "https://github.com/acme/demo", **fields}


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_create_project_rejects_blank_default_branch(client: TestClient, blank: str) -> None:
    response = client.post("/api/v1/projects", json={"name": "Demo", "repositories": [_repo(default_branch=blank)]})
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/projects").json() == []


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_update_repository_rejects_blank_default_branch(client: TestClient, blank: str) -> None:
    project = make_project(client)
    link = project["repositories"][0]
    url = f"/api/v1/projects/{project['id']}/repositories/{link['id']}"
    response = client.patch(url, json={"default_branch": blank})
    assert response.status_code == 422, response.text
    stored = client.get(f"/api/v1/projects/{project['id']}").json()["repositories"][0]
    assert stored["default_branch"] == link["default_branch"]


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_add_repository_rejects_blank_default_branch(client: TestClient, blank: str) -> None:
    project = make_project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/repositories",
        json={"repo_url": "https://github.com/acme/web", "default_branch": blank},
    )
    assert response.status_code == 422, response.text
    assert len(client.get(f"/api/v1/projects/{project['id']}").json()["repositories"]) == 1


@pytest.mark.parametrize("value", ["my branch", "a\tb", "a\x7fb"], ids=["space", "tab", "del"])
def test_project_rejects_default_branch_with_whitespace_or_control(client: TestClient, value: str) -> None:
    response = client.post("/api/v1/projects", json={"name": "Demo", "repositories": [_repo(default_branch=value)]})
    assert response.status_code == 422, response.text
    project = make_project(client)
    link = project["repositories"][0]
    response = client.patch(
        f"/api/v1/projects/{project['id']}/repositories/{link['id']}", json={"default_branch": value}
    )
    assert response.status_code == 422, response.text


def test_project_strips_default_branch(client: TestClient) -> None:
    response = client.post(
        "/api/v1/projects", json={"name": "Demo", "repositories": [_repo(default_branch=" main ")]}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["repositories"][0]["default_branch"] == "main"
    patched = client.patch(
        f"/api/v1/projects/{body['id']}/repositories/{body['repositories'][0]['id']}",
        json={"default_branch": " dev "},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["default_branch"] == "dev"


def _content() -> HandoffContent:
    return HandoffContent(summary="ok", decisions=[], pending=[], risks=[])


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
@pytest.mark.parametrize(
    "build",
    [
        lambda b: DispatchHandoff(column_key=b, column_name="Dev", version=1, content=_content()),
        lambda b: CardHandoffCreate(column_key=b, content=_content()),
        lambda b: CardMove(column=b),
        lambda b: ReviewItem(key=b),
    ],
    ids=["DispatchHandoff.column_key", "CardHandoffCreate.column_key", "CardMove.column", "ReviewItem.key"],
)
def test_key_fields_reject_blank_values(build: Callable[[str], object], blank: str) -> None:
    with pytest.raises(pydantic.ValidationError):
        build(blank)


def test_key_fields_strip_surrounding_whitespace() -> None:
    assert CardMove(column="  doing ").column == "doing"
    assert ReviewItem(key=" D1 ").key == "D1"
    assert CardHandoffCreate(column_key=" doing ", content=_content()).column_key == "doing"


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_create_agent_tag_rejects_blank_name(client: TestClient, blank: str) -> None:
    response = client.post("/api/v1/agent-tags", json={"name": blank})
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/agent-tags").json() == []


@pytest.mark.parametrize("blank", BLANKS, ids=["spaces", "newline_tab"])
def test_update_agent_tag_rejects_blank_name(client: TestClient, blank: str) -> None:
    tag = client.post("/api/v1/agent-tags", json={"name": "backend"}).json()
    response = client.patch(f"/api/v1/agent-tags/{tag['id']}", json={"name": blank})
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/agent-tags").json()[0]["name"] == "backend"
