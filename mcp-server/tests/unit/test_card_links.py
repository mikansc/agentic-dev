"""decision_keys / requirement_refs on create_card and update_card: [] is sent (clears), None is omitted."""

from typing import Any

import pytest
from mcp import Client

from agentic_mcp.client import ApiClient
from agentic_mcp.server import build_server
from tests.conftest import MockApi

pytestmark = pytest.mark.anyio

P = "11111111-1111-4111-8111-111111111111"
C = "33333333-3333-4333-8333-333333333333"


@pytest.fixture
async def mcp(api_client: ApiClient) -> Any:
    async with Client(build_server(api_client)) as client:
        yield client


async def call(mcp: Client, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    result = await mcp.call_tool(name, arguments)
    return bool(result.is_error), "".join(getattr(part, "text", "") for part in result.content)


async def test_create_card_sends_the_links(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"POST /projects/{P}/cards", {"id": C})
    is_error, text = await call(
        mcp, "create_card", {"project_id": P, "title": "T", "decision_keys": ["D2"], "requirement_refs": ["RF-18"]}
    )
    assert not is_error, text
    assert mock_api.last.body["decision_keys"] == ["D2"]
    assert mock_api.last.body["requirement_refs"] == ["RF-18"]


async def test_create_card_omits_the_links_when_not_given(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"POST /projects/{P}/cards", {"id": C})
    await call(mcp, "create_card", {"project_id": P, "title": "T"})
    assert "decision_keys" not in mock_api.last.body
    assert "requirement_refs" not in mock_api.last.body


async def test_update_card_with_empty_lists_sends_them_to_clear(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"PATCH /cards/{C}", {"id": C})
    is_error, text = await call(
        mcp, "update_card", {"card_id": C, "decision_keys": [], "requirement_refs": []}
    )
    assert not is_error, text
    assert mock_api.last.body == {"decision_keys": [], "requirement_refs": []}


async def test_update_card_with_only_one_link_leaves_the_other_untouched(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"PATCH /cards/{C}", {"id": C})
    await call(mcp, "update_card", {"card_id": C, "requirement_refs": ["RF-1"]})
    assert mock_api.last.body == {"requirement_refs": ["RF-1"]}


async def test_backend_validation_errors_reach_the_assistant_unchanged(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        f"PATCH /cards/{C}", {"detail": "Decisão D9 não existe", "code": "decision_not_found"}, status=422
    )
    is_error, text = await call(mcp, "update_card", {"card_id": C, "decision_keys": ["D9"]})
    assert is_error
    assert "Decisão D9 não existe" in text
