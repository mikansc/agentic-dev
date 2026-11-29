"""Board references (`board_id`) that are optional: an ID, a prefix or nothing at all."""

import pytest

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools.boards import resolve_board_ref
from tests.conftest import MockApi

pytestmark = pytest.mark.anyio

P = "11111111-1111-4111-8111-111111111111"


async def test_an_id_or_no_reference_needs_no_lookup(api_client: ApiClient, mock_api: MockApi) -> None:
    assert await resolve_board_ref(api_client, None, None) is None
    assert await resolve_board_ref(api_client, None, "b9") == "b9"
    assert mock_api.requests == []


async def test_a_prefix_is_looked_up_in_the_project(api_client: ApiClient, mock_api: MockApi) -> None:
    mock_api.respond(f"GET /projects/{P}/boards/by-prefix/SPEC", {"id": "b2"})
    assert await resolve_board_ref(api_client, P, "SPEC") == "b2"
    assert [(r.method, r.path) for r in mock_api.requests] == [("GET", f"/projects/{P}/boards/by-prefix/SPEC")]


async def test_a_prefix_without_the_project_is_a_local_validation_error(
    api_client: ApiClient, mock_api: MockApi
) -> None:
    with pytest.raises(ToolError) as error:
        await resolve_board_ref(api_client, None, "SPEC")
    assert error.value.categoria == "validacao"
    assert "project_id" in str(error.value)
    assert mock_api.requests == []
