from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.current_user import CurrentUserDep
from app.main import create_app

AUTH = ("admin", "s3cret")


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
