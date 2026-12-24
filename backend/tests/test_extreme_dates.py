"""Extreme calendar dates in `from`/`to` must be rejected with 422, never crash with 500 (issue #419)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ORIGIN, make_project, other_client

PERIODS = [
    pytest.param({"from": "9999-12-01", "to": "9999-12-31", "tz": "UTC"}, id="date-max"),
    pytest.param({"from": "0001-01-01", "to": "0001-01-31", "tz": "Asia/Tokyo"}, id="date-min-positive-offset"),
]

ROUTE_PATHS = {
    "usage-summary": "/api/v1/usage/summary",
    "handoff-metrics": "/api/v1/usage/handoff-metrics",
    "agent-calls": "/api/v1/projects/{project_id}/agent-calls",
    "agent-call-groups": "/api/v1/projects/{project_id}/agent-call-groups",
    "archived-cards": "/api/v1/projects/{project_id}/cards/archived",
}
COVERED_ROUTES = frozenset(ROUTE_PATHS.values())


def path_for(route: str, project_id: str) -> str:
    return ROUTE_PATHS[route].format(project_id=project_id)


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


@pytest.mark.parametrize("route", ROUTE_PATHS)
@pytest.mark.parametrize("period", PERIODS)
def test_extreme_dates_return_422_not_500(
    client: TestClient, project: dict[str, Any], route: str, period: dict[str, str]
) -> None:
    # Observe the HTTP status instead of letting an unhandled server exception propagate.
    observer = other_client(client, raise_server_exceptions=False)
    observer.cookies.update(client.cookies)
    observer.headers.update(ORIGIN)
    path = path_for(route, project["id"])
    response = observer.get(path, params=period)
    assert response.status_code == 422, f"{path} {period} -> {response.status_code}: {response.text[:200]}"
