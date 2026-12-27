"""Shared fixtures: an httpx.MockTransport that records every request and an ApiClient bound to it."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings

TEST_URL = "http://agentic.test"
TEST_TOKEN = "agd_pat_TESTtokenVALUEnotREAL"


@dataclass
class Recorded:
    method: str
    path: str
    params: dict[str, str]
    body: Any
    headers: httpx.Headers
    query: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class MockApi:
    """Answers each request from `responses` (keyed by "METHOD /path", path without /api/v1) or with 200 {}."""

    responses: dict[str, tuple[int, Any]] = field(default_factory=dict)
    requests: list[Recorded] = field(default_factory=list)
    error: Exception | None = None

    def respond(self, route: str, body: Any = None, status: int = 200) -> None:
        self.responses[route] = (status, body)

    @property
    def last(self) -> Recorded:
        return self.requests[-1]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        content = request.content
        self.requests.append(
            Recorded(
                method=request.method,
                path=path,
                params=dict(request.url.params),
                body=json.loads(content) if content else None,
                headers=request.headers,
                query=list(request.url.params.multi_items()),
            )
        )
        if self.error is not None:
            raise self.error
        status, body = self.responses.get(f"{request.method} {path}", (200, {}))
        if status == 204:
            return httpx.Response(204)
        return httpx.Response(status, json=body)


@pytest.fixture
def anyio_backend() -> str:
    """Async tests run on anyio (`pytestmark = pytest.mark.anyio`): its fixtures enter and exit in the
    same task, which the MCP client's task groups require."""
    return "asyncio"


@pytest.fixture
def mock_api() -> MockApi:
    return MockApi()


@pytest.fixture
async def api_client(mock_api: MockApi) -> AsyncIterator[ApiClient]:
    client = ApiClient(Settings(url=TEST_URL, token=TEST_TOKEN), transport=httpx.MockTransport(mock_api.handler))
    try:
        yield client
    finally:
        await client.aclose()
