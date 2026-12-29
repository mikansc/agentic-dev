"""Negative verification for issue #635: reintroducing a removed MCP tool in a living doc is rejected."""

from collections.abc import AsyncIterator

import pytest
from mcp import Client

from agentic_mcp.client import ApiClient
from agentic_mcp.server import build_server

from tests.contract.test_tools import (
    LIVING_MCP_DOCS,
    living_mcp_doc_texts,
    stale_mcp_tool_references,
    tools,
)

pytestmark = pytest.mark.anyio

DOCS_WITH_REMOVED_TOOL = (
    "docs/use-cases/UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md",
    "docs/user-stories/US039 - Operar Plataforma via Assistentes Externos com Servidor MCP.md",
    "mcp-server/README.md",
)


@pytest.fixture
async def mcp(api_client: ApiClient) -> AsyncIterator[Client]:
    async with Client(build_server(api_client)) as client:
        yield client


@pytest.mark.parametrize("doc", DOCS_WITH_REMOVED_TOOL)
async def test_gate_flags_removed_tool_with_file_line_and_name(mcp: Client, doc: str) -> None:
    assert doc in LIVING_MCP_DOCS
    catalog = set(await tools(mcp))
    texts = living_mcp_doc_texts()
    clean_lines = texts[doc].count("\n") + 1
    texts[doc] += "\nUse `set_column_handoff` para configurar handoff.\n"

    stale = stale_mcp_tool_references(texts, catalog)

    assert stale == [f"{doc}:{clean_lines + 1}: `set_column_handoff`"]
