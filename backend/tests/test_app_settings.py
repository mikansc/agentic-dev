"""Global app settings: GET/PUT /settings and POST /settings/reset (contracts/settings-api.md)."""

from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import default_board, make_project

DEFAULT_NAME = "Agentic Dev Control Plane"
ALL_OFF = {"backlog": False, "todo": False, "doing": False, "review": False, "staging": False}


@pytest.fixture(autouse=True)
def default_app_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "app_name", DEFAULT_NAME)


Login = Callable[..., tuple[TestClient, Any]]


def body(**overrides: Any) -> dict[str, Any]:
    return {"instance_name": "Minha Instância", "new_project_auto_advance": dict(ALL_OFF), **overrides}


def test_get_on_a_new_database_returns_the_defaults(client: TestClient) -> None:
    response = client.get("/api/v1/settings")
    assert response.status_code == 200
    assert response.json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}


def test_get_follows_the_environment_name_while_nothing_is_saved(client: TestClient) -> None:
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


def test_regular_users_can_read(login_as: Login) -> None:
    member, _ = login_as(role="member")
    assert member.get("/api/v1/settings").status_code == 200


def test_me_lists_settings_manage_only_for_admins(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    assert "settings.manage" not in member.get("/api/v1/me").json()["permissions"]
    assert "settings.manage" in client.get("/api/v1/me").json()["permissions"]


def test_put_saves_and_the_saved_name_wins_over_the_environment(client: TestClient) -> None:
    saved = body(new_project_auto_advance={**ALL_OFF, "todo": True})
    response = client.put("/api/v1/settings", json=saved)
    assert response.status_code == 200
    assert response.json() == saved
    get_settings().app_name = "Outro Nome"
    assert client.get("/api/v1/settings").json() == saved


def test_put_trims_the_name(client: TestClient) -> None:
    assert client.put("/api/v1/settings", json=body(instance_name="  Nome  ")).json()["instance_name"] == "Nome"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Nome"


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_put_rejects_an_invalid_name(client: TestClient, name: str) -> None:
    response = client.put("/api/v1/settings", json=body(instance_name=name))
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "instance_name"


@pytest.mark.parametrize(
    "auto_advance",
    [
        {k: v for k, v in ALL_OFF.items() if k != "staging"},
        {**ALL_OFF, "production": False},
        {**ALL_OFF, "nope": False},
        {**ALL_OFF, "todo": "true"},
    ],
    ids=["missing-column", "production", "unknown-column", "string-value"],
)
def test_put_rejects_an_invalid_auto_advance_map(client: TestClient, auto_advance: dict[str, Any]) -> None:
    response = client.put("/api/v1/settings", json=body(new_project_auto_advance=auto_advance))
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][1] == "new_project_auto_advance"


def test_put_rejects_extra_fields(client: TestClient) -> None:
    assert client.put("/api/v1/settings", json={**body(), "theme": "dark"}).status_code == 422


def test_put_without_permission_is_forbidden(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    response = member.put("/api/v1/settings", json=body())
    assert response.status_code == 403
    assert response.json()["permission"] == "settings.manage"
    assert client.get("/api/v1/settings").json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}


def _auto_advance_of(client: TestClient, project_id: str) -> dict[str, bool]:
    board = default_board(client, project_id)
    columns = client.get(f"/api/v1/boards/{board['id']}/columns").json()["columns"]
    return {column["key"]: column["auto_advance"] for column in columns}


def test_new_projects_copy_the_default_auto_advance(client: TestClient) -> None:
    before = make_project(client, name="Antes")
    client.put("/api/v1/settings", json=body(new_project_auto_advance={**ALL_OFF, "todo": True, "review": True}))
    after = make_project(client, name="Depois")
    assert _auto_advance_of(client, after["id"]) == {**ALL_OFF, "todo": True, "review": True, "production": False}
    assert _auto_advance_of(client, before["id"]) == {**ALL_OFF, "production": False}


def test_reset_restores_the_defaults_and_follows_the_environment_again(client: TestClient) -> None:
    client.put("/api/v1/settings", json=body(new_project_auto_advance={**ALL_OFF, "doing": True}))
    response = client.post("/api/v1/settings/reset")
    assert response.status_code == 200
    assert response.json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


def test_reset_without_permission_is_forbidden(client: TestClient, login_as: Login) -> None:
    client.put("/api/v1/settings", json=body())
    member, _ = login_as(role="member")
    response = member.post("/api/v1/settings/reset")
    assert response.status_code == 403
    assert response.json()["permission"] == "settings.manage"
    assert client.get("/api/v1/settings").json() == body()


def test_concurrent_first_reads_create_the_row_once(client: TestClient) -> None:
    """With no settings row yet, parallel project creations must not race on inserting it."""

    def create(i: int) -> int:
        response = client.post("/api/v1/projects", json={"name": f"P{i}", "repo_url": f"https://github.com/acme/p{i}"})
        status: int = response.status_code
        return status

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(create, range(8)))
    assert statuses == [201] * 8
    assert client.get("/api/v1/settings").status_code == 200
