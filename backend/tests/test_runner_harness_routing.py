"""Multi-CLI harness capability registration, routing, fail-fast, and clone selection (feature 035, T036/T047)."""

import uuid
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.api.websocket import RUNNER_OUTDATED_DETAIL, WS_RUNNER_OUTDATED
from app.core.harnesses import missing_harness_error
from app.models import ModelHarness, Runner
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION
from app.services import runners as runner_service
from tests.conftest import (
    simulate_protocol,
    issue_token,
    make_agent,
    make_idea,
    make_project,
    repo_slug,
    run_db,
    set_column_pipelines,
    sync_runner,
)
from tests.test_clone_confirmation_api import pending
from tests.test_epic_execution import dispatches as epic_dispatches
from tests.test_epic_execution import finish as finish_epic
from tests.test_epic_execution import refine_and_approve
from tests.test_waiting_clone import next_of


def _make_codex_model(client: TestClient, *, title: str = "GPT Codex", identifier: str = "gpt-codex") -> str:
    response = client.post(
        "/api/v1/models",
        json={"title": title, "identifier": identifier, "harness": "codex"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _make_agy_model(client: TestClient, *, title: str = "Gemini 4 Neon", identifier: str = "gemini-4-neon") -> str:
    response = client.post(
        "/api/v1/models",
        json={"title": title, "identifier": identifier, "harness": "agy"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _register(
    ws: Any,
    token: str,
    *,
    name: str = "laptop",
    repos: list[str] | None = None,
    harnesses: list[str] | None = None,
    protocol_version: int = RUNNER_PROTOCOL_VERSION,
    sync: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": "RUNNER_REGISTER",
        "token": token,
        "runner_name": name,
        "version": "0.10.0",
        "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
        "repos": repos or [],
        "protocol_version": max(protocol_version, MIN_RUNNER_PROTOCOL_VERSION),
    }
    if harnesses is not None:
        payload["harnesses"] = harnesses
    ws.send_json(payload)
    reply: dict[str, Any] = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    if protocol_version < MIN_RUNNER_PROTOCOL_VERSION:
        simulate_protocol(reply["runner_id"], protocol_version)  # older runners are refused at the socket
    if sync:
        for _ in payload["repos"]:
            msg = ws.receive_json()
            assert msg["type"] == "WORKTREE_SYNC", msg
    return reply


def _runners_me(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/v1/runners/me")
    assert response.status_code == 200, response.text
    return list(response.json()["runners"])


def _card(client: TestClient, project_id: str, title: str = "Fix login") -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    return dict(response.json())


def _move(client: TestClient, card: dict[str, Any], column: str = "doing") -> dict[str, Any]:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text
    return dict(response.json())


def _dispatches(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m for m in messages if m["type"] == "JOB_DISPATCH"]


# ---------- T036: protocol negotiation, registration & rescan ----------


def test_v10_registration_persists_cli_harnesses_and_rescan_updates_and_drains_queue(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyDev", model_id=agy_model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})

    # Queue an agy card while no runner is online.
    card = _card(client, project["id"])
    assert _move(client, card)["status"] == "queued"

    token = issue_token(client)["token"]
    with (
        client.websocket_connect("/ws/clients") as browser,
        client.websocket_connect("/ws/runners") as ws,
    ):
        browser.receive_json()  # initial RUNNER_STATUS
        reg = _register(
            ws,
            token,
            name="macbook",
            repos=[slug],
            harnesses=["agy", "claude", "litellm", "unknown-cli"],
        )
        # On connect, the runner already has agy+claude and the clone -> queued card dispatches immediately.
        dispatches = _dispatches(sync_runner(ws))
        assert len(dispatches) == 1
        assert dispatches[0]["task_id"] == card["id"]
        assert dispatches[0]["steps"][0]["harness"] == "agy"

        # Non-CLI harnesses ("litellm") and unknown strings were filtered out.
        [runner_read] = _runners_me(client)
        assert runner_read["id"] == reg["runner_id"]
        assert runner_read["online"] is True
        assert runner_read["harnesses"] == ["agy", "claude"]

        # Rescan reports agy gone -> GET /runners/me updates, browser gets RUNNER_STATUS,
        # and a new agy card fails fast instead of dispatching.
        assert client.post(f"/api/v1/projects/{project['id']}/clones/{reg['runner_id']}/rescan").status_code == 202
        assert sync_runner(ws) == [
            {
                "type": "RUNNER_RESCAN",
                "projects": [],
                "repositories": [
                    {
                        "project_id": project["id"],
                        "repository_id": project["repositories"][0]["id"],
                        "repo_url": project["repo_url"],
                    }
                ],
            }
        ]
        ws.send_json({"type": "RUNNER_REPOS", "repos": [slug], "harnesses": ["claude"]})
        sync_runner(ws)
        status_event = next_of(browser, "RUNNER_STATUS")
        assert status_event["online"] is True
        assert _runners_me(client)[0]["harnesses"] == ["claude"]

        second = _card(client, project["id"], "Second")
        failed = _move(client, second)
        assert failed["status"] == "failed"
        assert failed["last_error"] == missing_harness_error(["agy"])

        # Re-installing agy + rescanning updates harnesses, notifies browser, and drains a queued card.
        third = _card(client, project["id"], "Third")
        # Disconnect? No: put third in queue while offline, or test rescan after installing agy:
        # Let's rescan with agy=[] -> no, set to empty first so a queued card can wait?
        # Wait: when a card is queued offline, and runner connects with only claude, drain_queue fails fast.
        # Here let's verify rescan restoring agy updates GET /runners/me and notifies browser!
        assert client.post(f"/api/v1/projects/{project['id']}/clones/{reg['runner_id']}/rescan").status_code == 202
        assert sync_runner(ws) == [
            {
                "type": "RUNNER_RESCAN",
                "projects": [],
                "repositories": [
                    {
                        "project_id": project["id"],
                        "repository_id": project["repositories"][0]["id"],
                        "repo_url": project["repo_url"],
                    }
                ],
            }
        ]
        ws.send_json({"type": "RUNNER_REPOS", "repos": [slug], "harnesses": ["agy", "claude"]})
        sync_runner(ws)
        assert next_of(browser, "RUNNER_STATUS")["online"] is True
        assert _runners_me(client)[0]["harnesses"] == ["agy", "claude"]

        # Move third now that agy is back.
        assert _move(client, third)["status"] == "running"
        assert _dispatches(sync_runner(ws))[0]["task_id"] == third["id"]

    # When offline, GET /runners/me still reads stored harnesses from system_info.
    [offline_read] = _runners_me(client)
    assert offline_read["online"] is False
    assert offline_read["harnesses"] == ["agy", "claude"]


def test_rescan_adding_harness_drains_queued_card_via_periodic_or_rescan_repos(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyDev", model_id=agy_model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})

    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        reg = _register(ws, token, name="macbook", repos=[], harnesses=["claude"])
        # Empty harnesses after rescan -> card stays failed if moved now, so test queue drain on rescan
        # by registering with empty repos (wait: no clone -> fails fast if harness missing).
        # Instead, queue a claude-only card? No, put an agy card in queued directly while no runner is online,
        # OR have a draining runner online? Better: connect with harnesses=[] while card is queued via DB or
        # test a claude card vs agy card:
        assert _runners_me(client)[0]["harnesses"] == ["claude"]
        # Periodic RUNNER_REPOS without `harnesses` preserves stored harnesses.
        ws.send_json({"type": "RUNNER_REPOS", "repos": [slug]})
        sync_runner(ws)
        assert _runners_me(client)[0]["harnesses"] == ["claude"]

        # Explicitly reporting `harnesses: []` clears stored harnesses (not treated as legacy `["claude"]`).
        ws.send_json({"type": "RUNNER_REPOS", "repos": [slug], "harnesses": []})
        sync_runner(ws)
        assert _runners_me(client)[0]["harnesses"] == []

        # Queue a card manually in DB as `queued` (simulating a card queued before any runner connected)
        # and verify rescan adding `["agy"]` drains it immediately!
        card = _card(client, project["id"], "QueuedAgy")
        from app.models import CardStatus, TaskCard
        from tests.conftest import get_user

        user_id = get_user().id

        async def set_queued(session: AsyncSession) -> None:
            row = await session.get(TaskCard, uuid.UUID(card["id"]))
            assert row is not None
            row.column = "doing"
            row.status = CardStatus.QUEUED
            row.requested_by_id = user_id
            await session.commit()

        run_db(set_queued)
        assert client.post(f"/api/v1/projects/{project['id']}/clones/{reg['runner_id']}/rescan").status_code == 202
        assert sync_runner(ws) == [
            {
                "type": "RUNNER_RESCAN",
                "projects": [],
                "repositories": [
                    {
                        "project_id": project["id"],
                        "repository_id": project["repositories"][0]["id"],
                        "repo_url": project["repo_url"],
                    }
                ],
            }
        ]
        ws.send_json({"type": "RUNNER_REPOS", "repos": [slug], "harnesses": ["agy"]})
        dispatched = _dispatches(sync_runner(ws))
        assert [d["task_id"] for d in dispatched] == [card["id"]]
        assert _runners_me(client)[0]["harnesses"] == ["agy"]


def test_stored_harnesses_distinguishes_legacy_rows_from_explicit_empty(client: TestClient) -> None:
    from tests.conftest import get_user

    owner_id = get_user().id
    token_legacy = issue_token(client, name="legacy-runner")
    token_empty = issue_token(client, name="empty-runner")

    async def seed(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
        legacy = Runner(
            owner_id=owner_id,
            token_id=uuid.UUID(token_legacy["id"]),
            name="legacy",
            system_info={"os": "linux"},
            online=False,
        )
        empty = Runner(
            owner_id=owner_id,
            token_id=uuid.UUID(token_empty["id"]),
            name="empty",
            system_info={"os": "linux", "harnesses": []},
            online=False,
        )
        session.add_all([legacy, empty])
        await session.commit()
        return legacy.id, empty.id

    legacy_id, empty_id = run_db(seed)
    by_id = {uuid.UUID(r["id"]): r for r in _runners_me(client)}
    assert by_id[legacy_id]["harnesses"] == [ModelHarness.CLAUDE.value]
    assert by_id[empty_id]["harnesses"] == []


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_runner_rejects_v7_v8_and_omitted_harnesses_default_to_claude(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyDev", model_id=agy_model_id)
    claude_agent = make_agent(client, project["id"], name="ClaudeDev")

    for old_version in (7, 8):
        token = issue_token(client, name=f"old-{old_version}")["token"]
        with client.websocket_connect("/ws/runners") as ws:
            ws.send_json({"type": "RUNNER_REGISTER", "token": token, "runner_name": "old", "protocol_version": old_version})
            assert ws.receive_json() == {"type": "ERROR", "detail": RUNNER_OUTDATED_DETAIL}
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == WS_RUNNER_OUTDATED == 4426

    token_v14 = issue_token(client, name="v14-runner")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        # An omitted `harnesses` field defaults to ["claude"] (normalize_harnesses), whatever the protocol.
        _register(ws, token_v14, name="v14-box", repos=[slug], harnesses=None, protocol_version=14)
        assert _runners_me(client)[0]["harnesses"] == ["claude"]

        # Agy card fails fast without disconnecting the v9 runner.
        set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})
        agy_card = _card(client, project["id"], "Needs agy")
        failed = _move(client, agy_card)
        assert failed["status"] == "failed"
        assert failed["last_error"] == missing_harness_error(["agy"])
        assert sync_runner(ws) == []
        assert _runners_me(client)[0]["online"] is True

        # Claude card runs cleanly on the same v9 session.
        set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": claude_agent["id"]}], False)})
        claude_card = _card(client, project["id"], "Needs claude")
        assert _move(client, claude_card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(ws))
        assert dispatch["task_id"] == claude_card["id"]
        assert dispatch["steps"][0]["harness"] == "claude"


# ---------- T047: mixed-harness routing, fail-fast, clone filtering, Agent.command ----------


def test_mixed_harness_chain_routes_only_to_machine_supporting_both(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyStep", model_id=agy_model_id)
    claude_agent = make_agent(client, project["id"], name="ClaudeStep")
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": agy_agent["id"]}, {"agent_id": claude_agent["id"], "chain_previous": True}], False)},
    )

    token_a = issue_token(client, name="claude-only")["token"]
    token_b = issue_token(client, name="both")["token"]
    with (
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        _register(ws_a, token_a, name="alpha-claude", repos=[slug], harnesses=["claude"])
        _register(ws_b, token_b, name="beta-both", repos=[slug], harnesses=["agy", "claude"])

        card = _card(client, project["id"], "Mixed chain")
        assert _move(client, card)["status"] == "running"
        assert _dispatches(sync_runner(ws_a)) == []
        [dispatch] = _dispatches(sync_runner(ws_b))
        assert dispatch["task_id"] == card["id"]
        assert [s["harness"] for s in dispatch["steps"]] == ["agy", "claude"]


def test_mixed_harness_chain_fails_fast_when_harnesses_are_split_across_machines(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyStep", model_id=agy_model_id)
    claude_agent = make_agent(client, project["id"], name="ClaudeStep")
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": agy_agent["id"]}, {"agent_id": claude_agent["id"], "chain_previous": True}], False)},
    )

    token_a = issue_token(client, name="only-claude")["token"]
    token_b = issue_token(client, name="only-agy")["token"]
    with (
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        _register(ws_a, token_a, name="alpha", repos=[slug], harnesses=["claude"])
        _register(ws_b, token_b, name="beta", repos=[slug], harnesses=["agy"])

        card = _card(client, project["id"], "Split machines")
        failed = _move(client, card)
        assert failed["status"] == "failed"
        assert failed["last_error"] == missing_harness_error(combined=["agy", "claude"])
        assert "Antigravity e Claude" in failed["last_error"]
        assert _dispatches(sync_runner(ws_a)) == []
        assert _dispatches(sync_runner(ws_b)) == []


def test_fail_fast_for_epic_generate_cards_and_discover_when_harness_missing(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_gen = make_agent(client, project["id"], name="AgyGenerator", model_id=agy_model_id)
    agy_discover = make_agent(client, project["id"], name="AgyDiscover", model_id=agy_model_id)

    token = issue_token(client, name="claude-only")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, name="laptop", repos=[slug], harnesses=["claude"])

        # 1) Epic: `prepare` runs normally (no CLI harness needed), then `generate_cards` fails fast on agy.
        pipeline_resp = client.put(
            f"/api/v1/projects/{project['id']}/pipeline",
            json={"card_generation": [{"agent_id": agy_gen["id"], "chain_previous": False}]},
        )
        assert pipeline_resp.status_code == 200, pipeline_resp.text
        epic, _, prepare = refine_and_approve(client, project, ws)
        assert finish_epic(ws, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open") == []
        failed_epic = client.get(f"/api/v1/projects/{project['id']}/epics/{epic['id']}").json()
        assert failed_epic["status"] == "prepare_failed"
        assert failed_epic["prepare_error"] == missing_harness_error(["agy"])

        # 2) Discover: switching the discover step to an agy agent fails the turn immediately.
        pipeline_disc = client.put(
            f"/api/v1/projects/{project['id']}/pipeline",
            json={"discover": [{"agent_id": agy_discover["id"], "chain_previous": False}]},
        )
        assert pipeline_disc.status_code == 200, pipeline_disc.text
        idea = make_idea(client, project["id"], "Ideia com agy")
        assert idea["active_turn"] is None
        error_msg = next(m for m in idea["messages"] if m["kind"] == "error")
        assert error_msg["author"] == "system"
        assert error_msg["body"] == missing_harness_error(["agy"])
        assert sync_runner(ws) == []


def test_clone_confirmation_excludes_machines_lacking_required_harness(client: TestClient) -> None:
    project = make_project(client)
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyStep", model_id=agy_model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})

    token_a = issue_token(client, name="claude-no-clone")["token"]
    token_b = issue_token(client, name="agy-no-clone")["token"]
    with (
        client.websocket_connect("/ws/clients") as browser,
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        browser.receive_json()  # initial RUNNER_STATUS
        _register(ws_a, token_a, name="alpha-claude", repos=[], harnesses=["claude"], sync=False)
        reg_b = _register(ws_b, token_b, name="beta-agy", repos=[], harnesses=["agy", "claude"], sync=False)

        card = _card(client, project["id"], "Needs clone on agy machine")
        moved = _move(client, card)
        assert moved["status"] == "waiting_clone"

        event = next_of(browser, "CLONE_REQUEST_STATE")
        assert event["status"] == "awaiting_confirmation"
        confirmation = event["confirmation"]
        assert confirmation is not None
        assert confirmation["runner_id"] == reg_b["runner_id"]
        assert [m["runner_name"] for m in confirmation["machines"]] == ["beta-agy"]

        # Reload endpoint GET /clone-requests/pending also shows only compatible machine(s).
        reloaded = pending(client, project)
        assert reloaded is not None
        assert reloaded["runner_id"] == reg_b["runner_id"]
        assert [m["runner_name"] for m in reloaded["machines"]] == ["beta-agy"]


def test_no_clone_with_only_incompatible_machine_fails_fast_instead_of_waiting_clone(client: TestClient) -> None:
    project = make_project(client)
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyStep", model_id=agy_model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})

    token = issue_token(client, name="claude-no-clone")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, name="alpha-claude", repos=[], harnesses=["claude"], sync=False)
        card = _card(client, project["id"], "Cannot wait clone")
        failed = _move(client, card)
        assert failed["status"] == "failed"
        assert failed["last_error"] == missing_harness_error(["agy"])
        assert pending(client, project) is None


def test_discover_waiting_clone_excludes_incompatible_machines(client: TestClient) -> None:
    project = make_project(client)
    agy_model_id = _make_agy_model(client)
    agy_discover = make_agent(client, project["id"], name="AgyDiscover", model_id=agy_model_id)
    assert (
        client.put(
            f"/api/v1/projects/{project['id']}/pipeline",
            json={"discover": [{"agent_id": agy_discover["id"], "chain_previous": False}]},
        ).status_code
        == 200
    )

    token_a = issue_token(client, name="claude-no-clone")["token"]
    token_b = issue_token(client, name="agy-no-clone")["token"]
    with (
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        _register(ws_a, token_a, name="alpha-claude", repos=[], harnesses=["claude"], sync=False)
        reg_b = _register(ws_b, token_b, name="beta-agy", repos=[], harnesses=["agy", "claude"], sync=False)

        idea = make_idea(client, project["id"], "Ideia esperando clone agy")
        assert idea["active_turn"]["status"] == "waiting_clone"
        reloaded = pending(client, project)
        assert reloaded is not None
        assert reloaded["runner_id"] == reg_b["runner_id"]
        assert [m["runner_name"] for m in reloaded["machines"]] == ["beta-agy"]


def test_agent_with_explicit_command_and_agy_model_runs_on_claude_only_runner(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    cmd_agent = make_agent(
        client,
        project["id"],
        name="CustomCmd",
        model_id=agy_model_id,
        command="echo custom-command",
    )
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": cmd_agent["id"]}], False)})

    token = issue_token(client, name="claude-only")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, name="laptop", repos=[slug], harnesses=["claude"])
        card = _card(client, project["id"], "Custom cmd")
        moved = _move(client, card)
        assert moved["status"] == "running"
        [dispatch] = _dispatches(sync_runner(ws))
        assert dispatch["task_id"] == card["id"]
        assert dispatch["steps"][0]["command"] == "echo custom-command"
        assert dispatch["steps"][0]["harness"] == "agy"


def test_play_fails_fast_and_clears_the_mark_when_its_harness_is_missing(client: TestClient) -> None:
    from tests.conftest import set_card

    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    agy_model_id = _make_agy_model(client)
    agy_agent = make_agent(client, project["id"], name="AgyDev", model_id=agy_model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agy_agent["id"]}], False)})
    card = _card(client, project["id"])
    set_card(card["id"], column="doing", status="failed")
    token = issue_token(client, name="claude-only")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, name="macbook", repos=[slug], harnesses=None, protocol_version=14)
        response = client.post(
            f"/api/v1/cards/{card['id']}/steps/0/run", json={"agent_id": agy_agent["id"]}
        )
        assert response.status_code == 200, response.text
        assert sync_runner(ws) == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed" and stored["last_error"] == missing_harness_error(["agy"])
    chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] is None


# ---------- epic f80aaa16, D2: fallback harness and pre-v17 runners ----------

ELIGIBLE_ERROR = "Agent 'Dev' reported an error: API Error: 529 overloaded_error"


def _agent_with_agy_fallback(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    agent = make_agent(client, project["id"], name="Dev", fallback_model_id=_make_agy_model(client))
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    return agent


def _fail_step(ws: Any, card: dict[str, Any], dispatch: dict[str, Any], error: str, **extra: Any) -> None:
    ws.send_json(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": 0,
            "status": "failed",
            "error": error,
            **extra,
        }
    )
    ws.send_json(
        {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "failed", "error": error}
    )
    sync_runner(ws)


def test_fallback_harness_is_not_required_to_start_the_card(client: TestClient) -> None:
    """RF-09: a claude-only machine runs a card whose agent falls back to agy; the fallback still travels."""
    project = make_project(client)
    _agent_with_agy_fallback(client, project)
    token = issue_token(client, name="claude-only")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"])
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(ws))

    [step] = dispatch["steps"]
    assert step["harness"] == "claude"
    assert step["fallback"] == {
        "model": "gemini-4-neon",
        "title": "Gemini 4 Neon",
        "harness": "agy",
        "effort": None,
        "profile_unavailable": False,
    }


@pytest.mark.parametrize("protocol_version", [14, 15])
@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_pre_v17_runner_starts_the_card_and_reports_outdated_only_on_eligible_failure(
    client: TestClient, protocol_version: int
) -> None:
    project = make_project(client)
    _agent_with_agy_fallback(client, project)
    token = issue_token(client, name="old")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=protocol_version)
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(ws))
        _fail_step(ws, card, dispatch, ELIGIBLE_ERROR)

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed"
    assert stored["last_error"].startswith(f"Modelo principal: {ELIGIBLE_ERROR}\nModelo de fallback (Gemini 4 Neon): ")
    assert "Runner desta máquina está desatualizado" in stored["last_error"]
    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["error"] == stored["last_error"]
    assert run["outcome_reason"] == stored["last_error"]
    assert run["agent_snapshot"]["fallback"]["model"] == "gemini-4-neon"

    async def info(session: AsyncSession) -> Any:
        from app.models import AgentRun

        return (await session.scalars(select(AgentRun.fallback_info))).one()

    fallback_info = run_db(info)
    assert fallback_info["status"] == "outdated_runner"
    assert fallback_info["reason_code"] == "provider_or_model_unavailable"
    assert fallback_info["harness"] == "agy"


@pytest.mark.parametrize(
    ("error", "extra"),
    [
        ("Agent 'Dev' exited with code 1", {}),
        ("blocked by failing tests: HTTP 429", {"outcome": "error", "outcome_reason": "blocked by failing tests: HTTP 429"}),
        (
            "Agent 'Dev' was denied 1 action(s); rate limit",
            {"warnings": [{"code": "permission_denied", "detail": "Write a.py"}]},
        ),
    ],
)
@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_pre_v17_runner_non_eligible_failure_keeps_the_primary_error(
    client: TestClient, error: str, extra: dict[str, Any]
) -> None:
    project = make_project(client)
    _agent_with_agy_fallback(client, project)
    token = issue_token(client, name="old")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=15)
        card = _card(client, project["id"])
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(ws))
        _fail_step(ws, card, dispatch, error, **extra)

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["status"], stored["last_error"]) == ("failed", error)
    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert run["error"] == error


def test_v16_runner_failure_is_never_marked_outdated_and_its_fallback_report_is_kept(client: TestClient) -> None:
    project = make_project(client)
    _agent_with_agy_fallback(client, project)
    token = issue_token(client, name="new")["token"]
    double = "Modelo principal: rate limit\nModelo de fallback (Gemini 4 Neon): Agent 'Dev' exited with code 1"
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        card = _card(client, project["id"])
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(ws))
        _fail_step(
            ws,
            card,
            dispatch,
            double,
            fallback={"status": "failed", "model": "gemini-4-neon", "harness": "agy", "error": "exit 1"},
            primary_attempt={"model": None, "harness": "claude", "error": "rate limit", "reason_code": "quota_or_rate_limit"},
        )

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["status"], stored["last_error"]) == ("failed", double)

    async def info(session: AsyncSession) -> Any:
        from app.models import AgentRun

        return (await session.scalars(select(AgentRun.fallback_info))).one()

    fallback_info = run_db(info)
    assert fallback_info["status"] == "failed"
    assert fallback_info["reason_code"] == "quota_or_rate_limit"
    assert fallback_info["primary_error"] == "rate limit"
    # A retry starts again from the primary model: the fallback is only a spec in the new dispatch (RF-15).
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        [retry] = _dispatches(sync_runner(ws))
    assert retry["steps"][0]["harness"] == "claude" and retry["steps"][0]["fallback"]["harness"] == "agy"


@pytest.mark.parametrize(("protocol_version", "expected"), [(14, False), (15, False), (16, False), (17, True)])
def test_supports_fallback_starts_at_protocol_17(protocol_version: int, expected: bool) -> None:
    from app.services.connection_manager import RunnerConnection

    conn = RunnerConnection(
        socket=cast(Any, object()),  # never used by the property
        runner_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        token_id=uuid.uuid4(),
        name="m",
        protocol_version=protocol_version,
    )
    assert conn.supports_fallback is expected


# ---------- Codex routing: absent x outdated Runner (epic 0a700664, D7, D12) ----------

CODEX_ABSENT = (
    "Nenhum Runner online tem o Codex instalado. Instale o Codex na máquina e clique em 'Verificar agora'."
)
CODEX_OUTDATED = (
    "O Runner da sua máquina é de uma versão que ainda não reconhece o Codex. Atualize o Runner e reconecte."
)


def _codex_chain(client: TestClient, project: dict[str, Any], *, with_claude: bool) -> None:
    codex_agent = make_agent(client, project["id"], name="CodexStep", model_id=_make_codex_model(client))
    steps: list[dict[str, Any]] = [{"agent_id": codex_agent["id"]}]
    if with_claude:
        claude_agent = make_agent(client, project["id"], name="ClaudeStep")
        steps.insert(0, {"agent_id": claude_agent["id"]})
        steps[1]["chain_previous"] = True
    set_column_pipelines(client, project["id"], {"doing": (steps, False)})


def test_messages_are_distinct_and_use_the_tool_name() -> None:
    assert missing_harness_error(absent=["codex"]) == CODEX_ABSENT
    assert missing_harness_error(outdated=["codex"]) == CODEX_OUTDATED
    assert CODEX_ABSENT != CODEX_OUTDATED


def test_v22_runner_with_claude_codex_chain_fails_fast_as_outdated(client: TestClient) -> None:
    project = make_project(client)
    _codex_chain(client, project, with_claude=True)
    token = issue_token(client, name="v22")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=22)
        failed = _move(client, _card(client, project["id"]))
        assert failed["status"] == "failed"
        assert failed["last_error"] == CODEX_OUTDATED
        assert _dispatches(sync_runner(ws)) == []


def test_v23_runner_without_codex_fails_fast_as_absent(client: TestClient) -> None:
    project = make_project(client)
    _codex_chain(client, project, with_claude=True)
    token = issue_token(client, name="v23")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude"], protocol_version=23)
        failed = _move(client, _card(client, project["id"]))
        assert failed["status"] == "failed"
        assert failed["last_error"] == CODEX_ABSENT
        assert _dispatches(sync_runner(ws)) == []


def test_claude_codex_chain_goes_only_to_the_machine_with_both(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    _codex_chain(client, project, with_claude=True)
    token_a = issue_token(client, name="claude-only")["token"]
    token_b = issue_token(client, name="both")["token"]
    with (
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        _register(ws_a, token_a, name="alpha", repos=[slug], harnesses=["claude"])
        _register(ws_b, token_b, name="beta", repos=[slug], harnesses=["claude", "codex"])
        card = _card(client, project["id"], "Claude then Codex")
        assert _move(client, card)["status"] == "running"
        assert _dispatches(sync_runner(ws_a)) == []
        [dispatch] = _dispatches(sync_runner(ws_b))
        assert [s["harness"] for s in dispatch["steps"]] == ["claude", "codex"]


def test_claude_codex_chain_split_across_machines_lists_every_tool(client: TestClient) -> None:
    project = make_project(client)
    slug = repo_slug(project["repo_url"])
    _codex_chain(client, project, with_claude=True)
    token_a = issue_token(client, name="claude-only")["token"]
    token_b = issue_token(client, name="codex-only")["token"]
    with (
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        _register(ws_a, token_a, name="alpha", repos=[slug], harnesses=["claude"])
        _register(ws_b, token_b, name="beta", repos=[slug], harnesses=["codex"])
        failed = _move(client, _card(client, project["id"]))
        assert failed["status"] == "failed"
        assert failed["last_error"] == missing_harness_error(combined=["claude", "codex"])
        assert "Claude e Codex" in failed["last_error"]
        assert _dispatches(sync_runner(ws_a)) == _dispatches(sync_runner(ws_b)) == []


@pytest.mark.parametrize("harness", ["claude", "agy"])
def test_v22_runner_keeps_running_claude_and_antigravity(client: TestClient, harness: str) -> None:
    project = make_project(client)
    model_id = _make_agy_model(client) if harness == "agy" else None
    agent = make_agent(client, project["id"], name="Step", model_id=model_id)
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    token = issue_token(client, name="v22")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        reply = _register(
            ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"], protocol_version=22
        )
        assert reply["type"] == "RUNNER_REGISTERED"
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(ws))
        assert dispatch["steps"][0]["harness"] == harness


def test_clone_confirmation_offers_only_machines_able_to_run_codex(client: TestClient) -> None:
    project = make_project(client)
    _codex_chain(client, project, with_claude=False)
    token_a = issue_token(client, name="v22-no-clone")["token"]
    token_b = issue_token(client, name="v23-codex-no-clone")["token"]
    with (
        client.websocket_connect("/ws/clients") as browser,
        client.websocket_connect("/ws/runners") as ws_a,
        client.websocket_connect("/ws/runners") as ws_b,
    ):
        browser.receive_json()
        _register(ws_a, token_a, name="alpha-v22", repos=[], harnesses=["claude"], protocol_version=22, sync=False)
        reg_b = _register(ws_b, token_b, name="beta-codex", repos=[], harnesses=["claude", "codex"], sync=False)
        assert _move(client, _card(client, project["id"]))["status"] == "waiting_clone"
        confirmation = next_of(browser, "CLONE_REQUEST_STATE")["confirmation"]
        assert confirmation["runner_id"] == reg_b["runner_id"]
        assert [m["runner_name"] for m in confirmation["machines"]] == ["beta-codex"]


def test_no_clone_with_only_v22_machine_fails_fast_as_outdated_for_codex(client: TestClient) -> None:
    project = make_project(client)
    _codex_chain(client, project, with_claude=False)
    token = issue_token(client, name="v22-no-clone")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, name="alpha-v22", repos=[], harnesses=["claude"], protocol_version=22, sync=False)
        failed = _move(client, _card(client, project["id"]))
        assert failed["status"] == "failed"
        assert failed["last_error"] == CODEX_OUTDATED
        assert pending(client, project) is None


# ---------- RunnerRead.unsupported_harnesses (D16) ----------


def test_v22_machine_is_flagged_only_while_the_catalog_has_a_codex_model(client: TestClient) -> None:
    token = issue_token(client, name="v22")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, harnesses=["claude"], protocol_version=22)
        assert _runners_me(client)[0]["unsupported_harnesses"] == []  # no Codex model registered yet

        model_id = _make_codex_model(client)
        assert _runners_me(client)[0]["unsupported_harnesses"] == ["codex"]

        assert client.delete(f"/api/v1/models/{model_id}").status_code == 204
        assert _runners_me(client)[0]["unsupported_harnesses"] == []


def test_v23_and_offline_machines_are_not_flagged(client: TestClient) -> None:
    _make_codex_model(client)
    token = issue_token(client, name="v23")["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, harnesses=["claude"], protocol_version=23)
        assert _runners_me(client)[0]["unsupported_harnesses"] == []
        simulate_protocol(_runners_me(client)[0]["id"], 22)
        assert _runners_me(client)[0]["unsupported_harnesses"] == ["codex"]
    [offline] = _runners_me(client)
    assert offline["online"] is False
    assert offline["unsupported_harnesses"] == []
