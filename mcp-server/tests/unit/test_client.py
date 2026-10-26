"""ApiClient: auth header, error categories (research R9) and missing configuration."""

import json
import logging
from typing import Any

import httpx
import pytest

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.config import Settings
from tests.conftest import TEST_TOKEN, TEST_URL, MockApi

pytestmark = pytest.mark.anyio


def details(error: ToolError) -> dict[str, Any]:
    first, _, rest = str(error).partition("\n")
    assert first.startswith(f"{error.categoria}: ")
    parsed: dict[str, Any] = json.loads(rest)
    return parsed


async def test_sends_bearer_token_to_api_v1(api_client: ApiClient, mock_api: MockApi) -> None:
    mock_api.respond("GET /projects", [{"id": "p1"}])
    assert await api_client.get("/projects") == [{"id": "p1"}]
    assert mock_api.last.headers["authorization"] == f"Bearer {TEST_TOKEN}"
    assert mock_api.last.path == "/projects"


async def test_omits_none_params_and_body_fields(api_client: ApiClient, mock_api: MockApi) -> None:
    await api_client.get("/cards/c1/logs", params={"limit": 2000, "job_id": None})
    assert mock_api.last.params == {"limit": "2000"}
    await api_client.patch("/projects/p1", json={"name": "New", "description": None})
    assert mock_api.last.body == {"name": "New"}


async def test_204_returns_none(api_client: ApiClient, mock_api: MockApi) -> None:
    mock_api.respond("DELETE /projects/p1/agents/a1", status=204)
    assert await api_client.delete("/projects/p1/agents/a1") is None


@pytest.mark.parametrize(
    ("status", "body", "categoria", "code"),
    [
        (401, {"detail": "Invalid or expired access token", "code": "unauthenticated"}, "nao_autenticado", "unauthenticated"),
        (403, {"detail": "This access token is read-only", "code": "token_read_only"}, "sem_permissao", "token_read_only"),
        (403, {"detail": "Permission required", "code": "forbidden"}, "sem_permissao", "forbidden"),
        (404, {"detail": "Project not found", "code": "not_found"}, "nao_encontrado", "not_found"),
        (409, {"detail": "No runner online", "code": "runner_offline"}, "conflito", "runner_offline"),
        (409, {"detail": "Phases locked", "code": "phases_locked", "active_deliveries": 2}, "conflito", "phases_locked"),
        (409, {"detail": "Stale", "code": "phases_changed"}, "conflito", "phases_changed"),
        (409, {"detail": "A job is running", "code": "job_running"}, "conflito", "job_running"),
        (500, {"detail": "boom"}, "indisponivel", None),
        (503, {"detail": "down"}, "indisponivel", None),
    ],
)
async def test_status_maps_to_category(
    api_client: ApiClient, mock_api: MockApi, status: int, body: dict[str, Any], categoria: str, code: str | None
) -> None:
    mock_api.respond("GET /projects", body, status=status)
    with pytest.raises(ToolError) as caught:
        await api_client.get("/projects")
    error = caught.value
    assert error.categoria == categoria
    parsed = details(error)
    assert parsed["categoria"] == categoria
    assert parsed["code"] == code
    assert parsed["status"] == status
    if status < 500:
        # The backend message reaches the assistant unchanged.
        assert str(error).startswith(f"{categoria}: {body['detail']}\n")


async def test_conflict_keeps_backend_extras(api_client: ApiClient, mock_api: MockApi) -> None:
    usages = [{"scope": "column", "target": "review"}]
    mock_api.respond("DELETE /projects/p/agents/a", {"detail": "Agent in use", "code": "conflict", "usages": usages}, 409)
    with pytest.raises(ToolError) as caught:
        await api_client.delete("/projects/p/agents/a")
    assert details(caught.value)["detalhes"] == {"usages": usages}


async def test_fastapi_422_lists_fields(api_client: ApiClient, mock_api: MockApi) -> None:
    body = {
        "detail": [
            {"type": "string_too_long", "loc": ["body", "phases", 0, "name"], "msg": "String should have at most 60 characters"},
            {"type": "missing", "loc": ["body", "version"], "msg": "Field required"},
        ]
    }
    mock_api.respond("PUT /projects/p/phases", body, status=422)
    with pytest.raises(ToolError) as caught:
        await api_client.put("/projects/p/phases", json={})
    error = caught.value
    assert error.categoria == "validacao"
    assert details(error)["detalhes"]["campos"] == [
        {"campo": "phases.0.name", "regra": "String should have at most 60 characters"},
        {"campo": "version", "regra": "Field required"},
    ]


async def test_domain_422_lists_fields_from_errors(api_client: ApiClient, mock_api: MockApi) -> None:
    body = {
        "detail": "Invalid phase configuration",
        "code": "validation_error",
        "errors": [{"loc": ["phases", 2, "name"], "msg": "Name already used"}],
    }
    mock_api.respond("PUT /projects/p/phases", body, status=422)
    with pytest.raises(ToolError) as caught:
        await api_client.put("/projects/p/phases", json={})
    parsed = details(caught.value)
    assert str(caught.value).startswith("validacao: Invalid phase configuration\n")
    assert parsed["code"] == "validation_error"
    assert parsed["detalhes"]["campos"] == [{"campo": "phases.2.name", "regra": "Name already used"}]


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
async def test_network_failures_are_unavailable(api_client: ApiClient, mock_api: MockApi, error: Exception) -> None:
    mock_api.error = error
    with pytest.raises(ToolError) as caught:
        await api_client.get("/projects")
    assert caught.value.categoria == "indisponivel"
    assert details(caught.value)["status"] is None


@pytest.mark.parametrize(
    ("settings", "missing"),
    [
        (Settings(url=None, token=None), ["AGENTIC_MCP_URL", "AGENTIC_MCP_TOKEN"]),
        (Settings(url=TEST_URL, token=None), ["AGENTIC_MCP_TOKEN"]),
        (Settings(url=None, token=TEST_TOKEN), ["AGENTIC_MCP_URL"]),
    ],
)
async def test_missing_configuration_is_unauthenticated(
    mock_api: MockApi, settings: Settings, missing: list[str]
) -> None:
    client = ApiClient(settings, transport=httpx.MockTransport(mock_api.handler))
    with pytest.raises(ToolError) as caught:
        await client.get("/projects")
    assert caught.value.categoria == "nao_autenticado"
    for name in missing:
        assert name in str(caught.value)
    assert mock_api.requests == []
    await client.aclose()


def test_settings_read_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTIC_MCP_URL", "https://agentic.example.com/")
    monkeypatch.setenv("AGENTIC_MCP_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("AGENTIC_MCP_TIMEOUT", "3.5")
    settings = Settings.from_env()
    assert (settings.url, settings.token, settings.timeout) == ("https://agentic.example.com", TEST_TOKEN, 3.5)
    assert settings.missing == []
    monkeypatch.delenv("AGENTIC_MCP_TOKEN")
    monkeypatch.delenv("AGENTIC_MCP_TIMEOUT")
    settings = Settings.from_env()
    assert settings.timeout == 15.0
    assert settings.missing == ["AGENTIC_MCP_TOKEN"]


async def test_logs_never_contain_the_token(
    api_client: ApiClient, mock_api: MockApi, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    mock_api.respond("GET /projects", {"detail": "boom"}, status=500)
    with pytest.raises(ToolError):
        await api_client.get("/projects")
    mock_api.error = httpx.ConnectError("refused")
    with pytest.raises(ToolError):
        await api_client.get("/projects")
    assert caplog.records, "failures should be logged"
    assert TEST_TOKEN not in caplog.text


async def test_token_provider_is_read_on_every_request(mock_api: MockApi) -> None:
    tokens = iter(["agd_pat_first", "agd_pat_second"])
    client = ApiClient(
        Settings(url=TEST_URL, token=None),
        transport=httpx.MockTransport(mock_api.handler),
        token_provider=lambda: next(tokens),
    )
    await client.get("/projects")
    await client.get("/projects")
    assert [r.headers["authorization"] for r in mock_api.requests] == ["Bearer agd_pat_first", "Bearer agd_pat_second"]
    await client.aclose()


async def test_token_provider_without_token_is_unauthenticated(mock_api: MockApi) -> None:
    client = ApiClient(
        Settings(url=TEST_URL, token=None), transport=httpx.MockTransport(mock_api.handler), token_provider=lambda: None
    )
    with pytest.raises(ToolError) as caught:
        await client.get("/projects")
    assert caught.value.categoria == "nao_autenticado"
    assert "AGENTIC_MCP_TOKEN" not in str(caught.value)
    assert mock_api.requests == []
    await client.aclose()
