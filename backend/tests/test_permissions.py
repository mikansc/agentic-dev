import secrets
from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.current_user import CurrentUserDep
from app.core.permissions import Permission, require
from app.main import create_app

# Throwaway login generated per run, so no credential is hardcoded in the repository.
AUTH = ("admin", secrets.token_urlsafe(16))


def _app_with_whoami() -> FastAPI:
    app = create_app()

    @app.get("/api/v1/_test/whoami")
    async def whoami(user: CurrentUserDep) -> dict[str, str]:
        return {"username": user.username}

    return app


@pytest.fixture
def secured(client: TestClient) -> Iterator[TestClient]:
    """App with basic auth on, sharing the database prepared by `client`."""
    settings = get_settings()
    settings.basic_auth_user, settings.basic_auth_password = AUTH
    try:
        with TestClient(_app_with_whoami()) as secured_client:
            yield secured_client
    finally:
        settings.basic_auth_user = settings.basic_auth_password = None


def test_current_user_is_local_username_without_auth(client: TestClient) -> None:
    get_settings().local_username = "dev"
    with TestClient(_app_with_whoami()) as app_client:
        assert app_client.get("/api/v1/_test/whoami").json() == {"username": "dev"}


def test_current_user_is_the_login_with_basic_auth(secured: TestClient) -> None:
    assert secured.get("/api/v1/_test/whoami", auth=AUTH).json() == {"username": "admin"}
    assert secured.get("/api/v1/_test/whoami").status_code == 401


def _app_with_guarded_route() -> FastAPI:
    app = create_app()

    @app.get("/api/v1/_test/guarded", dependencies=[Depends(require(Permission.DELIVERY_DELETE))])
    async def guarded() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_nobody_is_admin_by_default(client: TestClient) -> None:
    assert client.get("/api/v1/me").json() == {
        "username": "local",
        "is_admin": False,
        "permissions": [],
        "auth_method": "local",
        "token_scope": None,
    }


def test_listed_users_get_every_permission(client: TestClient) -> None:
    get_settings().admin_users = ["local"]
    assert client.get("/api/v1/me").json() == {
        "username": "local",
        "is_admin": True,
        "permissions": ["delivery.delete", "settings.manage"],
        "auth_method": "local",
        "token_scope": None,
    }


def test_logins_outside_the_list_get_no_permission(secured: TestClient) -> None:
    get_settings().admin_users = ["someone-else"]
    assert secured.get("/api/v1/me", auth=AUTH).json() == {
        "username": "admin",
        "is_admin": False,
        "permissions": [],
        "auth_method": "basic",
        "token_scope": None,
    }
    get_settings().admin_users = ["admin"]
    assert secured.get("/api/v1/me", auth=AUTH).json()["is_admin"] is True


def test_require_refuses_without_the_permission(client: TestClient) -> None:
    with TestClient(_app_with_guarded_route()) as app_client:
        response = app_client.get("/api/v1/_test/guarded")
        assert response.status_code == 403
        assert response.json() == {"detail": "Permission required", "code": "forbidden", "permission": "delivery.delete"}
        get_settings().admin_users = ["local"]
        assert app_client.get("/api/v1/_test/guarded").json() == {"ok": True}
