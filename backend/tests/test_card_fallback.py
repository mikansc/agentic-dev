"""Persistence of fallback metadata, per-attempt UsageRecord, and on-demand primary logs (epic f80aaa16, D5/D10/D11)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, UsageRecord
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION
from app.services import agents as agent_service
from app.services.orchestrator import MAX_FALLBACK_PRIMARY_LOG_BYTES
from tests.test_websocket_protocol import wait_for
from tests.conftest import (
    simulate_protocol,
    issue_token,
    make_agent,
    make_project,
    repo_slug,
    run_db,
    set_column_pipelines,
    sync_runner,
)


def _create_model(
    client: TestClient,
    *,
    title: str,
    identifier: str,
    harness: str,
    input_price: str,
    output_price: str,
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/models",
        json={
            "title": title,
            "identifier": identifier,
            "harness": harness,
            "input_price_per_mtok": input_price,
            "output_price_per_mtok": output_price,
            "available_efforts": ["low", "high"],
        },
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _register(
    ws: Any,
    token: str,
    *,
    repos: list[str],
    harnesses: list[str],
    protocol_version: int = RUNNER_PROTOCOL_VERSION,
) -> None:
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": "laptop",
            "version": "0.11.0",
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": repos,
            "harnesses": harnesses,
            "protocol_version": max(protocol_version, MIN_RUNNER_PROTOCOL_VERSION),
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    if protocol_version < MIN_RUNNER_PROTOCOL_VERSION:
        simulate_protocol(reply["runner_id"], protocol_version)  # older runners are refused at the socket
    for _ in repos:
        assert ws.receive_json()["type"] == "WORKTREE_SYNC"


def _dispatch_card(client: TestClient, project: dict[str, Any], ws: Any, *, title: str = "Fix login") -> tuple[dict[str, Any], dict[str, Any]]:
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": title})
    assert card.status_code == 201, card.text
    card_data = dict(card.json())
    move = client.post(f"/api/v1/cards/{card_data['id']}/move", json={"column": "doing"})
    assert move.status_code == 200, move.text
    dispatches = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert len(dispatches) == 1
    return card_data, dispatches[0]


def _setup_agent_with_fallback(client: TestClient, project: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    primary = _create_model(
        client,
        title="Claude Sonnet",
        identifier="claude-sonnet-4",
        harness="claude",
        input_price="1.00",
        output_price="10.00",
    )
    fallback = _create_model(
        client,
        title="Gemini 4 Neon",
        identifier="gemini-4-neon",
        harness="agy",
        input_price="2.00",
        output_price="20.00",
    )
    agent = make_agent(
        client,
        project["id"],
        name="Dev",
        model_id=primary["id"],
        effort="high",
        fallback_model_id=fallback["id"],
        fallback_effort="low",
    )
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    return primary, fallback


def _setup_agent_with_codex_fallback(client: TestClient, project: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    primary = _create_model(
        client, title="Claude Sonnet", identifier="claude-sonnet-4", harness="claude", input_price="1.00", output_price="10.00"
    )
    fallback = _create_model(
        client, title="GPT Codex", identifier="gpt-5.4", harness="codex", input_price="2.00", output_price="20.00"
    )
    agent = make_agent(client, project["id"], name="Dev", model_id=primary["id"], effort="high", fallback_model_id=fallback["id"], fallback_effort="low")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    return primary, fallback


def _finish_with_unavailable_codex(ws: Any, dispatch: dict[str, Any], primary: dict[str, Any], fallback: dict[str, Any], reason: str) -> None:
    _finish_step(
        ws,
        dispatch,
        status="failed",
        error=f"Modelo principal: Agent 'Dev' exited with code 1\nModelo de fallback (GPT Codex): {reason}",
        fallback={
            "status": "unavailable_harness",
            "model": fallback["identifier"],
            "title": fallback["title"],
            "harness": "codex",
            "error": reason,
        },
        primary_attempt={
            "model": primary["identifier"],
            "harness": "claude",
            "error": "Agent 'Dev' exited with code 1",
            "reason_code": "quota_or_rate_limit",
        },
    )


def test_codex_fallback_on_a_runner_below_protocol_24_is_not_executed_with_an_update_runner_reason(
    client: TestClient,
) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_codex_fallback(client, project)
    token = issue_token(client, name="v22")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=23)
        card, dispatch = _dispatch_card(client, project, ws)  # the work is dispatched: the fallback never blocks it
        _finish_with_unavailable_codex(ws, dispatch, primary, fallback, "não executado: Unknown harness: 'codex'")

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    reason = "não executado: o Runner desta máquina não reconhece o Codex. Atualize o Runner."
    assert run["fallback"]["status"] == "unavailable_harness"
    assert run["fallback"]["error"] == reason
    assert run["fallback"]["primary_error"] == "Agent 'Dev' exited with code 1"
    assert run["error"] == f"Modelo principal: Agent 'Dev' exited with code 1\nModelo de fallback (GPT Codex): {reason}"


def test_codex_fallback_on_a_v24_runner_keeps_the_reason_the_runner_reported(client: TestClient) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_codex_fallback(client, project)
    token = issue_token(client, name="v23")["token"]
    reason = "não executado: o Codex não está instalado nesta máquina. Instale o Codex e clique em 'Verificar agora'."
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_with_unavailable_codex(ws, dispatch, primary, fallback, reason)

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["fallback"]["status"] == "unavailable_harness"
    assert run["fallback"]["error"] == reason
    assert run["error"].endswith(f"Modelo de fallback (GPT Codex): {reason}")


def _usage_payload(model: str, input_tokens: int, output_tokens: int) -> dict[str, Any]:
    return {
        "state": "complete",
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "models": [
            {
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
            }
        ],
    }


def _finish_step(ws: Any, dispatch: dict[str, Any], **extra: Any) -> None:
    status = extra.pop("status", "success")
    output = extra.pop("output", "done")
    ws.send_json(
        {
            "type": "AGENT_RUN_STARTED",
            "job_id": dispatch["job_id"],
            "step_index": 0,
            "started_at": "2026-12-21T12:00:00Z",
        }
    )
    ws.send_json(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": 0,
            "status": status,
            "output": output,
            "finished_at": "2026-12-21T12:01:00Z",
            **extra,
        }
    )
    ws.send_json(
        {
            "type": "JOB_FINISHED",
            "job_id": dispatch["job_id"],
            "status": status,
            "error": extra.get("error"),
            "finished_at": "2026-12-21T12:01:00Z",
        }
    )
    sync_runner(ws)


def test_fallback_keeps_single_run_and_records_usage_per_attempt_with_harness_pricing(client: TestClient) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            usage=_usage_payload(fallback["identifier"], input_tokens=1_000_000, output_tokens=0),
            fallback={
                "status": "success",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
                "effort": "low",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit",
                "reason_summary": "Cota ou limite de taxa",
                "usage": _usage_payload(primary["identifier"], input_tokens=1_000_000, output_tokens=0),
                "logs": "primary stdout line\n",
                "logs_truncated": False,
            },
        )

    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert len(runs) == 1
    run = runs[0]
    assert "fallback_primary_logs" not in run
    assert "primary stdout line" not in str(run)

    fb = run["fallback"]
    assert fb["status"] == "success"
    assert fb["reason_code"] == "quota_or_rate_limit"
    assert fb["model"] == fallback["identifier"]
    assert fb["harness"] == "agy"
    assert fb["effort"] == "low"
    assert fb["primary_model"] == primary["identifier"]
    assert fb["primary_harness"] == "claude"
    assert fb["primary_effort"] == "high"
    assert fb["primary_logs_available"] is True
    assert fb["primary_logs_truncated"] is False

    async def load_records(session: AsyncSession) -> tuple[list[AgentRun], list[UsageRecord]]:
        agent_runs = list((await session.scalars(select(AgentRun).where(AgentRun.card_id == uuid.UUID(card["id"])))).all())
        records = list(
            (
                await session.scalars(
                    select(UsageRecord)
                    .where(UsageRecord.agent_run_id == agent_runs[0].id)
                    .order_by(UsageRecord.attempt_index)
                )
            ).all()
        )
        return agent_runs, records

    agent_runs, records = run_db(load_records)
    assert len(agent_runs) == 1
    assert len(records) == 2

    attempt1, attempt2 = records
    assert (attempt1.attempt_index, attempt1.run_status) == (1, "failed")
    assert attempt1.cost_usd == Decimal("1.000000")
    assert (attempt2.attempt_index, attempt2.run_status) == (2, "success")
    assert attempt2.cost_usd == Decimal("2.000000")

    # AgentRunRead points usage/usage_record_id to the effective attempt (fallback) and fallback.primary_usage to attempt 1.
    assert run["usage_record_id"] == str(attempt2.id)
    assert fb["primary_usage_record_id"] == str(attempt1.id)
    assert Decimal(str(fb["primary_usage"]["cost_usd"])) == Decimal("1.000000")

    # Waste rule counts only the failed primary attempt (attempt 1), not the succeeded fallback (attempt 2).
    groups = client.get(f"/api/v1/projects/{project['id']}/agent-call-groups")
    assert groups.status_code == 200, groups.text
    [group] = groups.json()["items"]
    waste = next(s for s in group["signals"] if s["key"] == "waste")
    # 1 of 2M total tokens (the failed primary attempt) = 0.5 share of waste.
    assert waste["value"] == 0.5


def test_fallback_unknown_reason_code_is_dropped_and_cancelled_before_start_records_only_primary(
    client: TestClient,
) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            status="cancelled",
            error="Job cancelled",
            usage=None,
            fallback={
                "status": "cancelled",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
                "effort": "low",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit",
                "reason_code": "invented_by_runner",
                "usage": _usage_payload(primary["identifier"], input_tokens=500, output_tokens=100),
            },
        )

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["fallback"]["status"] == "cancelled"
    assert run["fallback"]["reason_code"] is None
    assert run["fallback"]["primary_logs_available"] is False

    async def load_usage_count(session: AsyncSession) -> list[UsageRecord]:
        return list(
            (await session.scalars(select(UsageRecord).where(UsageRecord.agent_run_id == uuid.UUID(run["id"])))).all()
        )

    records = run_db(load_usage_count)
    assert len(records) == 1
    assert records[0].attempt_index == 1
    assert records[0].run_status == "failed"


def test_fallback_logs_endpoint_redacts_truncates_and_enforces_card_scope(client: TestClient) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    oversized = ("A" * MAX_FALLBACK_PRIMARY_LOG_BYTES) + "\nsk-ant-api03-secretvalue1234567890\nTAIL_MARKER\n"

    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws, title="Card A")
        _finish_step(
            ws,
            dispatch,
            usage=_usage_payload(fallback["identifier"], input_tokens=10, output_tokens=5),
            fallback={
                "status": "success",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit",
                "reason_code": "quota_or_rate_limit",
                "logs": oversized,
                "logs_truncated": False,
            },
        )
        other_card, other_dispatch = _dispatch_card(client, project, ws, title="Card B")
        _finish_step(ws, other_dispatch, usage=_usage_payload(primary["identifier"], input_tokens=10, output_tokens=5))

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    [other_run] = client.get(f"/api/v1/cards/{other_card['id']}/runs").json()

    resp = client.get(f"/api/v1/cards/{card['id']}/runs/{run['id']}/fallback-logs")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["truncated"] is True
    assert len(body["logs"].encode("utf-8")) <= MAX_FALLBACK_PRIMARY_LOG_BYTES
    assert "TAIL_MARKER" in body["logs"]
    assert "sk-ant-api03-secretvalue1234567890" not in body["logs"]

    # 404 cases: wrong card, unknown run, unknown card, run without fallback logs.
    assert client.get(f"/api/v1/cards/{other_card['id']}/runs/{run['id']}/fallback-logs").status_code == 404
    assert client.get(f"/api/v1/cards/{card['id']}/runs/{uuid.uuid4()}/fallback-logs").status_code == 404
    assert client.get(f"/api/v1/cards/{uuid.uuid4()}/runs/{run['id']}/fallback-logs").status_code == 404
    assert client.get(f"/api/v1/cards/{other_card['id']}/runs/{other_run['id']}/fallback-logs").status_code == 404


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_outdated_runner_sets_primary_usage_record_id_and_has_no_fallback_logs(client: TestClient) -> None:
    project = make_project(client)
    primary, _ = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="old")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=15)
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            status="failed",
            error="API Error: 429 rate_limit_error",
            usage=_usage_payload(primary["identifier"], input_tokens=200, output_tokens=50),
        )

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["fallback"]["status"] == "outdated_runner"
    assert run["fallback"]["primary_usage_record_id"] == run["usage_record_id"]
    assert run["fallback"]["primary_logs_available"] is False
    assert client.get(f"/api/v1/cards/{card['id']}/runs/{run['id']}/fallback-logs").status_code == 404


def test_list_runs_does_not_load_fallback_primary_logs(client: TestClient) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            fallback={"status": "success", "model": fallback["identifier"], "harness": "agy"},
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit",
                "reason_code": "quota_or_rate_limit",
                "logs": "secret-deferred-log-content",
            },
        )

    async def check_deferred(session: AsyncSession) -> list[str]:
        from sqlalchemy import inspect as sa_inspect

        runs = await agent_service.list_runs(session, AgentRun.card_id == uuid.UUID(card["id"]))
        assert len(runs) == 1
        return list(sa_inspect(runs[0]).unloaded)

    unloaded = run_db(check_deferred)
    assert "fallback_primary_logs" in unloaded


def test_invalid_handoff_records_failed_usage_status_for_waste(client: TestClient) -> None:
    """R3: when an invalid `<handoff>` downgrades `run.status` to failed, `usage_records.run_status` matches."""
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    # The agent delivers a handoff (its manifest has a `produce`), so a step with an unusable one fails (D13).
    agent = next(a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Dev")
    assert (
        client.patch(
            f"/api/v1/projects/{project['id']}/agents/{agent['id']}",
            json={"context_manifest": {**agent["context_manifest"], "produce": {}}},
        ).status_code
        == 200
    )
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card_fb, dispatch_fb = _dispatch_card(client, project, ws, title="Fallback invalid handoff")
        _finish_step(
            ws,
            dispatch_fb,
            status="success",
            handoff={"summary": "missing required fields"},
            usage=_usage_payload(fallback["identifier"], input_tokens=500, output_tokens=100),
            fallback={
                "status": "success",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
                "effort": "low",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit",
                "usage": _usage_payload(primary["identifier"], input_tokens=400, output_tokens=100),
            },
        )
        card_plain, dispatch_plain = _dispatch_card(client, project, ws, title="Plain invalid handoff")
        _finish_step(
            ws,
            dispatch_plain,
            status="success",
            handoff={"summary": "missing required fields"},
            usage=_usage_payload(primary["identifier"], input_tokens=300, output_tokens=50),
        )

    def run_of(card: dict[str, Any]) -> dict[str, Any]:
        [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
        return run

    # The handoff is judged after the step ends, in the background (epic 04edd5a0, D18).
    wait_for(lambda: run_of(card_fb)["status"] == "failed" and run_of(card_plain)["status"] == "failed")
    run_fb, run_plain = run_of(card_fb), run_of(card_plain)
    assert run_fb["status"] == "failed"
    assert run_plain["status"] == "failed"

    def fetch_usages(run_id: str) -> list[UsageRecord]:
        async def _q(session: AsyncSession) -> list[UsageRecord]:
            return list(
                (
                    await session.scalars(
                        select(UsageRecord)
                        .where(UsageRecord.agent_run_id == uuid.UUID(run_id))
                        .order_by(UsageRecord.attempt_index)
                    )
                ).all()
            )

        return run_db(_q)

    fb_records = fetch_usages(run_fb["id"])
    assert [(r.attempt_index, r.run_status) for r in fb_records] == [(1, "failed"), (2, "failed")]

    plain_records = fetch_usages(run_plain["id"])
    assert [(r.attempt_index, r.run_status) for r in plain_records] == [(1, "failed")]

    groups = client.get(f"/api/v1/projects/{project['id']}/agent-call-groups")
    assert groups.status_code == 200, groups.text
    [group] = groups.json()["items"]
    waste = next(s for s in group["signals"] if s["key"] == "waste")
    assert waste["value"] == 1.0


def test_fallback_without_primary_attempt_does_not_alias_primary_usage_record_id(client: TestClient) -> None:
    """R4: if `fallback` is present without `primary_attempt`, do not point `primary_usage_record_id` to fallback."""
    project = make_project(client)
    primary = _create_model(
        client,
        title="Shared Claude",
        identifier="shared-model",
        harness="claude",
        input_price="1.00",
        output_price="10.00",
    )
    fallback = _create_model(
        client,
        title="Shared Agy",
        identifier="shared-model",
        harness="agy",
        input_price="5.00",
        output_price="20.00",
    )
    agent = make_agent(
        client,
        project["id"],
        name="Dev",
        model_id=primary["id"],
        fallback_model_id=fallback["id"],
    )
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            status="success",
            usage=_usage_payload("shared-model", input_tokens=1_000_000, output_tokens=0),
            fallback={
                "status": "success",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
            },
        )

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["fallback"]["primary_usage_record_id"] is None
    assert run["fallback"]["primary_usage"] is None

    async def load_records(session: AsyncSession) -> list[UsageRecord]:
        return list(
            (
                await session.scalars(
                    select(UsageRecord)
                    .where(UsageRecord.agent_run_id == uuid.UUID(run["id"]))
                    .order_by(UsageRecord.attempt_index)
                )
            ).all()
        )

    records = run_db(load_records)
    assert len(records) == 1
    assert records[0].attempt_index == 2
    assert records[0].run_status == "success"
    assert records[0].cost_usd == Decimal("5.000000")


def test_fallback_disambiguates_same_identifier_by_harness_pricing(client: TestClient) -> None:
    """R5: both attempts share the same model identifier across harnesses with distinct prices."""
    project = make_project(client)
    primary = _create_model(
        client,
        title="Claude Shared",
        identifier="shared-pricing-model",
        harness="claude",
        input_price="1.00",
        output_price="10.00",
    )
    fallback = _create_model(
        client,
        title="Agy Shared",
        identifier="shared-pricing-model",
        harness="agy",
        input_price="5.00",
        output_price="20.00",
    )
    agent = make_agent(
        client,
        project["id"],
        name="Dev",
        model_id=primary["id"],
        fallback_model_id=fallback["id"],
    )
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            status="success",
            usage=_usage_payload("shared-pricing-model", input_tokens=1_000_000, output_tokens=0),
            fallback={
                "status": "success",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit",
                "usage": _usage_payload("shared-pricing-model", input_tokens=1_000_000, output_tokens=0),
            },
        )

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()

    async def load_records(session: AsyncSession) -> list[UsageRecord]:
        return list(
            (
                await session.scalars(
                    select(UsageRecord)
                    .where(UsageRecord.agent_run_id == uuid.UUID(run["id"]))
                    .order_by(UsageRecord.attempt_index)
                )
            ).all()
        )

    attempt1, attempt2 = run_db(load_records)
    assert (attempt1.attempt_index, attempt1.run_status) == (1, "failed")
    assert attempt1.cost_usd == Decimal("1.000000")
    assert (attempt2.attempt_index, attempt2.run_status) == (2, "success")
    assert attempt2.cost_usd == Decimal("5.000000")


def test_failed_fallback_records_both_attempts_as_failed_waste(client: TestClient) -> None:
    """R5: when the fallback also fails, both attempt 1 and attempt 2 are recorded failed and count as waste."""
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            status="failed",
            error="Modelo principal: rate limit\nModelo de fallback (Gemini 4 Neon): timeout",
            usage=_usage_payload(fallback["identifier"], input_tokens=600_000, output_tokens=0),
            fallback={
                "status": "failed",
                "model": fallback["identifier"],
                "title": fallback["title"],
                "harness": "agy",
                "error": "timeout",
            },
            primary_attempt={
                "model": primary["identifier"],
                "harness": "claude",
                "error": "rate limit",
                "reason_code": "quota_or_rate_limit",
                "usage": _usage_payload(primary["identifier"], input_tokens=400_000, output_tokens=0),
            },
        )

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["status"] == "failed"
    assert run["fallback"]["status"] == "failed"

    async def load_records(session: AsyncSession) -> list[UsageRecord]:
        return list(
            (
                await session.scalars(
                    select(UsageRecord)
                    .where(UsageRecord.agent_run_id == uuid.UUID(run["id"]))
                    .order_by(UsageRecord.attempt_index)
                )
            ).all()
        )

    records = run_db(load_records)
    assert [(r.attempt_index, r.run_status) for r in records] == [(1, "failed"), (2, "failed")]

    groups = client.get(f"/api/v1/projects/{project['id']}/agent-call-groups")
    assert groups.status_code == 200, groups.text
    [group] = groups.json()["items"]
    waste = next(s for s in group["signals"] if s["key"] == "waste")
    assert waste["value"] == 1.0


def test_primary_logs_caps_input_before_running_redaction_regexes(monkeypatch: Any) -> None:
    """R6: `_primary_logs` bounds oversized runner input before running redaction regexes."""
    from app.schemas.ws_messages import AgentRunFinished, FallbackReport, PrimaryAttemptReport
    from app.services import fallback_errors
    from app.services.orchestrator import _primary_logs

    seen_lengths: list[int] = []
    real_redact = fallback_errors.redact_text

    def spy_redact(text: str, *args: Any, **kwargs: Any) -> str:
        seen_lengths.append(len(text.encode("utf-8")))
        return real_redact(text, *args, **kwargs)

    monkeypatch.setattr(fallback_errors, "redact_text", spy_redact)
    huge_logs = ("A" * (MAX_FALLBACK_PRIMARY_LOG_BYTES * 4)) + "\nsk-ant-api03-tailsecret1234567890\nEND_MARK\n"
    msg = AgentRunFinished(
        type="AGENT_RUN_FINISHED",
        job_id=uuid.uuid4(),
        step_index=0,
        status="success",
        output="ok",
        fallback=FallbackReport(status="success", model="fallback-m", harness="agy"),
        primary_attempt=PrimaryAttemptReport(
            model="primary-m",
            harness="claude",
            error="rate limit",
            reason_code="quota_or_rate_limit",
            logs=huge_logs,
            logs_truncated=False,
        ),
    )

    logs, truncated = _primary_logs(msg)
    assert truncated is True
    assert logs is not None
    assert len(logs.encode("utf-8")) <= MAX_FALLBACK_PRIMARY_LOG_BYTES
    assert "END_MARK" in logs
    assert "sk-ant-api03-tailsecret1234567890" not in logs
    assert len(seen_lengths) == 1
    assert seen_lengths[0] <= MAX_FALLBACK_PRIMARY_LOG_BYTES + 16 * 1024
