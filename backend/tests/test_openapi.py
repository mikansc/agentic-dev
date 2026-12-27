"""API docs: /openapi.json, Swagger UI and ReDoc, with the authentication of AuthMiddleware documented (#154)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.openapi import API_VERSION
from app.main import create_app
from app.services.sessions import SESSION_COOKIE
from tests.conftest import bearer, issue, other_client, sign_in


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


@pytest.fixture
def docs_locked(client: TestClient) -> Iterator[TestClient]:
    """App with AGENTIC_OPENAPI_REQUIRES_LOGIN=true and no credential, sharing the database of `client`."""
    settings = get_settings()
    settings.openapi_requires_login = True
    try:
        with TestClient(create_app()) as locked:
            yield locked
    finally:
        settings.openapi_requires_login = False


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


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/tokens",
        "/api/v1/tokens/{token_id}",
        "/api/v1/auth/logout",
        "/api/v1/me/github-pat",
    ],
)
def test_login_only_operations_take_the_cookie(schema: dict[str, Any], path: str) -> None:
    assert all(operation["security"] == [{"CookieAuth": []}] for operation in operations(schema, path))


def test_runner_whoami_takes_a_token(schema: dict[str, Any]) -> None:
    whoami = operations(schema, "/api/v1/runner/whoami")
    assert all(operation["security"] == [{"BearerAuth": []}] for operation in whoami)


def test_documented_bearer_reaches_the_api(anonymous_client: TestClient) -> None:
    # What "Authorize" sends: no session, no Origin.
    _, token = issue(scope="write")
    response = anonymous_client.post(
        "/api/v1/projects", json={"name": "Via docs", "repositories": [{"repo_url": "https://github.com/acme/x"}]}, headers=bearer(token)
    )
    assert response.status_code == 201
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"])
def test_docs_can_be_turned_off(docs_off: TestClient, path: str) -> None:
    assert docs_off.get(path).status_code == 404
    assert docs_off.get("/health").json() == {"status": "ok"}


def test_document_describes_the_api(schema: dict[str, Any]) -> None:
    assert schema["info"]["version"] == API_VERSION
    assert "agd_pat_" in schema["info"]["description"]
    # Both session-only families are documented: tokens and the personal GitHub PAT (D2).
    assert "/api/v1/tokens*" in schema["info"]["description"]
    assert "/api/v1/me/github-pat" in schema["info"]["description"]
    tags = {tag["name"] for tag in schema["tags"]}
    used = {tag for path in schema["paths"].values() for operation in path.values() for tag in operation["tags"]}
    assert used <= tags


def test_errors_share_one_schema(schema: dict[str, Any]) -> None:
    error = schema["components"]["schemas"]["ErrorResponse"]
    assert set(error["required"]) == {"detail", "code"}
    assert error["additionalProperties"] is True


def error_statuses(schema: dict[str, Any], path: str, method: str) -> set[str]:
    ref = {"$ref": "#/components/schemas/ErrorResponse"}
    responses = schema["paths"][path][method]["responses"]
    return {
        status
        for status, response in responses.items()
        if response.get("content", {}).get("application/json", {}).get("schema") == ref
    }


def test_api_operations_document_common_errors(schema: dict[str, Any]) -> None:
    assert error_statuses(schema, "/api/v1/projects", "get") == {"401", "403"}
    assert error_statuses(schema, "/api/v1/projects", "post") == {"401", "403", "409"}
    assert error_statuses(schema, "/api/v1/projects/{project_id}", "get") == {"401", "403", "404"}
    assert error_statuses(schema, "/api/v1/projects/{project_id}", "patch") == {"401", "403", "404", "409"}


@pytest.mark.parametrize(("path", "method"), [("/health", "get"), ("/api/v1/auth/github/login", "get")])
def test_open_operations_document_no_auth_errors(schema: dict[str, Any], path: str, method: str) -> None:
    assert error_statuses(schema, path, method) == set()


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc"])
def test_docs_can_require_login(client: TestClient, docs_locked: TestClient, path: str) -> None:
    response = docs_locked.get(path)
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required", "code": "unauthenticated"}
    assert "www-authenticate" not in response.headers
    signed_in = other_client(docs_locked)
    sign_in(signed_in, client.cookies[SESSION_COOKIE])
    assert signed_in.get(path).status_code == 200


def test_locked_docs_take_a_token(docs_locked: TestClient) -> None:
    _, read = issue(scope="read")
    assert docs_locked.get("/openapi.json", headers=bearer(read)).status_code == 200
    _, runner = issue(scope="runner")
    assert docs_locked.get("/openapi.json", headers=bearer(runner)).status_code == 403
    assert docs_locked.get("/openapi.json", headers=bearer("agd_pat_whatever")).status_code == 401
    assert docs_locked.get("/health").json() == {"status": "ok"}
