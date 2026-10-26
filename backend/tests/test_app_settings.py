"""Global app settings: GET/PUT /settings and POST /settings/reset (contracts/settings-api.md)."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import make_project

DEFAULT_NAME = "Agentic Dev Control Plane"
ALL_OFF = {"backlog": False, "todo": False, "doing": False, "review": False, "staging": False}


@pytest.fixture(autouse=True)
def default_app_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "app_name", DEFAULT_NAME)


def as_admin() -> None:
    get_settings().admin_users = ["local"]


def body(**overrides: Any) -> dict[str, Any]:
    return {"instance_name": "Minha Instância", "new_project_auto_advance": dict(ALL_OFF), **overrides}


def test_get_on_a_new_database_returns_the_defaults(client: TestClient) -> None:
    response = client.get("/api/v1/settings")
    assert response.status_code == 200
    assert response.json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}


def test_get_follows_the_environment_name_while_nothing_is_saved(client: TestClient) -> None:
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


def test_regular_users_can_read(client: TestClient) -> None:
    get_settings().admin_users = []
    assert client.get("/api/v1/settings").status_code == 200


def test_me_lists_settings_manage_only_for_admins(client: TestClient) -> None:
    assert "settings.manage" not in client.get("/api/v1/me").json()["permissions"]
    get_settings().admin_users = ["local"]
    assert "settings.manage" in client.get("/api/v1/me").json()["permissions"]


def test_put_saves_and_the_saved_name_wins_over_the_environment(client: TestClient) -> None:
    as_admin()
    saved = body(new_project_auto_advance={**ALL_OFF, "todo": True})
    response = client.put("/api/v1/settings", json=saved)
    assert response.status_code == 200
    assert response.json() == saved
    get_settings().app_name = "Outro Nome"
    assert client.get("/api/v1/settings").json() == saved


def test_put_trims_the_name(client: TestClient) -> None:
    as_admin()
    assert client.put("/api/v1/settings", json=body(instance_name="  Nome  ")).json()["instance_name"] == "Nome"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Nome"


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_put_rejects_an_invalid_name(client: TestClient, name: str) -> None:
    as_admin()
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
    as_admin()
    response = client.put("/api/v1/settings", json=body(new_project_auto_advance=auto_advance))
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][1] == "new_project_auto_advance"


def test_put_rejects_extra_fields(client: TestClient) -> None:
    as_admin()
    assert client.put("/api/v1/settings", json={**body(), "theme": "dark"}).status_code == 422


@pytest.mark.parametrize("admins", [["someone-else"], []], ids=["regular-user", "no-admins"])
def test_put_without_permission_is_forbidden(client: TestClient, admins: list[str]) -> None:
    get_settings().admin_users = admins
    response = client.put("/api/v1/settings", json=body())
    assert response.status_code == 403
    assert response.json()["permission"] == "settings.manage"
    assert client.get("/api/v1/settings").json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}


def _auto_advance_of(client: TestClient, project_id: str) -> dict[str, bool]:
    columns = client.get(f"/api/v1/projects/{project_id}/pipeline").json()["columns"]
    return {column: config["auto_advance"] for column, config in columns.items()}


def test_new_projects_copy_the_default_auto_advance(client: TestClient) -> None:
    before = make_project(client, name="Antes")
    as_admin()
    client.put("/api/v1/settings", json=body(new_project_auto_advance={**ALL_OFF, "todo": True, "review": True}))
    after = make_project(client, name="Depois")
    assert _auto_advance_of(client, after["id"]) == {**ALL_OFF, "todo": True, "review": True, "production": False}
    assert _auto_advance_of(client, before["id"]) == {**ALL_OFF, "production": False}


def test_reset_restores_the_defaults_and_follows_the_environment_again(client: TestClient) -> None:
    as_admin()
    client.put("/api/v1/settings", json=body(new_project_auto_advance={**ALL_OFF, "doing": True}))
    response = client.post("/api/v1/settings/reset")
    assert response.status_code == 200
    assert response.json() == {"instance_name": DEFAULT_NAME, "new_project_auto_advance": ALL_OFF}
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


@pytest.mark.parametrize("admins", [["someone-else"], []], ids=["regular-user", "no-admins"])
def test_reset_without_permission_is_forbidden(client: TestClient, admins: list[str]) -> None:
    as_admin()
    client.put("/api/v1/settings", json=body())
    get_settings().admin_users = admins
    response = client.post("/api/v1/settings/reset")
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
