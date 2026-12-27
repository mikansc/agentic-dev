from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings, normalize_database_url
from app.main import create_app
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services.sessions import SESSION_COOKIE
from tests.conftest import make_project, other_client, sign_in


@pytest.fixture
def hosted(client: TestClient, tmp_path: Path) -> Iterator[TestClient]:
    """App serving a static frontend, without credentials, sharing the database prepared by `client`."""
    (tmp_path / "index.html").write_text("<title>Agentic Dev</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('app')")
    settings = get_settings()
    settings.static_dir = str(tmp_path)
    try:
        with TestClient(create_app()) as hosted_client:
            yield hosted_client
    finally:
        settings.static_dir = None


@pytest.fixture
def signed_in(client: TestClient, hosted: TestClient) -> TestClient:
    """The hosted app with the admin's session."""
    other = other_client(hosted)
    sign_in(other, client.cookies[SESSION_COOKIE])
    return other


def test_api_requires_login_without_a_basic_challenge(hosted: TestClient, signed_in: TestClient) -> None:
    response = hosted.get("/api/v1/projects")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required", "code": "unauthenticated"}
    assert "www-authenticate" not in response.headers
    assert signed_in.get("/api/v1/projects").json() == []


@pytest.mark.parametrize("path", ["/", "/login", "/projects/abc/board", "/projects/abc/epics/archive"])
def test_pages_are_open(hosted: TestClient, path: str) -> None:
    # The SPA holds no data; it sends the visitor to /login when the API answers 401 (012).
    response = hosted.get(path)
    assert response.status_code == 200
    assert "<title>Agentic Dev</title>" in response.text


def test_health_stays_open(hosted: TestClient) -> None:
    assert hosted.get("/health").json() == {"status": "ok"}


def test_browser_websocket_requires_login(hosted: TestClient, signed_in: TestClient) -> None:
    project = make_project(signed_in)
    with pytest.raises(WebSocketDisconnect):
        with hosted.websocket_connect(f"/ws/clients?project_id={project['id']}"):
            pass
    with signed_in.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        assert ws.receive_json()["type"] == "RUNNER_STATUS"


def test_runner_websocket_uses_token_not_login(hosted: TestClient, signed_in: TestClient) -> None:
    project = make_project(signed_in)
    with hosted.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "r", "protocol_version": RUNNER_PROTOCOL_VERSION}
        )
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"


def test_api_routes_win_over_static_mount(signed_in: TestClient) -> None:
    assert signed_in.get("/api/v1/projects/not-a-uuid").status_code == 422


def test_real_assets_are_served(hosted: TestClient) -> None:
    assert hosted.get("/assets/app.js").text == "console.log('app')"


@pytest.mark.parametrize("path", ["/assets/missing.js", "/api/v1/missing", "/ws/missing", "/mcp/x", "/openapi.json/x"])
def test_missing_files_and_api_paths_stay_404(signed_in: TestClient, path: str) -> None:
    response = signed_in.get(path)
    assert response.status_code == 404
    assert "<title>" not in response.text


def test_mcp_wins_over_static_mount(hosted: TestClient) -> None:
    # A GET at /mcp is the SPA's business only if it were a page; it is reserved, and POST reaches MCP.
    assert "<title>" not in hosted.get("/mcp").text
    response = hosted.post("/mcp", headers={"Authorization": "Bearer agd_pat_unknown"}, content="{}")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer realm="Agentic Dev MCP"'


def test_only_reads_fall_back_to_the_spa(hosted: TestClient) -> None:
    response = hosted.post("/projects/abc/board")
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
