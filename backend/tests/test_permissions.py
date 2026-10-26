"""Permissions follow the user's role (feature 012): admins hold every permission, members none."""

from collections.abc import Callable
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.current_user import CurrentUserDep
from app.core.permissions import Permission, require
from app.main import create_app
from tests.conftest import get_user, sign_in

Login = Callable[..., tuple[TestClient, Any]]
ALL_PERMISSIONS = ["delivery.delete", "settings.manage", "users.manage"]


def _app_with_test_routes() -> FastAPI:
    app = create_app()

    @app.get("/api/v1/_test/whoami")
    async def whoami(user: CurrentUserDep) -> dict[str, str]:
        return {"username": user.username, "id": str(user.id)}

    @app.get("/api/v1/_test/guarded", dependencies=[Depends(require(Permission.DELIVERY_DELETE))])
    async def guarded() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_current_user_is_the_signed_in_user(client: TestClient) -> None:
    with TestClient(_app_with_test_routes()) as app_client:
        sign_in(app_client, client.cookies["agd_session"])
        assert app_client.get("/api/v1/_test/whoami").json() == {"username": "admin", "id": str(get_user().id)}


def test_admins_get_every_permission(client: TestClient) -> None:
    me = client.get("/api/v1/me").json()
    assert (me["role"], me["is_admin"], me["permissions"], me["auth_method"]) == (
        "admin",
        True,
        ALL_PERMISSIONS,
        "session",
    )


def test_members_get_no_permission(login_as: Login) -> None:
    member, user = login_as(role="member")
    me = member.get("/api/v1/me").json()
    assert me == {
        "id": str(user.id),
        "username": user.github_login,
        "github_login": user.github_login,
        "name": None,
        "email": user.email,
        "avatar_url": None,
        "role": "member",
        "is_root": False,
        "is_admin": False,
        "permissions": [],
        "auth_method": "session",
        "token_scope": None,
    }


def test_require_refuses_without_the_permission(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    with TestClient(_app_with_test_routes()) as app_client:
        sign_in(app_client, member.cookies["agd_session"])
        response = app_client.get("/api/v1/_test/guarded")
        assert response.status_code == 403
        assert response.json() == {"detail": "Permission required", "code": "forbidden", "permission": "delivery.delete"}
        sign_in(app_client, client.cookies["agd_session"])
        assert app_client.get("/api/v1/_test/guarded").json() == {"ok": True}


def test_members_cannot_use_admin_routes(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    project = client.post("/api/v1/projects", json={"name": "P", "repo_url": "https://github.com/acme/p"}).json()
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    deleted = member.request(
        "DELETE", f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}", json={"confirm_title": "D"}
    )
    assert (deleted.status_code, deleted.json()["permission"]) == (403, "delivery.delete")
    reset = member.post("/api/v1/settings/reset")
    assert (reset.status_code, reset.json()["permission"]) == (403, "settings.manage")
