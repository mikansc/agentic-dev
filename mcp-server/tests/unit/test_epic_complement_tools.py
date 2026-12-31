"""The complementary-round tools pass the backend's blocks and validation errors on unchanged."""

from typing import Any

import pytest
from mcp import Client

from agentic_mcp.client import ApiClient
from agentic_mcp.server import build_server
from tests.conftest import MockApi

pytestmark = pytest.mark.anyio

P = "11111111-1111-4111-8111-111111111111"
E = "22222222-2222-4222-8222-222222222222"
BASE = f"/projects/{P}/epics/{E}/technical"


@pytest.fixture
async def mcp(api_client: ApiClient) -> Any:
    async with Client(build_server(api_client)) as client:
        yield client


async def call(mcp: Client, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    result = await mcp.call_tool(name, arguments)
    return bool(result.is_error), "".join(getattr(part, "text", "") for part in result.content)


@pytest.mark.parametrize(
    ("tool", "arguments", "route", "code", "message"),
    [
        ("start_complementary_round", {"objective": "x"}, f"POST {BASE}/complement", "round_open", "Há uma rodada aberta"),
        ("cancel_complementary_round", {}, f"POST {BASE}/complement/cancel", "round_not_open", "Sem rodada complementar"),
        ("confirm_technical_changes", {"revision": 1}, f"POST {BASE}/confirm", "technical_changed", "Revisão mudou"),
    ],
)
async def test_backend_conflicts_are_propagated(
    mcp: Client, mock_api: MockApi, tool: str, arguments: dict[str, Any], route: str, code: str, message: str
) -> None:
    mock_api.respond(route, {"detail": message, "code": code}, status=409)
    is_error, text = await call(mcp, tool, {"project_id": P, "epic_id": E, **arguments})
    assert is_error
    assert text.startswith("conflito")
    assert message in text
    assert code in text


async def test_an_empty_objective_is_refused_by_the_backend_validation(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"POST {BASE}/complement", {"detail": "objective obrigatório", "code": "validation_error"}, status=422)
    is_error, text = await call(mcp, "start_complementary_round", {"project_id": P, "epic_id": E, "objective": ""})
    assert is_error
    assert text.startswith("validacao")
