"""Extreme calendar dates in `from`/`to` must be rejected with 422, never crash with 500 (issue #419)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.analysis import remeasure
from app.core.database import db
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

# Módulos de linha de comando com `--from`/`--to`/`--tz` (gate em test_conventions.py): nome do módulo → `main(argv, engine=)`.
CLI_MAINS = {"app.analysis.remeasure": remeasure.main}
COVERED_CLIS = frozenset(CLI_MAINS)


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


# `--from`/`--to`/`--tz` de uma linha de comando também terminam com mensagem e código 2, nunca com traceback.
CLI_PERIODS = [
    pytest.param(["--from", "9999-12-01", "--to", "9999-12-31", "--tz", "UTC"], "--to", id="date-max"),
    pytest.param(["--from", "0001-01-01", "--to", "0001-01-31", "--tz", "Asia/Tokyo"], "--from", id="date-min-positive-offset"),
    pytest.param(["--from", "2026-12-01", "--to", "2026-12-02", "--tz", "Etc/GMT+99"], "--tz", id="tz-out-of-range"),
    pytest.param(["--from", "2026-12-01", "--to", "2026-12-02", "--tz", "America"], "--tz", id="tz-directory"),
    pytest.param(["--from", "2026-12-01", "--to", "2026-12-02", "--tz", ""], "--tz", id="tz-empty"),
    pytest.param(["--from", "2026-12-01", "--to", "2026-12-02", "--tz", "a\x00b"], "--tz", id="tz-nul"),
    pytest.param(["--from", "0000-01-01", "--to", "2026-12-02", "--tz", "UTC"], "--from", id="year-zero"),
    pytest.param(["--from", "2026-12-01", "--to", "99999-01-01", "--tz", "UTC"], "--to", id="year-five-digits"),
]


@pytest.mark.parametrize("cli", sorted(CLI_MAINS))
@pytest.mark.parametrize(("period", "option"), CLI_PERIODS)
def test_extreme_cli_periods_exit_2_not_crash(
    client: TestClient,
    project: dict[str, Any],
    capsys: pytest.CaptureFixture[str],
    cli: str,
    period: list[str],
    option: str,
) -> None:
    capsys.readouterr()
    code = CLI_MAINS[cli](["--project", project["id"], *period], engine=db.engine)
    captured = capsys.readouterr()
    assert (code, captured.out) == (2, "")
    assert captured.err.startswith("Erro: ") and option in captured.err and "Traceback" not in captured.err
