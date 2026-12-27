"""Extreme calendar dates in `from`/`to` must be rejected with 422, never crash with 500 (issue #419)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.analysis import remeasure
from app.scripts import first_turn_report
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
# `first_turn_report` recebe os dias em `--period ROTULO=DE:ATE` (e `--switch-at`), não em `--from`/`--to`: tem casos próprios.
COVERED_CLIS = frozenset({*CLI_MAINS, "app.scripts.first_turn_report"})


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


# O relatório do primeiro turno valida os dias antes de abrir o banco: datas extremas e fuso inválido dão código 2.
COMPARE = ["--original", "Dev", "--copy", "Dev v2", "--project", "Alpha"]
FIRST_TURN_PERIODS = [
    pytest.param(["--period", "a=9999-12-01:9999-12-31", "--tz", "UTC"], "período 'a'", id="date-max"),
    pytest.param(["--period", "a=0001-01-01:0001-01-31", "--tz", "Asia/Tokyo"], "período 'a'", id="date-min-positive-offset"),
    pytest.param(["--period", "a=0000-01-01:2026-12-02", "--tz", "UTC"], "período 'a'", id="year-zero"),
    pytest.param(["--period", "a=2026-12-01:99999-01-01", "--tz", "UTC"], "período 'a'", id="year-five-digits"),
    pytest.param(["--tz", "Etc/GMT+99"], "fuso horário", id="tz-out-of-range"),
    pytest.param(["--tz", "America"], "fuso horário", id="tz-directory"),
    pytest.param(["--tz", ""], "fuso horário", id="tz-empty"),
    pytest.param(["--tz", "a\x00b"], "fuso horário", id="tz-nul"),
    pytest.param([*COMPARE, "--switch-at", "9999-12-31", "--tz", "UTC"], "--switch-at", id="switch-date-max"),
    pytest.param([*COMPARE, "--switch-at", "0001-01-01", "--tz", "Asia/Tokyo"], "--switch-at", id="switch-date-min"),
]


@pytest.mark.parametrize(("argv", "subject"), FIRST_TURN_PERIODS)
def test_first_turn_report_extreme_periods_exit_2_not_crash(
    capsys: pytest.CaptureFixture[str], argv: list[str], subject: str
) -> None:
    code = first_turn_report.main(argv)
    captured = capsys.readouterr()
    assert (code, captured.out) == (2, "")
    assert captured.err.startswith("first_turn_report: ") and subject in captured.err and "Traceback" not in captured.err
