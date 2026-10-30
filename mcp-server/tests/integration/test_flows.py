"""Acceptance scenarios of US1–US4 through an MCP session against the real backend app."""

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.core.database import db
from app.models import AgentRun, AgentRunStatus, CardStatus, PipelineScope, TaskCard
from app.services.connection_manager import RunnerConnection, manager

from agentic_mcp.client import ToolError
from tests.contract.test_tools import READ_TOOLS
from tests.integration.conftest import Env, ToolFailed

pytestmark = pytest.mark.anyio

MISSING = "00000000-0000-4000-8000-000000000000"


# ---------- US1: read ----------


async def test_us1_lists_the_operations(env: Env) -> None:
    names = {tool.name for tool in (await env.read.client.list_tools()).tools}
    assert READ_TOOLS <= names


async def test_us1_reads_projects_and_deliveries_like_the_ui(env: Env) -> None:
    project = await env.project()
    active = await env.delivery(project["id"], "Active one")
    archived = await env.delivery(project["id"], "Archived one")
    response = await env.rest.post(
        f"/api/v1/projects/{project['id']}/deliveries/{archived['id']}/archive", json={"reason": "Done elsewhere"}
    )
    assert response.status_code == 200, response.text

    projects = await env.read.call("list_projects")
    assert [p["id"] for p in projects["items"]] == [project["id"]]
    assert "runner_token" not in projects["items"][0]
    detail = await env.read.call("get_project", project_id=project["id"])
    assert detail["name"] == "Demo"
    # The runner token (and its prefix) never leave the MCP server (FR-013).
    assert "runner_token" not in detail and "runner_token_prefix" not in detail
    assert project["runner_token"] not in str(detail)

    page = await env.read.call("list_deliveries", project_id=project["id"])
    assert [d["id"] for d in page["items"]] == [active["id"]]
    page = await env.read.call("list_deliveries", project_id=project["id"], archived=True)
    assert [d["id"] for d in page["items"]] == [archived["id"]]

    delivery = await env.read.call("get_delivery", project_id=project["id"], delivery_id=active["id"])
    assert delivery["phase"] == "discovery"
    report = await env.read.call("get_delivery_report", project_id=project["id"], delivery_id=archived["id"])
    assert report

    phases = await env.read.call("get_phases", project_id=project["id"])
    assert [p["key"] for p in phases["phases"]][-2:] == ["task_breakdown", "execution"]
    pipeline = await env.read.call("get_pipeline", project_id=project["id"])
    assert "columns" in pipeline
    assert (await env.read.call("get_global_settings"))["instance_name"]
    me = await env.read.call("get_current_user")
    assert (me["username"], me["auth_method"], me["token_scope"]) == ("admin", "token", "read")


async def test_us1_card_runs_are_chronological(env: Env) -> None:
    project = await env.project()
    delivery = await env.delivery(project["id"])
    response = await env.rest.post(f"/api/v1/deliveries/{delivery['id']}/cards", json={"title": "Login"})
    card = response.json()
    start = datetime.now(UTC) - timedelta(hours=1)
    async with db.session() as session:
        for minutes, (agent, output, warnings) in enumerate(
            [("Dev", "implemented", []), ("QA", "tested", [{"code": "write_attempt", "detail": "x"}]), ("Dev", "fixed", [])]
        ):
            session.add(
                AgentRun(
                    project_id=uuid.UUID(project["id"]),
                    job_id=uuid.uuid4(),
                    card_id=uuid.UUID(card["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    step_index=0,
                    agent_snapshot={"name": agent},
                    output=output,
                    warnings=warnings,
                    status=AgentRunStatus.SUCCESS,
                    created_at=start + timedelta(minutes=minutes),
                    started_at=start + timedelta(minutes=minutes),
                )
            )
        await session.commit()

    runs = await env.read.call("list_card_runs", card_id=card["id"])
    assert [(r["agent"], r["status"], r["response"]) for r in runs["items"]] == [
        ("Dev", "success", "implemented"),
        ("QA", "success", "tested"),
        ("Dev", "success", "fixed"),
    ]
    assert runs["items"][1]["warnings"] == [{"code": "write_attempt", "detail": "x"}]

    board = await env.read.call("get_kanban_board", project_id=project["id"])
    assert [c["id"] for c in board["items"]] == [card["id"]]
    cards = await env.read.call("list_delivery_cards", delivery_id=delivery["id"])
    assert [c["id"] for c in cards["items"]] == [card["id"]]
    assert (await env.read.call("get_card", card_id=card["id"]))["title"] == "Login"
    logs = await env.read.call("get_card_logs", card_id=card["id"])
    assert logs["items"] == [] and logs["older_available"] is False


async def test_us1_unknown_project_is_not_found(env: Env) -> None:
    failure = await env.read.fail("get_project", project_id=MISSING)
    assert failure.categoria == "nao_encontrado"
    assert failure.payload["status"] == 404


async def test_us1_read_token_cannot_approve(env: Env) -> None:
    project = await env.project()
    delivery = await env.delivery(project["id"])
    base = f"/projects/{project['id']}/deliveries/{delivery['id']}"
    assert (await env.rest.put(f"/api/v1{base}/stages/discovery", json={"content": "Scope"})).status_code == 200

    with pytest.raises(ToolError) as caught:
        await env.read_api.post(f"{base}/stages/discovery/approve")
    assert (caught.value.categoria, caught.value.code) == ("sem_permissao", "token_read_only")
    current = await env.read.call("get_delivery", project_id=project["id"], delivery_id=delivery["id"])
    assert current["stages"][0]["status"] == "draft"


# ---------- US2: drive a delivery ----------


async def _complete(env: Env, project_id: str, delivery_id: str, phase: str, content: str) -> dict[str, Any]:
    await env.write.call("update_phase_content", project_id=project_id, delivery_id=delivery_id, phase=phase, content=content)
    await env.write.call("approve_phase", project_id=project_id, delivery_id=delivery_id, phase=phase)
    result: dict[str, Any] = await env.write.call("advance_delivery", project_id=project_id, delivery_id=delivery_id)
    return result


async def test_us2_new_delivery_starts_in_the_first_phase(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth", objective="Login")
    assert delivery["phase"] == "discovery"
    assert delivery["objective"] == "Login"


async def test_us2_complete_a_phase_and_advance(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth")
    advanced = await _complete(env, project["id"], delivery["id"], "discovery", "Requisitos levantados")
    assert advanced["phase"] == "technical_studies"
    report = await env.read.call("get_delivery_report", project_id=project["id"], delivery_id=delivery["id"])
    assert "Requisitos levantados" in str(report)


async def test_us2_advance_without_approval_keeps_the_backend_message(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth")
    web = await env.rest.post(f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}/advance")
    failure = await env.write.fail("advance_delivery", project_id=project["id"], delivery_id=delivery["id"])
    assert failure.categoria == "conflito"
    assert failure.text.startswith(f"conflito: {web.json()['detail']}\n")


async def test_us2_leaving_task_breakdown_creates_backlog_cards(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth")
    for phase in ("discovery", "technical_studies", "technical_decisions"):
        await _complete(env, project["id"], delivery["id"], phase, f"{phase} pronto")
    tasks = "\n".join(f"- [ ] Tarefa {n}" for n in range(1, 6))
    result = await _complete(env, project["id"], delivery["id"], "task_breakdown", tasks)
    assert result["phase"] == "execution"
    board = await env.read.call("get_kanban_board", project_id=project["id"], column="backlog")
    assert sorted(card["title"] for card in board["items"]) == [f"Tarefa {n}" for n in range(1, 6)]

    card = await env.write.call("create_card", project_id=project["id"], delivery_id=delivery["id"], title="Avulso")
    assert card["column"] == "backlog" and card["delivery_id"] == delivery["id"]


async def test_us2_run_phase_pipeline_reports_the_conflict(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth")
    failure = await env.write.fail("run_phase_pipeline", project_id=project["id"], delivery_id=delivery["id"], phase="discovery")
    assert failure.categoria == "conflito"


async def test_us2_archive_with_confirmation_then_writes_are_refused(env: Env) -> None:
    project = await env.project()
    delivery = await env.write.call("create_delivery", project_id=project["id"], title="Auth")
    failure = await env.write.fail("archive_delivery", project_id=project["id"], delivery_id=delivery["id"], reason="x")
    assert failure.categoria == "validacao"
    assert (await env.read.call("list_deliveries", project_id=project["id"]))["total"] == 1

    archived = await env.write.call(
        "archive_delivery", project_id=project["id"], delivery_id=delivery["id"], reason="Substituída", confirm=True
    )
    assert archived["archived_at"] is not None
    failure = await env.write.fail(
        "update_phase_content", project_id=project["id"], delivery_id=delivery["id"], phase="discovery", content="x"
    )
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "delivery_archived")


async def test_us2_read_token_cannot_create(env: Env) -> None:
    project = await env.project()
    failure = await env.read.fail("create_delivery", project_id=project["id"], title="Auth")
    assert (failure.categoria, failure.payload["code"]) == ("sem_permissao", "token_read_only")


# ---------- US3: operate the Kanban ----------


class FakeSocket:
    """Stands in for a runner or browser WebSocket and records what the backend sends."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass

    def types(self) -> list[str]:
        return [message.get("type", "") for message in self.sent]


async def _connect_runner(project_id: str) -> FakeSocket:
    socket = FakeSocket()
    await manager.add_runner(
        RunnerConnection(socket=socket, runner_id=uuid.uuid4(), project_id=uuid.UUID(project_id), name="fake")
    )
    return socket


async def _default_board(env: Env, project_id: str) -> dict[str, Any]:
    boards = (await env.rest.get(f"/api/v1/projects/{project_id}/boards")).json()
    return next(b for b in boards if b["is_default"])


async def _card_with_doing_agent(env: Env) -> tuple[dict[str, Any], dict[str, Any]]:
    project = await env.project()
    agent = await env.rest.post(
        f"/api/v1/projects/{project['id']}/agents", json={"name": "Dev", "prompt": "Implemente a tarefa."}
    )
    assert agent.status_code == 201, agent.text
    board = await _default_board(env, project["id"])
    body = {"columns": {"doing": [{"agent_id": agent.json()["id"]}]}}
    assert (await env.rest.put(f"/api/v1/boards/{board['id']}/pipeline", json=body)).status_code == 200
    delivery = await env.delivery(project["id"])
    card = (await env.rest.post(f"/api/v1/deliveries/{delivery['id']}/cards", json={"title": "Login"})).json()
    return project, card


async def test_us3_move_card_dispatches_the_column_agents(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    runner = await _connect_runner(project["id"])
    browser = FakeSocket()
    await manager.add_client(uuid.UUID(project["id"]), browser)

    moved = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert (moved["column"], moved["status"]) == ("doing", "running")
    assert "JOB_DISPATCH" in runner.types()
    assert any(m.get("type") == "CARD_UPDATED" for m in browser.sent), browser.types()


async def test_us3_cancel_and_retry(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    await _connect_runner(project["id"])
    await env.write.call("move_card", card_id=card["id"], column="doing")

    cancelled = await env.write.call("cancel_card", card_id=card["id"])
    assert cancelled["status"] == "cancelled"
    runs = (await env.read.call("list_card_runs", card_id=card["id"]))["items"]
    # A step that never started is closed as skipped.
    assert [r["status"] for r in runs] == ["skipped"]

    retried = await env.write.call("retry_card", card_id=card["id"])
    assert retried["status"] == "running"
    runs = (await env.read.call("list_card_runs", card_id=card["id"]))["items"]
    assert [r["status"] for r in runs] == ["skipped", "pending"]
    assert runs[0]["job_id"] != runs[1]["job_id"]


async def test_us3_without_runner_the_card_waits_like_on_the_web(env: Env) -> None:
    _, card = await _card_with_doing_agent(env)
    moved = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert moved["status"] == "queued"


async def test_us3_running_job_needs_force(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    runner = await _connect_runner(project["id"])
    await env.write.call("move_card", card_id=card["id"], column="doing")

    failure = await env.write.fail("move_card", card_id=card["id"], column="review")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "job_running")
    moved = await env.write.call("move_card", card_id=card["id"], column="review", force=True)
    assert moved["column"] == "review"
    assert "JOB_CANCEL" in runner.types()


async def test_us3_archive_card_only_in_production(env: Env) -> None:
    project = await env.project()
    delivery = await env.delivery(project["id"])
    card = await env.write.call("create_card", project_id=project["id"], delivery_id=delivery["id"], title="Deploy")
    failure = await env.write.fail("archive_card", card_id=card["id"])
    assert failure.categoria == "conflito"
    moved = await env.write.call("move_card", card_id=card["id"], column="production")
    # Production without agents confirms the deploy (archives) on its own, as on the web.
    assert moved["is_archived"] is True


# ---------- US4: configure projects, agents and pipelines ----------


async def test_us4_create_agent_and_put_it_in_review(env: Env) -> None:
    project = await env.write.call("create_project", name="Novo", repo_url="https://github.com/acme/novo")
    assert "runner_token" not in project and project["runner_setup"]
    agent = await env.write.call(
        "create_agent", project_id=project["id"], name="Revisor", prompt="Revise o PR.", skills=["git"], can_write=False
    )
    catalog = await env.read.call("list_agents", project_id=project["id"])
    [listed] = [a for a in catalog["items"] if a["id"] == agent["id"]]
    assert (listed["name"], listed["prompt"], listed["skills"], listed["can_write"]) == ("Revisor", "Revise o PR.", ["git"], False)

    await env.write.call(
        "set_pipeline", project_id=project["id"], columns={"review": {"steps": [{"agent_id": agent["id"]}]}}
    )
    pipeline = await env.read.call("get_pipeline", project_id=project["id"])
    assert [step["agent_id"] for step in pipeline["columns"]["review"]["steps"]] == [agent["id"]]

    await env.write.call("set_column_auto_advance", project_id=project["id"], column="review", auto_advance=True)
    pipeline = await env.read.call("get_pipeline", project_id=project["id"])
    assert pipeline["columns"]["review"]["auto_advance"] is True

    updated = await env.write.call("update_agent", project_id=project["id"], agent_id=agent["id"], description="PRs")
    assert updated["description"] == "PRs"
    renamed = await env.write.call("update_project", project_id=project["id"], description="Projeto novo")
    assert (renamed["name"], renamed["description"]) == ("Novo", "Projeto novo")


async def test_us4_phases_locked_with_active_deliveries(env: Env) -> None:
    project = await env.project()
    await env.delivery(project["id"])
    phases = await env.read.call("get_phases", project_id=project["id"])
    assert phases["phases"][0]["description"] == "Requisitos, escopo e critérios de aceite"
    names = [{"key": p["key"], "name": p["name"]} for p in phases["phases"]]
    reordered = [names[1], names[0], *names[2:]]
    failure = await env.write.fail("update_phases", project_id=project["id"], version=phases["version"], phases=reordered)
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "phases_locked")

    # Renaming and describing keep the key sequence, so active deliveries do not lock them.
    texts = [{**names[0], "name": "Descoberta", "description": "Escopo"}, *names[1:]]
    saved = await env.write.call("update_phases", project_id=project["id"], version=phases["version"], phases=texts)
    assert (saved["phases"][0]["name"], saved["phases"][0]["description"]) == ("Descoberta", "Escopo")
    assert saved["phases"][1]["description"] == phases["phases"][1]["description"]

    texts[0]["description"] = "x" * 81
    failure = await env.write.fail("update_phases", project_id=project["id"], version=saved["version"], phases=texts)
    assert failure.categoria == "validacao"


async def test_us4_stale_phase_version(env: Env) -> None:
    project = await env.project()
    phases = await env.read.call("get_phases", project_id=project["id"])
    names = [{"key": p["key"], "name": p["name"]} for p in phases["phases"]]
    failure = await env.write.fail("update_phases", project_id=project["id"], version=phases["version"] + 7, phases=names)
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "phases_changed")

    names[0]["name"] = "x" * 61
    failure = await env.write.fail("update_phases", project_id=project["id"], version=phases["version"], phases=names)
    assert failure.categoria == "validacao"
    assert [c["campo"] for c in failure.payload["detalhes"]["campos"]] == ["phases.0.name"]

    names[0]["name"] = "Descoberta"
    saved = await env.write.call("update_phases", project_id=project["id"], version=phases["version"], phases=names)
    assert saved["phases"][0]["name"] == "Descoberta"


async def test_us4_delete_agent_in_use_lists_usages(env: Env) -> None:
    project, _ = await _card_with_doing_agent(env)
    # Every project also has the seeded "Discover" agent (feature 019).
    [agent] = [a for a in (await env.read.call("list_agents", project_id=project["id"]))["items"] if a["name"] != "Discover"]
    failure = await env.write.fail("delete_agent", project_id=project["id"], agent_id=agent["id"], confirm=True)
    assert failure.categoria == "conflito"
    assert failure.payload["detalhes"]["usages"]

    free = await env.write.call("create_agent", project_id=project["id"], name="Livre", prompt="Nada.")
    assert await env.write.call("delete_agent", project_id=project["id"], agent_id=free["id"], confirm=True) is None


async def test_us4_admin_only_setting_is_refused_for_non_admin(env: Env) -> None:
    body = {"instance_name": "Acme", "new_project_auto_advance": {}}
    with pytest.raises(ToolError) as caught:
        await env.member_api.put("/settings", json=body)
    assert (caught.value.categoria, caught.value.code) == ("sem_permissao", "forbidden")


# ---------- SC-005: reads stay fast on a big project ----------


async def test_reads_are_fast_with_50_deliveries_and_500_cards(env: Env) -> None:
    project = await env.project()
    deliveries = [await env.delivery(project["id"], f"Entrega {n}") for n in range(50)]
    board = await _default_board(env, project["id"])
    columns = ("backlog", "todo", "doing", "review", "staging")
    async with db.session() as session:
        for n in range(500):
            delivery = deliveries[n % 50]
            session.add(
                TaskCard(
                    project_id=uuid.UUID(project["id"]),
                    board_id=uuid.UUID(board["id"]),
                    number=n + 1,
                    delivery_id=uuid.UUID(delivery["id"]),
                    title=f"Card {n}",
                    column=columns[n % 5],
                    position=n // 50,
                )
            )
        await session.commit()

    async def timed(tool: str, **arguments: Any) -> tuple[dict[str, Any], float]:
        start = time.perf_counter()
        result: dict[str, Any] = await env.read.call(tool, **arguments)
        return result, time.perf_counter() - start

    page, elapsed = await timed("list_deliveries", project_id=project["id"], limit=20, offset=40)
    assert elapsed < 2
    assert (page["total"], len(page["items"]), page["next_offset"]) == (50, 10, None)

    page, elapsed = await timed("get_kanban_board", project_id=project["id"], limit=200)
    assert elapsed < 2
    assert (page["total"], len(page["items"]), page["next_offset"]) == (500, 200, 200)
    page, _ = await timed("get_kanban_board", project_id=project["id"], limit=200, offset=400)
    assert (len(page["items"]), page["next_offset"]) == (100, None)

    page, elapsed = await timed("list_delivery_cards", delivery_id=deliveries[0]["id"])
    assert elapsed < 2
    assert (page["total"], page["next_offset"]) == (10, None)


# ---------- feature 014: standalone cards ----------


async def test_standalone_card_lifecycle(env: Env) -> None:
    project = await env.project()
    delivery = await env.delivery(project["id"])
    card = await env.write.call("create_card", project_id=project["id"], title="Avulso")
    assert card["delivery_id"] is None and card["column"] == "backlog"

    updated = await env.write.call("update_card", card_id=card["id"], title="Renomeado", delivery_id=delivery["id"])
    assert (updated["title"], updated["delivery_id"]) == ("Renomeado", delivery["id"])
    unlinked = await env.write.call("update_card", card_id=card["id"], unlink=True)
    assert unlinked["delivery_id"] is None

    standalone = await env.read.call("get_kanban_board", project_id=project["id"], standalone=True)
    assert [c["id"] for c in standalone["items"]] == [card["id"]]

    failure = await env.write.fail("delete_card", card_id=card["id"])
    assert failure.categoria == "validacao"
    await env.write.call("delete_card", card_id=card["id"], confirm=True)
    board = await env.read.call("get_kanban_board", project_id=project["id"])
    assert card["id"] not in {c["id"] for c in board["items"]}


async def test_read_token_cannot_create_cards(env: Env) -> None:
    project = await env.project()
    failure = await env.read.fail("create_card", project_id=project["id"], title="Avulso")
    assert failure.categoria == "sem_permissao"


# ---------- feature 016: restart and stop one agent of the card ----------


async def _card_failed_at_second_agent(env: Env) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Planner → Coder → Reviewer in Doing; the last job failed at Coder."""
    project = await env.project()
    agents = []
    for name in ("Planner", "Coder", "Reviewer"):
        response = await env.rest.post(f"/api/v1/projects/{project['id']}/agents", json={"name": name, "prompt": "Faça."})
        assert response.status_code == 201, response.text
        agents.append(response.json()["id"])
    steps = [{"agent_id": agent, "chain_previous": i > 0} for i, agent in enumerate(agents)]
    board = await _default_board(env, project["id"])
    body = {"columns": {"doing": steps}}
    assert (await env.rest.put(f"/api/v1/boards/{board['id']}/pipeline", json=body)).status_code == 200
    card = (await env.rest.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Login"})).json()
    job = uuid.uuid4()
    async with db.session() as session:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.column = "doing"
        stored.status = CardStatus.FAILED
        for i, status in enumerate((AgentRunStatus.SUCCESS, AgentRunStatus.FAILED, AgentRunStatus.SKIPPED)):
            session.add(
                AgentRun(
                    project_id=uuid.UUID(project["id"]),
                    job_id=job,
                    card_id=stored.id,
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    step_index=i,
                    agent_id=uuid.UUID(agents[i]),
                    output="plano" if i == 0 else "",
                    status=status,
                )
            )
        await session.commit()
    return project, card, agents


async def test_restart_and_stop_a_card_agent(env: Env) -> None:
    project, card, agents = await _card_failed_at_second_agent(env)
    chain = await env.read.call("get_card_chain", card_id=card["id"])
    assert [(s["status"], s["can_restart"], s["restart_blocked_reason"]) for s in chain["steps"]] == [
        ("success", True, None),
        ("failed", True, None),
        ("skipped", False, "previous_step_not_done"),
    ]
    assert chain["steps"][0]["latest_run"]["response"] == "plano"

    failure = await env.write.fail("restart_card_agent", card_id=card["id"], step_index=2, agent_id=agents[2])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "previous_step_not_done")
    failure = await env.read.fail("restart_card_agent", card_id=card["id"], step_index=1, agent_id=agents[1])
    assert failure.categoria == "sem_permissao"

    runner = await _connect_runner(project["id"])
    restarted = await env.write.call("restart_card_agent", card_id=card["id"], step_index=1, agent_id=agents[1])
    assert restarted["status"] == "running"
    dispatch = next(m for m in runner.sent if m.get("type") == "JOB_DISPATCH")
    assert [s["step_index"] for s in dispatch["steps"]] == [1, 2] and dispatch["previous_output"] == "plano"

    failure = await env.write.fail("stop_card_agent", card_id=card["id"], step_index=2, agent_id=agents[2])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "agent_not_running")



# ---------- Discover: idea -> PRD -> delivery (feature 019, contracts/mcp-tools.md) ----------
#
# These flows need the backend's Discover routes (contracts/discover-api.md) and the runner protocol v4
# handling (`DISCOVER_DISPATCH` / `orchestrator.handle_discover_finished`). Until the backend has them,
# they are skipped (not failed) by `requires_discover_backend`.


def _backend_has_discover() -> bool:
    from app.main import create_app

    # The OpenAPI paths, not `app.routes`: recent FastAPI versions list included routers without their paths.
    return any(path.startswith("/api/v1/ideas/") for path in create_app().openapi()["paths"])


requires_discover_backend = pytest.mark.skipif(
    not _backend_has_discover(), reason="backend Discover routes (feature 019, T020-T040) not implemented yet"
)


@dataclass
class DiscoverRunner:
    conn: RunnerConnection
    socket: FakeSocket

    def last_dispatch(self) -> dict[str, Any]:
        return [m for m in self.socket.sent if m.get("type") == "DISCOVER_DISPATCH"][-1]

    async def finish(self, envelope: dict[str, Any], *, status: str = "success") -> None:
        """Answers the last DISCOVER_DISPATCH like the runner would, with the agent's envelope as output."""
        from app.schemas.ws_messages import DiscoverFinished
        from app.services.orchestrator import orchestrator

        dispatch = self.last_dispatch()
        msg = DiscoverFinished(
            type="DISCOVER_FINISHED",
            job_id=dispatch["job_id"],
            idea_id=dispatch["idea_id"],
            turn_id=dispatch["turn_id"],
            status=status,
            output=json.dumps(envelope, ensure_ascii=False),
            error=None,
            session_id="session-1",
            session_reset=False,
        )
        await orchestrator.handle_discover_finished(self.conn, msg)


async def _discover_runner(project_id: str) -> DiscoverRunner:
    socket = FakeSocket()
    conn = RunnerConnection(socket=socket, runner_id=uuid.uuid4(), project_id=uuid.UUID(project_id), name="fake")
    await manager.add_runner(conn)
    return DiscoverRunner(conn, socket)


async def _until_idle(env: Env, idea_id: str, attempts: int = 20) -> dict[str, Any]:
    """Polls get_idea until the agent's turn is over, as an MCP client would."""
    for _ in range(attempts):
        idea: dict[str, Any] = await env.read.call("get_idea", idea_id=idea_id)
        if idea["active_turn"] is None:
            return idea
    raise AssertionError("the turn never finished")


QUESTIONS = {
    "type": "questions",
    "text": "Preciso decidir uma coisa.",
    "questions": [
        {
            "question": "Qual plataforma?",
            "header": "Plataforma",
            "multiSelect": False,
            "options": [
                {"label": "Web", "description": "Só navegador", "recommended": True},
                {"label": "Mobile", "description": "Apps nativos"},
            ],
        }
    ],
}
PRD = {"type": "prd", "title": "Login com GitHub", "objective": "Entrar com a conta do GitHub.", "prd": "# Login\n\n## Problema"}


async def _idea(env: Env) -> tuple[dict[str, Any], DiscoverRunner, dict[str, Any]]:
    project = await env.project()
    runner = await _discover_runner(project["id"])
    idea = await env.write.call("create_idea", project_id=project["id"], text="Quero login com GitHub")
    return project, runner, idea


@requires_discover_backend
async def test_discover_create_then_poll_until_the_agent_answers(env: Env) -> None:
    project, runner, idea = await _idea(env)
    assert idea["status"] == "refining" and idea["active_turn"]["status"] == "running"
    assert runner.last_dispatch()["idea_id"] == idea["id"]

    await runner.finish({"type": "text", "text": "Entendi a ideia."})
    idea = await _until_idle(env, idea["id"])
    last = idea["messages"][-1]
    assert (last["author"], last["kind"], last["body"]) == ("agent", "text", "Entendi a ideia.")

    page = await env.read.call("list_ideas", project_id=project["id"])
    assert [i["id"] for i in page["items"]] == [idea["id"]]
    assert page["items"][0]["has_active_turn"] is False
    assert (await env.read.call("list_ideas", project_id=project["id"], status="closed"))["items"] == []


@requires_discover_backend
async def test_discover_pending_questions_block_messages_until_answered(env: Env) -> None:
    _, runner, idea = await _idea(env)
    await runner.finish(QUESTIONS)
    idea = await _until_idle(env, idea["id"])
    questions = idea["messages"][-1]
    assert questions["kind"] == "questions" and questions["payload"]["answered"] is False

    failure = await env.write.fail("send_idea_message", idea_id=idea["id"], text="E agora?")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "questions_pending")

    failure = await env.write.fail(
        "answer_idea_questions",
        idea_id=idea["id"],
        question_message_id=questions["id"],
        answers=[{"index": 0, "selected": ["Desktop"]}],
    )
    assert (failure.categoria, failure.payload["code"]) == ("validacao", "answers_invalid")

    answered = await env.write.call(
        "answer_idea_questions",
        idea_id=idea["id"],
        question_message_id=questions["id"],
        answers=[{"index": 0, "selected": ["Web"]}],
    )
    assert answered["active_turn"] is not None
    assert answered["messages"][-1]["kind"] == "answers"


@requires_discover_backend
async def test_discover_close_then_confirm_creates_the_delivery(env: Env) -> None:
    project, runner, idea = await _idea(env)
    await runner.finish({"type": "text", "text": "Ok."})
    await _until_idle(env, idea["id"])

    failure = await env.write.fail("confirm_idea", idea_id=idea["id"], title="x", objective="y", prd="z")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "no_draft")

    closing = await env.write.call("close_idea", idea_id=idea["id"])
    assert closing["active_turn"]["kind"] == "close"
    await runner.finish(PRD)
    idea = await _until_idle(env, idea["id"])
    assert idea["draft"]["title"] == "Login com GitHub"

    prd = idea["draft"]["prd"] + "\n\nEditado na revisão."
    confirmed = await env.write.call(
        "confirm_idea", idea_id=idea["id"], title="Login (revisado)", objective=idea["draft"]["objective"], prd=prd
    )
    delivery_id = confirmed["delivery_id"]
    assert confirmed["idea"]["status"] == "closed" and confirmed["idea"]["delivery_id"] == delivery_id

    delivery = await env.read.call("get_delivery", project_id=project["id"], delivery_id=delivery_id)
    assert delivery["title"] == "Login (revisado)" and delivery["phase"] == "discovery"
    assert delivery["source_idea_id"] == idea["id"]
    stage = next(s for s in delivery["stages"] if s["phase"] == "discovery")
    assert stage["content"] == prd

    failure = await env.write.fail("send_idea_message", idea_id=idea["id"], text="Mais uma")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_not_refining")


@requires_discover_backend
async def test_discover_discard_requires_confirmation(env: Env) -> None:
    project, runner, idea = await _idea(env)
    failure = await env.write.fail("discard_idea", idea_id=idea["id"], confirm=True)
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "turn_in_progress")
    await runner.finish({"type": "text", "text": "Ok."})
    await _until_idle(env, idea["id"])

    failure = await env.write.fail("discard_idea", idea_id=idea["id"])
    assert failure.categoria == "validacao"
    assert (await env.read.call("get_idea", idea_id=idea["id"]))["status"] == "refining"

    discarded = await env.write.call("discard_idea", idea_id=idea["id"], confirm=True)
    assert discarded["status"] == "discarded"
    failure = await env.write.fail("close_idea", idea_id=idea["id"])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_not_refining")


@requires_discover_backend
async def test_discover_cancel_the_running_turn(env: Env) -> None:
    _, runner, idea = await _idea(env)
    turn_id = idea["active_turn"]["id"]
    cancelled = await env.write.call("cancel_idea_turn", idea_id=idea["id"], turn_id=turn_id)
    assert cancelled["active_turn"] is None
    assert cancelled["messages"][0]["state"] == "interrupted"
    assert "JOB_CANCEL" in runner.socket.types()

    failure = await env.write.fail("cancel_idea_turn", idea_id=idea["id"], turn_id=turn_id)
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "turn_not_running")


@requires_discover_backend
async def test_discover_without_runner_no_idea_is_created(env: Env) -> None:
    project = await env.project()
    failure = await env.write.fail("create_idea", project_id=project["id"], text="Ideia")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "runner_offline")
    assert (await env.read.call("list_ideas", project_id=project["id"]))["items"] == []


@requires_discover_backend
async def test_discover_read_token_cannot_create_ideas(env: Env) -> None:
    project = await env.project()
    await _discover_runner(project["id"])
    failure = await env.read.fail("create_idea", project_id=project["id"], text="Ideia")
    assert (failure.categoria, failure.payload["code"]) == ("sem_permissao", "token_read_only")


async def test_boards_by_prefix_and_cards_by_key(env: Env) -> None:
    """Feature 026: a second board, its cards and their keys, all through the MCP tools."""
    project = await env.project()
    created = await env.rest.post(
        f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "spec"}
    )
    assert created.status_code == 201, created.text
    boards = (await env.read.call("list_boards", project_id=project["id"]))["boards"]
    assert [(b["prefix"], b["is_default"]) for b in boards][1] == ("SPEC", False)
    assert [c["key"] for c in boards[1]["columns"]][0] == "backlog"

    card = await env.write.call("create_card", project_id=project["id"], board_id="SPEC", title="Escrever spec")
    assert (card["key"], card["board_id"]) == ("SPEC-1", created.json()["id"])
    page = await env.read.call("get_kanban_board", project_id=project["id"], board_id="spec")
    assert [c["key"] for c in page["items"]] == ["SPEC-1"]
    assert (await env.read.call("get_kanban_board", project_id=project["id"]))["items"] == []

    found = await env.read.call("get_card", card_id="SPEC-1", project_id=project["id"])
    assert found["id"] == card["id"]
    with pytest.raises(ToolFailed, match="informe project_id"):
        await env.read.call("get_card", card_id="SPEC-1")

    delivery = await env.delivery(project["id"])
    with pytest.raises(ToolFailed, match="quadro padrão"):
        await env.write.call(
            "create_card", project_id=project["id"], board_id="SPEC", title="x", delivery_id=delivery["id"]
        )
    with pytest.raises(ToolFailed, match="validacao"):
        await env.write.call("move_card", card_id="SPEC-1", project_id=project["id"], column="nope")

    await env.write.call(
        "set_column_auto_advance", project_id=project["id"], board_id="SPEC", column="todo", auto_advance=True
    )
    pipeline = await env.read.call("get_pipeline", project_id=project["id"], board_id="SPEC")
    assert pipeline["columns"]["todo"]["auto_advance"] is True

