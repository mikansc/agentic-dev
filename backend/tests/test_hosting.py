import base64
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings, normalize_database_url
from app.main import create_app
from tests.conftest import make_project

AUTH = ("admin", "s3cret")
AUTH_HEADER = {"Authorization": "Basic " + base64.b64encode(b"admin:s3cret").decode()}


@pytest.fixture
def secured(client: TestClient, tmp_path: Path) -> Iterator[TestClient]:
    """App with basic auth and a static frontend, sharing the database prepared by `client`."""
    (tmp_path / "index.html").write_text("<title>Agentic Dev</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('app')")
    settings = get_settings()
    settings.basic_auth_user, settings.basic_auth_password = AUTH
    settings.static_dir = str(tmp_path)
    try:
        with TestClient(create_app()) as secured_client:
            yield secured_client
    finally:
        settings.basic_auth_user = settings.basic_auth_password = settings.static_dir = None


def test_api_and_ui_require_login(secured: TestClient) -> None:
    for path in ("/", "/api/v1/projects"):
        response = secured.get(path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Basic")
    assert secured.get("/api/v1/projects", auth=("admin", "wrong")).status_code == 401
    assert secured.get("/api/v1/projects", auth=AUTH).json() == []
    assert "<title>Agentic Dev</title>" in secured.get("/", auth=AUTH).text


def test_health_stays_open(secured: TestClient) -> None:
    assert secured.get("/health").json() == {"status": "ok"}


def test_browser_websocket_requires_login(secured: TestClient) -> None:
    project = make_project(TestClient(secured.app, headers=AUTH_HEADER))
    with pytest.raises(WebSocketDisconnect):
        with secured.websocket_connect(f"/ws/clients?project_id={project['id']}"):
            pass
    authed = TestClient(secured.app, headers=AUTH_HEADER)
    with authed.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        assert ws.receive_json()["type"] == "RUNNER_STATUS"


def test_runner_websocket_uses_token_not_login(secured: TestClient) -> None:
    project = make_project(TestClient(secured.app, headers=AUTH_HEADER))
    with secured.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "r", "protocol_version": 2}
        )
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"


def test_api_routes_win_over_static_mount(secured: TestClient) -> None:
    assert secured.get("/api/v1/projects/not-a-uuid", auth=AUTH).status_code == 422


@pytest.mark.parametrize("path", ["/projects/abc/board", "/projects/abc/deliveries/archive", "/"])
def test_page_paths_serve_the_spa(secured: TestClient, path: str) -> None:
    response = secured.get(path, auth=AUTH)
    assert response.status_code == 200
    assert "<title>Agentic Dev</title>" in response.text


def test_page_paths_still_require_login(secured: TestClient) -> None:
    assert secured.get("/projects/abc/board").status_code == 401


def test_real_assets_are_served(secured: TestClient) -> None:
    assert secured.get("/assets/app.js", auth=AUTH).text == "console.log('app')"


@pytest.mark.parametrize("path", ["/assets/missing.js", "/api/v1/missing", "/ws/missing", "/mcp/x", "/openapi.json/x"])
def test_missing_files_and_api_paths_stay_404(secured: TestClient, path: str) -> None:
    response = secured.get(path, auth=AUTH)
    assert response.status_code == 404
    assert "<title>" not in response.text


def test_mcp_wins_over_static_mount(secured: TestClient) -> None:
    # A GET at /mcp is the SPA's business only if it were a page; it is reserved, and POST reaches MCP.
    assert "<title>" not in secured.get("/mcp", auth=AUTH).text
    response = secured.post("/mcp", headers={"Authorization": "Bearer agd_pat_unknown"}, content="{}")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer realm="Agentic Dev MCP"'


def test_only_reads_fall_back_to_the_spa(secured: TestClient) -> None:
    response = secured.post("/projects/abc/board", auth=AUTH)
    assert response.status_code != 200
    assert "<title>" not in response.text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "postgresql://u:p@ep-x.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@ep-x.us-east-1.aws.neon.tech/neondb?ssl=require",
        ),
        ("postgres://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
        ("postgresql+asyncpg://u:p@host/db", "postgresql+asyncpg://u:p@host/db"),
        ("sqlite+aiosqlite:///x.db", "sqlite+aiosqlite:///x.db"),
    ],
)
def test_database_url_normalization(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected
