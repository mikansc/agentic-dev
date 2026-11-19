"""API docs: /openapi.json, Swagger UI and ReDoc, with the authentication of AuthMiddleware documented (#154)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from tests.conftest import bearer, issue


def operations(schema: dict[str, Any], path: str) -> list[dict[str, Any]]:
    return list(schema["paths"][path].values())


@pytest.fixture
def schema(anonymous_client: TestClient) -> dict[str, Any]:
    response = anonymous_client.get("/openapi.json")
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    return result


@pytest.fixture
def docs_off(client: TestClient) -> Iterator[TestClient]:
    """App with AGENTIC_OPENAPI_ENABLED=false, sharing the database prepared by `client`."""
    settings = get_settings()
    settings.openapi_enabled = False
    try:
        with TestClient(create_app()) as off:
            yield off
    finally:
        settings.openapi_enabled = True


@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_docs_pages_are_served(anonymous_client: TestClient, path: str) -> None:
    response = anonymous_client.get(path)
    assert response.status_code == 200
    assert "/openapi.json" in response.text


def test_swagger_ui_keeps_the_authorization(anonymous_client: TestClient) -> None:
    text = anonymous_client.get("/docs").text
    assert '"persistAuthorization": true' in text
    assert '"docExpansion": "none"' in text


def test_security_schemes_are_declared(schema: dict[str, Any]) -> None:
    schemes = schema["components"]["securitySchemes"]
    assert schemes["BearerAuth"]["type"] == "http"
    assert schemes["BearerAuth"]["scheme"] == "bearer"
    assert schemes["CookieAuth"] == {**schemes["CookieAuth"], "type": "apiKey", "in": "cookie", "name": "agd_session"}
    assert schema["security"] == [{"BearerAuth": []}, {"CookieAuth": []}]


def test_api_operations_use_the_default_security(schema: dict[str, Any]) -> None:
    for operation in operations(schema, "/api/v1/projects"):
        assert "security" not in operation


@pytest.mark.parametrize("path", ["/health", "/api/v1/auth/github/login", "/api/v1/auth/github/callback"])
def test_open_operations_need_no_credential(schema: dict[str, Any], path: str) -> None:
    assert all(operation["security"] == [] for operation in operations(schema, path))


@pytest.mark.parametrize("path", ["/api/v1/tokens", "/api/v1/tokens/{token_id}", "/api/v1/auth/logout"])
def test_login_only_operations_take_the_cookie(schema: dict[str, Any], path: str) -> None:
    assert all(operation["security"] == [{"CookieAuth": []}] for operation in operations(schema, path))


def test_runner_whoami_takes_a_token(schema: dict[str, Any]) -> None:
    assert all(operation["security"] == [{"BearerAuth": []}] for operation in operations(schema, "/api/v1/runner/whoami"))


def test_documented_bearer_reaches_the_api(anonymous_client: TestClient) -> None:
    # What "Authorize" sends: no session, no Origin.
    _, token = issue(scope="write")
    response = anonymous_client.post(
        "/api/v1/projects", json={"name": "Via docs", "repo_url": "https://github.com/acme/x"}, headers=bearer(token)
    )
    assert response.status_code == 201
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"])
def test_docs_can_be_turned_off(docs_off: TestClient, path: str) -> None:
    assert docs_off.get(path).status_code == 404
    assert docs_off.get("/health").json() == {"status": "ok"}
