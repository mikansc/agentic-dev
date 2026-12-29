"""Acceptance scenarios of US1–US4 through an MCP session against the real backend app."""

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from app.core.database import db
from app.models import (
    AgentRun,
    AgentRunStatus,
    CardStatus,
    HandoffOrigin,
    PipelineScope,
    PipelineStep,
    ProjectRepository,
    TaskCard,
    User,
)
from app.schemas.handoff import HandoffCommitRef, HandoffContent, HandoffRefs
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services import handoffs as handoff_service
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


async def test_us1_reads_projects_and_epics_like_the_ui(env: Env) -> None:
    project = await env.project()
    active = await env.epic(project["id"], "Active one")
    archived = await env.epic(project["id"], "Archived one")
    response = await env.rest.post(
        f"/api/v1/projects/{project['id']}/epics/{archived['id']}/archive", json={"reason": "Done elsewhere"}
    )
    assert response.status_code == 200, response.text

    projects = await env.read.call("list_projects")
    assert [p["id"] for p in projects["items"]] == [project["id"]]
    assert "runner_token" not in projects["items"][0]
    detail = await env.read.call("get_project", project_id=project["id"])
    assert detail["name"] == "Demo"
    # The project no longer has a runner token, and none is exposed by the MCP (AD-134, FR-013).
    assert "runner_token" not in detail and "runner_token_prefix" not in detail

    page = await env.read.call("list_epics", project_id=project["id"])
    assert [e["id"] for e in page["items"]] == [active["id"]]
    page = await env.read.call("list_epics", project_id=project["id"], archived=True)
    assert [e["id"] for e in page["items"]] == [archived["id"]]

    epic = await env.read.call("get_epic", project_id=project["id"], epic_id=active["id"])
    assert (epic["status"], epic["prd"]) == ("planning", "# PRD")
    report = await env.read.call("get_epic_report", project_id=project["id"], epic_id=archived["id"])
    assert report["epic"]["archive_reason"] == "Done elsewhere"

    pipeline = await env.read.call("get_pipeline", project_id=project["id"])
    assert "columns" in pipeline and {"discover", "technical", "card_generation"} <= set(pipeline)
    assert (await env.read.call("get_global_settings"))["instance_name"]
    me = await env.read.call("get_current_user")
    assert (me["username"], me["auth_method"], me["token_scope"]) == ("admin", "token", "read")


async def test_us1_card_runs_are_chronological(env: Env) -> None:
    project = await env.project()
    epic = await env.epic(project["id"])
    response = await env.rest.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login"})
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
    assert [c["id"] for c in board["items"] if c["type"] != "epic"] == [card["id"]]
    cards = await env.read.call("list_epic_cards", epic_id=epic["id"])
    assert [c["id"] for c in cards["items"] if c["type"] != "epic"] == [card["id"]]
    assert (await env.read.call("get_card", card_id=card["id"]))["title"] == "Login"
    logs = await env.read.call("get_card_logs", card_id=card["id"])
    assert logs["items"] == [] and logs["older_available"] is False


async def test_us1_lists_the_model_catalog(env: Env) -> None:
    response = await env.rest.post("/api/v1/models", json={"title": "Sonnet", "identifier": "claude-sonnet-5-5"})
    assert response.status_code == 201, response.text
    created = response.json()

    page = await env.read.call("list_models")
    [listed] = [m for m in page["items"] if m["id"] == created["id"]]
    assert listed == {
        "id": created["id"],
        "title": "Sonnet",
        "identifier": "claude-sonnet-5-5",
        "harness": "claude",
        "instructor_mode": created.get("instructor_mode"),
        "available_efforts": [],
    }


async def test_us1_unknown_project_is_not_found(env: Env) -> None:
    failure = await env.read.fail("get_project", project_id=MISSING)
    assert failure.categoria == "nao_encontrado"
    assert failure.payload["status"] == 404


async def test_us1_read_token_cannot_write(env: Env) -> None:
    project = await env.project()
    epic = await env.epic(project["id"])
    base = f"/projects/{project['id']}/epics/{epic['id']}"

    with pytest.raises(ToolError) as caught:
        await env.read_api.patch(base, json={"prd": "Changed"})
    assert (caught.value.categoria, caught.value.code) == ("sem_permissao", "token_read_only")
    current = await env.read.call("get_epic", project_id=project["id"], epic_id=epic["id"])
    assert current["prd"] == "# PRD"


# ---------- US2: epics (feature 029) ----------


async def test_us2_create_epic_with_its_prd_approved(env: Env) -> None:
    project = await env.project()
    epic = await env.write.call("create_epic", project_id=project["id"], title="Auth", objective="Login", prd="# PRD")
    assert (epic["status"], epic["objective"], epic["prd"]) == ("planning", "Login", "# PRD")
    assert epic["prd_approved_at"] is not None
    assert epic["product_in_review"] is False
    assert [c["type"] for c in epic["cards"]] == ["epic"]
    assert epic["cards"][0]["board_id"] == epic["target_board_id"]

    created = await env.rest.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert created.status_code == 201, created.text
    spec_board = created.json()
    epic_on_spec = await env.write.call(
        "create_epic", project_id=project["id"], title="Spec Epic", objective="Spec obj", prd="# PRD", board_id="SPEC"
    )
    assert epic_on_spec["target_board_id"] == spec_board["id"]
    assert [c["board_id"] for c in epic_on_spec["cards"]] == [spec_board["id"]]
    assert epic_on_spec["cards"][0]["type"] == "epic"


async def test_us2_product_in_review_is_read_and_blocks_the_technical_refinement(env: Env) -> None:
    from app.models import Epic
    from app.models.mixins import utcnow

    project = await env.project()
    epic = await env.write.call("create_epic", project_id=project["id"], title="Auth", prd="# PRD")
    async with db.session() as session:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.product_review_at = utcnow()
        await session.commit()

    read = await env.read.call("get_epic", project_id=project["id"], epic_id=epic["id"])
    assert read["product_in_review"] is True and read["prd"] == "# PRD"
    failure = await env.write.fail("start_technical_refinement", project_id=project["id"], epic_id=epic["id"])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "product_in_review")


async def test_us2_epic_cards_live_on_any_board(env: Env) -> None:
    project = await env.project()
    epic = await env.write.call("create_epic", project_id=project["id"], title="Auth")
    created = await env.rest.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert created.status_code == 201, created.text
    card = await env.write.call("create_card", project_id=project["id"], board_id="SPEC", epic_id=epic["id"], title="Spec")
    assert (card["key"], card["epic_id"], card["epic_title"]) == ("SPEC-1", epic["id"], "Auth")
    page = await env.read.call("get_kanban_board", project_id=project["id"], board_id="SPEC", epic_id=epic["id"])
    assert [c["id"] for c in page["items"]] == [card["id"]]


async def test_us2_archive_with_confirmation_then_writes_are_refused(env: Env) -> None:
    project = await env.project()
    epic = await env.write.call("create_epic", project_id=project["id"], title="Auth")
    failure = await env.write.fail("archive_epic", project_id=project["id"], epic_id=epic["id"], reason="x")
    assert failure.categoria == "validacao"
    assert (await env.read.call("list_epics", project_id=project["id"]))["total"] == 1

    archived = await env.write.call(
        "archive_epic", project_id=project["id"], epic_id=epic["id"], reason="Substituído", confirm=True
    )
    assert archived["archived_at"] is not None
    failure = await env.write.fail("create_card", project_id=project["id"], epic_id=epic["id"], title="x")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "epic_archived")


async def test_us2_read_token_cannot_create(env: Env) -> None:
    project = await env.project()
    failure = await env.read.fail("create_epic", project_id=project["id"], title="Auth")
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


async def _admin_id() -> uuid.UUID:
    async with db.session() as session:
        return (await session.execute(select(User.id).where(User.github_login == "admin"))).scalar_one()


async def _repository_ids(project_id: str) -> frozenset[uuid.UUID]:
    async with db.session() as session:
        rows = await session.scalars(
            select(ProjectRepository.id).where(
                ProjectRepository.project_id == uuid.UUID(project_id), ProjectRepository.unlinked_at.is_(None)
            )
        )
        return frozenset(rows)


async def _runner_of_admin(socket: FakeSocket, project_id: str) -> RunnerConnection:
    """The admin's machine, with the project's clones: the owner the write token's dispatches go to. A card runs
    in its target repository, so the machine holds the repository links' clones, not just the project."""
    return RunnerConnection(
        socket=socket,
        runner_id=uuid.uuid4(),
        owner_id=await _admin_id(),
        token_id=uuid.uuid4(),
        name="fake",
        projects=frozenset({uuid.UUID(project_id)}),
        repositories=await _repository_ids(project_id),
        protocol_version=RUNNER_PROTOCOL_VERSION,
    )


async def _connect_runner(project_id: str) -> FakeSocket:
    socket = FakeSocket()
    await manager.add_runner(await _runner_of_admin(socket, project_id))
    return socket


async def _default_board(env: Env, project_id: str) -> dict[str, Any]:
    boards = (await env.rest.get(f"/api/v1/projects/{project_id}/boards")).json()
    return next(b for b in boards if b["is_default"])


async def _second_board(env: Env, project_id: str) -> dict[str, Any]:
    response = await env.rest.post(f"/api/v1/projects/{project_id}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def _card_with_doing_agent(env: Env) -> tuple[dict[str, Any], dict[str, Any]]:
    project = await env.project()
    agent = await env.rest.post(
        f"/api/v1/projects/{project['id']}/agents", json={"name": "Dev", "prompt": "Implemente a tarefa."}
    )
    assert agent.status_code == 201, agent.text
    board = await _default_board(env, project["id"])
    body = {"columns": {"doing": [{"agent_id": agent.json()["id"]}]}}
    assert (await env.rest.put(f"/api/v1/boards/{board['id']}/pipeline", json=body)).status_code == 200
    epic = await env.epic(project["id"])
    card = (await env.rest.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login"})).json()
    return project, card


async def test_us3_move_card_dispatches_the_column_agents(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    runner = await _connect_runner(project["id"])
    browser = FakeSocket()
    await manager.add_client(await _admin_id(), uuid.UUID(project["id"]), browser)

    moved = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert (moved["column"], moved["status"]) == ("doing", "running")
    assert "JOB_DISPATCH" in runner.types()
    assert any(m.get("type") == "CARD_UPDATED" for m in browser.sent), browser.types()


async def test_us3_move_card_to_another_board_by_uuid_and_prefix(env: Env) -> None:
    project = await env.project()
    source = await _default_board(env, project["id"])
    target = await _second_board(env, project["id"])
    card = await env.write.call("create_card", project_id=project["id"], title="Mover")

    moved = await env.write.call("move_card", card_id=card["id"], column="todo", board_id=target["id"])
    assert (moved["board_id"], moved["column"], moved["key"]) == (target["id"], "todo", "SPEC-1")

    # A prefix is looked up in the project: without project_id, nothing changes.
    failure = await env.write.fail("move_card", card_id=moved["id"], column="todo", board_id=source["prefix"])
    assert failure.categoria == "validacao" and "project_id" in failure.text
    assert (await env.read.call("get_card", card_id=moved["id"]))["board_id"] == target["id"]

    back = await env.write.call(
        "move_card", card_id=moved["id"], column="todo", board_id=source["prefix"], project_id=project["id"]
    )
    assert back["board_id"] == source["id"]


async def test_us3_move_card_to_another_board_needs_force_and_turns_the_flag_off(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    target = await _second_board(env, project["id"])
    await _connect_runner(project["id"])
    assert (await env.write.call("move_card", card_id=card["id"], column="doing"))["status"] == "running"

    failure = await env.write.fail("move_card", card_id=card["id"], column="todo", board_id=target["id"])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "job_running")
    unchanged = await env.read.call("get_card", card_id=card["id"])
    assert (unchanged["board_id"], unchanged["column"], unchanged["status"]) == (card["board_id"], "doing", "running")

    moved = await env.write.call("move_card", card_id=card["id"], column="todo", board_id=target["id"], force=True)
    assert (moved["board_id"], moved["column"], moved["agentic_execution"]) == (target["id"], "todo", False)


async def test_us3_move_card_to_an_unknown_board_is_not_found(env: Env) -> None:
    project = await env.project()
    card = await env.write.call("create_card", project_id=project["id"], title="Mover")
    failure = await env.write.fail("move_card", card_id=card["id"], column="todo", board_id=MISSING)
    assert failure.categoria == "nao_encontrado"
    assert (await env.read.call("get_card", card_id=card["id"]))["column"] == "backlog"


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
    epic = await env.epic(project["id"])
    card = await env.write.call("create_card", project_id=project["id"], epic_id=epic["id"], title="Deploy")
    failure = await env.write.fail("archive_card", card_id=card["id"])
    assert failure.categoria == "conflito"
    moved = await env.write.call("move_card", card_id=card["id"], column="production")
    # Production without agents confirms the deploy (archives) on its own, as on the web.
    assert moved["is_archived"] is True


async def test_us3_create_card_with_the_agentic_flag_and_read_it_back(env: Env) -> None:
    project = await env.project()
    stopped = await env.write.call("create_card", project_id=project["id"], title="Parado", agentic_execution=False)
    assert stopped["agentic_execution"] is False
    automatic = await env.write.call("create_card", project_id=project["id"], title="Automático")
    assert automatic["agentic_execution"] is True

    assert (await env.read.call("get_card", card_id=stopped["id"]))["agentic_execution"] is False
    board = await env.read.call("get_kanban_board", project_id=project["id"])
    assert {c["id"]: c["agentic_execution"] for c in board["items"]} == {
        stopped["id"]: False,
        automatic["id"]: True,
    }

    epic = await env.epic(project["id"])
    epic_card = await env.write.call(
        "create_card", project_id=project["id"], epic_id=epic["id"], title="Do épico", agentic_execution=False
    )
    listed = await env.read.call("list_epic_cards", epic_id=epic["id"])
    assert [(c["id"], c["agentic_execution"]) for c in listed["items"] if c["type"] != "epic"] == [
        (epic_card["id"], False)
    ]


async def test_us3_create_card_type_defaults_to_task_and_reads_back_everywhere(env: Env) -> None:
    project = await env.project()
    default = await env.write.call("create_card", project_id=project["id"], title="Tarefa")
    assert default["type"] == "task"
    bug = await env.write.call("create_card", project_id=project["id"], title="Bug", type="bug")
    assert bug["type"] == "bug"

    assert (await env.read.call("get_card", card_id=bug["id"]))["type"] == "bug"
    board = await env.read.call("get_kanban_board", project_id=project["id"])
    assert {c["id"]: c["type"] for c in board["items"]} == {
        default["id"]: "task",
        bug["id"]: "bug",
    }

    epic = await env.epic(project["id"])
    epic_card = await env.write.call(
        "create_card", project_id=project["id"], epic_id=epic["id"], title="Estudo", type="study"
    )
    listed = await env.read.call("list_epic_cards", epic_id=epic["id"])
    assert [(c["id"], c["type"]) for c in listed["items"] if c["type"] != "epic"] == [(epic_card["id"], "study")]

    # The type is still returned after the card is deployed (archived).
    archived = await env.write.call("move_card", card_id=epic_card["id"], column="production")
    assert (archived["is_archived"], archived["type"]) == (True, "study")
    assert (await env.read.call("get_card", card_id=epic_card["id"]))["type"] == "study"
    assert [
        (c["id"], c["type"])
        for c in (await env.read.call("list_epic_cards", epic_id=epic["id"]))["items"]
        if c["type"] != "epic"
    ] == [(epic_card["id"], "study")]
    archived_board = await env.read.call("get_kanban_board", project_id=project["id"], include_archived=True)
    assert {c["id"]: c["type"] for c in archived_board["items"]}[epic_card["id"]] == "study"


async def test_us3_type_only_edit_works_while_running_and_on_an_archived_card(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    await _connect_runner(project["id"])
    running = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert running["status"] == "running"

    # No confirm: the type alone is reversible and does not disturb the running job.
    reclassified = await env.write.call("update_card", card_id=card["id"], type="bug")
    assert (reclassified["type"], reclassified["column"], reclassified["status"]) == ("bug", "doing", "running")
    assert reclassified["current_job_id"] == running["current_job_id"]

    epic = await env.epic(project["id"])
    deploying = await env.write.call("create_card", project_id=project["id"], epic_id=epic["id"], title="Deploy")
    archived = await env.write.call("move_card", card_id=deploying["id"], column="production")
    assert (archived["is_archived"], archived["type"]) == (True, "task")
    changed = await env.write.call("update_card", card_id=deploying["id"], type="study")
    assert (changed["type"], changed["is_archived"], changed["column"]) == ("study", True, "production")


async def test_us3_mixed_type_payload_outside_the_backlog_applies_nothing(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    await _connect_runner(project["id"])
    await env.write.call("move_card", card_id=card["id"], column="doing")

    failure = await env.write.fail("update_card", card_id=card["id"], title="Renomeado", type="bug")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "card_not_editable")
    unchanged = await env.read.call("get_card", card_id=card["id"])
    assert (unchanged["title"], unchanged["type"], unchanged["column"]) == ("Login", "task", "doing")


async def test_us3_invalid_type_is_validacao_and_does_not_change_the_card(env: Env) -> None:
    project = await env.project()
    card = await env.write.call("create_card", project_id=project["id"], title="Bug", type="bug")

    for value in ("spike", ""):
        failure = await env.write.fail("update_card", card_id=card["id"], type=value)
        assert (failure.categoria, failure.payload["status"]) == ("validacao", 422)
        assert "type" in failure.text
        assert (await env.read.call("get_card", card_id=card["id"]))["type"] == "bug"

    # A null type is indistinguishable from omission in the MCP: alone, it is refused locally.
    failure = await env.write.fail("update_card", card_id=card["id"], type=None)
    assert failure.categoria == "validacao" and "informe ao menos um" in failure.text
    assert (await env.read.call("get_card", card_id=card["id"]))["type"] == "bug"

    failure = await env.write.fail("create_card", project_id=project["id"], title="Inválido", type="spike")
    assert (failure.categoria, failure.payload["status"]) == ("validacao", 422)
    board = await env.read.call("get_kanban_board", project_id=project["id"])
    assert [c["id"] for c in board["items"]] == [card["id"]]


async def test_us3_epic_controller_uniqueness_and_manual_link_via_mcp(env: Env) -> None:
    project = await env.project()
    epic = await env.epic(project["id"])
    controller = epic["cards"][0]

    duplicate = await env.write.fail(
        "create_card", project_id=project["id"], epic_id=epic["id"], title="Outro controlador", type="epic"
    )
    assert (duplicate.categoria, duplicate.payload["code"]) == ("conflito", "epic_card_already_exists")

    # Creating a standalone epic card without epic_id is rejected.
    standalone_fail = await env.write.fail(
        "create_card", project_id=project["id"], title="Controlador avulso", type="epic"
    )
    assert (standalone_fail.categoria, standalone_fail.payload["status"]) == ("validacao", 422)

    # Removing the original controller in Backlog allows creating a linked epic card manually.
    await env.write.call("delete_card", card_id=controller["id"], confirm=True)
    manual_epic = await env.write.call(
        "create_card", project_id=project["id"], epic_id=epic["id"], title="Controlador manual", type="epic"
    )
    assert (manual_epic["type"], manual_epic["epic_id"]) == ("epic", epic["id"])

    # Unlinking an epic card without changing its type is rejected.
    unlink_fail = await env.write.fail("update_card", card_id=manual_epic["id"], unlink=True)
    assert (unlink_fail.categoria, unlink_fail.payload["status"]) == ("validacao", 422)

    # Unlinking and reclassifying to task together succeeds; reclassifying back requires epic_id.
    unlinked = await env.write.call("update_card", card_id=manual_epic["id"], type="task", unlink=True)
    assert (unlinked["type"], unlinked["epic_id"]) == ("task", None)

    retype_fail = await env.write.fail("update_card", card_id=unlinked["id"], type="epic")
    assert (retype_fail.categoria, retype_fail.payload["status"]) == ("validacao", 422)

    relinked = await env.write.call("update_card", card_id=unlinked["id"], type="epic", epic_id=epic["id"])
    assert (relinked["type"], relinked["epic_id"]) == ("epic", epic["id"])


async def test_us3_set_card_agentic_execution_turns_the_flag_on_and_off(env: Env) -> None:
    _, card = await _card_with_doing_agent(env)
    queued = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert (queued["status"], queued["agentic_execution"]) == ("queued", True)

    stopped = await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=False)
    assert (stopped["status"], stopped["agentic_execution"]) == ("idle", False)
    assert (await env.read.call("get_card", card_id=card["id"]))["agentic_execution"] is False

    enabled = await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=True)
    assert enabled["agentic_execution"] is True

    failure = await env.write.fail("set_card_agentic_execution", card_id=MISSING, enabled=False)
    assert failure.categoria == "nao_encontrado"


async def test_us3_run_card_dispatches_the_chain_with_the_flag_off(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=False)
    idle = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert (idle["column"], idle["status"]) == ("doing", "idle")

    runner = await _connect_runner(project["id"])
    ran = await env.write.call("run_card", card_id=card["id"])
    assert (ran["status"], ran["agentic_execution"]) == ("running", False)
    assert "JOB_DISPATCH" in runner.types()
    runs = (await env.read.call("list_card_runs", card_id=card["id"]))["items"]
    assert [r["status"] for r in runs] == ["pending"]


async def test_us3_run_card_refuses_a_column_without_agents(env: Env) -> None:
    _, card = await _card_with_doing_agent(env)
    failure = await env.write.fail("run_card", card_id=card["id"])
    assert failure.categoria == "conflito"
    unchanged = await env.read.call("get_card", card_id=card["id"])
    assert (unchanged["column"], unchanged["status"]) == ("backlog", "idle")


async def test_us3_run_card_reruns_a_failed_card_with_the_flag_on(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=False)
    idle = await env.write.call("move_card", card_id=card["id"], column="doing")
    assert (idle["column"], idle["status"]) == ("doing", "idle")
    await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=True)
    async with db.session() as session:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        row.status = CardStatus.FAILED
        await session.commit()

    runner = await _connect_runner(project["id"])
    ran = await env.write.call("run_card", card_id=card["id"])
    assert (ran["status"], ran["agentic_execution"]) == ("running", True)
    assert "JOB_DISPATCH" in runner.types()


async def _doing_producer_agent(env: Env, project_id: str) -> str:
    """The agent placed in Doing, configured with a manifest that produces the default handoff fields."""
    manifest = {"schema_version": 1, "read": {"card": True}, "produce": {"default_fields": ["summary", "decisions", "pending", "risks", "refs"]}}
    pipeline = await env.read.call("get_pipeline", project_id=project_id)
    agent_id = str(pipeline["columns"]["doing"]["steps"][0]["agent_id"])
    await env.write.call("update_agent", project_id=project_id, agent_id=agent_id, context_manifest=manifest)
    return agent_id


async def test_us3_handoff_edit_keeps_the_refs_of_the_previous_version(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    agent_id = await _doing_producer_agent(env, project["id"])
    refs = HandoffRefs(commits=[HandoffCommitRef(sha="abcdef1")], pr_url="https://github.com/acme/app/pull/1")
    async with db.session() as session:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        content = HandoffContent(summary="Feito", decisions=[], pending=[], risks=[])
        await handoff_service.create_version(
            session,
            row,
            "doing",
            content,
            origin=HandoffOrigin.AGENT,
            refs=refs,
            agent_refs_status="accepted",
            agent_id=uuid.UUID(agent_id),
        )

    seen = await env.read.call("get_card_handoff", card_id=card["id"], agent_id=agent_id)
    assert seen["refs"]["pr_url"] == "https://github.com/acme/app/pull/1"
    saved = await env.write.call(
        "update_card_handoff", card_id=card["id"], agent_id=agent_id, summary="Editado", decisions=[], pending=[], risks=[]
    )
    assert (saved["version"], saved["content"]["summary"]) == (2, "Editado")
    assert saved["refs"]["pr_url"] == "https://github.com/acme/app/pull/1"
    assert [c["sha"] for c in saved["refs"]["commits"]] == ["abcdef1"]
    previous = await env.read.call("get_card_handoff", card_id=card["id"], agent_id=agent_id, version=1)
    assert previous["refs"]["pr_url"] == "https://github.com/acme/app/pull/1"


async def test_us3_handoff_refs_in_the_body_are_refused_by_the_api(env: Env) -> None:
    project, card = await _card_with_doing_agent(env)
    agent_id = await _doing_producer_agent(env, project["id"])
    content = {"summary": "S", "decisions": [], "pending": [], "risks": []}
    response = await env.rest.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"agent_id": agent_id, "content": content, "refs": {}}
    )
    assert (response.status_code, response.json()["code"]) == (422, "handoff_refs_read_only")


# ---------- US4: configure projects, agents and pipelines ----------


async def test_us4_agent_context_manifest_and_break_conflict(env: Env) -> None:
    project = await env.write.call(
        "create_project", name="Manifesto", repositories=[{"repo_url": "https://github.com/acme/manifesto"}]
    )
    producer_manifest = {
        "schema_version": 1,
        "read": {"card": True, "epic": True, "scope": False, "source": "all_producers", "default_fields": ["summary"]},
        "produce": {"default_fields": ["summary"], "extras": [{"key": "plan", "description": "Plano", "max_chars": 500}]},
    }
    consumer_manifest = {
        "schema_version": 1,
        "read": {"card": True, "epic": True, "scope": False, "source": "previous_step", "default_fields": ["summary"], "extras": ["plan"]},
        "produce": None,
    }
    producer = await env.write.call(
        "create_agent", project_id=project["id"], name="Produtor", prompt="Produza.", context_manifest=producer_manifest
    )
    consumer = await env.write.call(
        "create_agent", project_id=project["id"], name="Consumidor", prompt="Consuma.", context_manifest=consumer_manifest
    )
    seen = await env.read.call("get_agent", project_id=project["id"], agent_id=producer["id"])
    assert seen["context_manifest"]["produce"]["extras"][0]["key"] == "plan"

    await env.write.call(
        "set_pipeline",
        project_id=project["id"],
        columns={"doing": {"steps": [{"agent_id": producer["id"]}, {"agent_id": consumer["id"]}]}},
    )
    failure = await env.write.fail(
        "update_agent",
        project_id=project["id"],
        agent_id=producer["id"],
        context_manifest={"schema_version": 1, "read": {"card": True}, "produce": None},
    )
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "manifest_breaks_chain")
    assert failure.payload["detalhes"]["usages"]


async def test_us4_create_agent_and_put_it_in_review(env: Env) -> None:
    project = await env.write.call("create_project", name="Novo", repositories=[{"repo_url": "https://github.com/acme/novo"}])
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


async def test_us4_agent_model_comes_from_the_catalog(env: Env) -> None:
    project = await env.project()
    response = await env.rest.post("/api/v1/models", json={"title": "Sonnet", "identifier": "claude-sonnet-5-5"})
    assert response.status_code == 201, response.text
    model = response.json()
    ref = {
        "id": model["id"],
        "title": "Sonnet",
        "identifier": "claude-sonnet-5-5",
        "harness": "claude",
        "available_efforts": [],
    }
    ids = {"project_id": project["id"]}

    default = await env.write.call("create_agent", **ids, name="Padrão", prompt="Nada.")
    assert (default["model_id"], default["model"]) == (None, None)

    agent = await env.write.call("create_agent", **ids, name="Dev", prompt="Implemente.", model_id=model["id"])
    assert (agent["model_id"], agent["model"]) == (model["id"], ref)
    read = await env.read.call("get_agent", **ids, agent_id=agent["id"])
    assert (read["model_id"], read["model"]) == (model["id"], ref)
    catalog = await env.read.call("list_agents", **ids)
    [listed] = [a for a in catalog["items"] if a["id"] == agent["id"]]
    assert listed["model"] == ref

    kept = await env.write.call("update_agent", **ids, agent_id=agent["id"], description="Mantém o modelo")
    assert (kept["description"], kept["model_id"]) == ("Mantém o modelo", model["id"])

    cleared = await env.write.call("update_agent", **ids, agent_id=agent["id"], clear_model=True)
    assert (cleared["model_id"], cleared["model"]) == (None, None)
    assert (await env.read.call("get_agent", **ids, agent_id=agent["id"]))["model_id"] is None

    linked = await env.write.call("update_agent", **ids, agent_id=default["id"], model_id=model["id"])
    assert linked["model"] == ref


@pytest.mark.parametrize("model_id", [MISSING, "nao-e-uuid"], ids=["unknown", "malformed"])
async def test_us4_model_outside_the_catalog_is_refused(env: Env, model_id: str) -> None:
    project = await env.project()
    ids = {"project_id": project["id"]}
    failure = await env.write.fail("create_agent", **ids, name="Dev", prompt="Implemente.", model_id=model_id)
    assert failure.categoria == "validacao"

    agent = await env.write.call("create_agent", **ids, name="Dev", prompt="Implemente.")
    failure = await env.write.fail("update_agent", **ids, agent_id=agent["id"], model_id=model_id)
    assert failure.categoria == "validacao"


async def _cli_model(env: Env, **payload: Any) -> dict[str, Any]:
    response = await env.rest.post("/api/v1/models", json=payload)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_us4_agent_fallback_is_configured_and_cleared(env: Env) -> None:
    """Epic f80aaa16 (D9): the MCP configures the fallback like the UI, on any CLI harness."""
    project = await env.project()
    ids = {"project_id": project["id"]}
    primary = await _cli_model(env, title="Opus", identifier="claude-opus-5-5", available_efforts=["low", "high"])
    fallback = await _cli_model(
        env, title="Gemini", identifier="gemini-3-pro", harness="agy", available_efforts=["low", "medium"]
    )

    efforts = {m["id"]: m["available_efforts"] for m in (await env.read.call("list_models"))["items"]}
    assert (efforts[primary["id"]], efforts[fallback["id"]]) == (["low", "high"], ["low", "medium"])

    agent = await env.write.call(
        "create_agent",
        **ids,
        name="Dev",
        prompt="Implemente.",
        model_id=primary["id"],
        fallback_model_id=fallback["id"],
        fallback_effort="medium",
    )
    assert (agent["fallback_model_id"], agent["fallback_effort"]) == (fallback["id"], "medium")
    assert (agent["fallback_model"]["id"], agent["fallback_model"]["harness"]) == (fallback["id"], "agy")
    read = await env.read.call("get_agent", **ids, agent_id=agent["id"])
    assert (read["fallback_model_id"], read["fallback_effort"]) == (fallback["id"], "medium")
    [listed] = [a for a in (await env.read.call("list_agents", **ids))["items"] if a["id"] == agent["id"]]
    assert (listed["fallback_model_id"], listed["fallback_effort"]) == (fallback["id"], "medium")

    no_effort = await env.write.call("update_agent", **ids, agent_id=agent["id"], clear_fallback_effort=True)
    assert (no_effort["fallback_model_id"], no_effort["fallback_effort"]) == (fallback["id"], None)
    no_fallback = await env.write.call("update_agent", **ids, agent_id=agent["id"], clear_fallback_model=True)
    assert (no_fallback["fallback_model_id"], no_fallback["fallback_model"]) == (None, None)
    # The cleared fields are persisted, not only echoed by the tool.
    response = await env.rest.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}")
    stored = response.json()
    assert (stored["model_id"], stored["fallback_model_id"], stored["fallback_effort"]) == (primary["id"], None, None)


async def test_us4_agent_fallback_rules_come_from_the_api(env: Env) -> None:
    """The MCP does not repeat the business rules: the API refuses each invalid fallback (D9 item 5)."""
    project = await env.project()
    ids = {"project_id": project["id"]}
    primary = await _cli_model(env, title="Opus", identifier="claude-opus-5-5", available_efforts=["low", "high"])
    fallback = await _cli_model(env, title="Haiku", identifier="claude-haiku-5-5", available_efforts=["low"])
    base = {"name": "Dev", "prompt": "Implemente.", "model_id": primary["id"]}

    for invalid in (
        {"fallback_model_id": primary["id"]},
        {"fallback_model_id": fallback["id"], "fallback_effort": "high"},
        {"fallback_effort": "low"},
        {"fallback_model_id": fallback["id"], "command": "make agent"},
        {"fallback_model_id": MISSING},
    ):
        failure = await env.write.fail("create_agent", **ids, **base, **invalid)
        assert failure.categoria == "validacao", invalid

    agent = await env.write.call("create_agent", **ids, **base, fallback_model_id=fallback["id"])
    failure = await env.write.fail("update_agent", **ids, agent_id=agent["id"], fallback_effort="high")
    assert failure.categoria == "validacao"
    failure = await env.write.fail(
        "update_agent", **ids, agent_id=agent["id"], fallback_model_id=fallback["id"], clear_fallback_model=True
    )
    assert failure.categoria == "validacao"
    stored = (await env.rest.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}")).json()
    assert (stored["fallback_model_id"], stored["fallback_effort"]) == (fallback["id"], None)


async def test_us1_card_runs_carry_the_compact_fallback(env: Env) -> None:
    """The stored fallback_info reaches list_card_runs/get_card_chain without the primary's logs (D9/D10)."""
    project = await env.project()
    epic = await env.epic(project["id"])
    card = (await env.rest.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login"})).json()
    info = {
        "status": "success",
        "reason_code": "quota_or_rate_limit",
        "reason_summary": "Limite de uso",
        "model": "claude-haiku-5-5",
        "title": "Haiku",
        "harness": "claude",
        "effort": "low",
        "primary_model": "claude-opus-5-5",
        "primary_harness": "claude",
        "primary_effort": "high",
        "primary_error": "429",
        "primary_usage_record_id": str(uuid.uuid4()),
        "primary_logs_available": True,
    }
    async with db.session() as session:
        session.add(
            AgentRun(
                project_id=uuid.UUID(project["id"]),
                job_id=uuid.uuid4(),
                card_id=uuid.UUID(card["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                step_index=0,
                agent_snapshot={"name": "Dev"},
                output="ok",
                status=AgentRunStatus.SUCCESS,
                fallback_info=info,
                fallback_primary_logs="segredo do principal",
            )
        )
        await session.commit()

    [run] = (await env.read.call("list_card_runs", card_id=card["id"]))["items"]
    assert run["fallback"] == {
        "status": "success",
        "reason_code": "quota_or_rate_limit",
        "reason_summary": "Limite de uso",
        "model": "claude-haiku-5-5",
        "title": "Haiku",
        "harness": "claude",
        "effort": "low",
        "error": None,
        "primary_model": "claude-opus-5-5",
        "primary_harness": "claude",
        "primary_effort": "high",
        "primary_error": "429",
        "primary_logs_available": True,
        "primary_logs_truncated": False,
    }
    assert "segredo do principal" not in json.dumps(run)


async def test_us4_delete_agent_in_use_lists_usages(env: Env) -> None:
    project, _ = await _card_with_doing_agent(env)
    # Every project also has the seeded stage defaults (features 019 and 030).
    defaults = {"Discover", "Arquiteto técnico", "Gerador de cards"}
    [agent] = [a for a in (await env.read.call("list_agents", project_id=project["id"]))["items"] if a["name"] not in defaults]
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


async def test_reads_are_fast_with_50_epics_and_500_cards(env: Env) -> None:
    project = await env.project()
    epics = [await env.epic(project["id"], f"Épico {n}") for n in range(50)]
    board = await _default_board(env, project["id"])
    columns = ("backlog", "todo", "doing", "review", "staging")
    async with db.session() as session:
        repo_id = uuid.UUID(project["repositories"][0]["id"])
        for n in range(500):
            epic = epics[n % 50]
            session.add(
                TaskCard(
                    project_id=uuid.UUID(project["id"]),
                    board_id=uuid.UUID(board["id"]),
                    repository_id=repo_id,
                    number=51 + n,
                    epic_id=uuid.UUID(epic["id"]),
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

    page, elapsed = await timed("list_epics", project_id=project["id"], limit=20, offset=40)
    assert elapsed < 2
    assert (page["total"], len(page["items"]), page["next_offset"]) == (50, 10, None)

    page, elapsed = await timed("get_kanban_board", project_id=project["id"], limit=200)
    assert elapsed < 2
    assert (page["total"], len(page["items"]), page["next_offset"]) == (550, 200, 200)
    page, _ = await timed("get_kanban_board", project_id=project["id"], limit=200, offset=400)
    assert (len(page["items"]), page["next_offset"]) == (150, None)

    page, elapsed = await timed("list_epic_cards", epic_id=epics[0]["id"])
    assert elapsed < 2
    assert (page["total"], page["next_offset"]) == (11, None)


# ---------- feature 014: standalone cards ----------


async def test_standalone_card_lifecycle(env: Env) -> None:
    project = await env.project()
    epic = await env.epic(project["id"])
    card = await env.write.call("create_card", project_id=project["id"], title="Avulso")
    assert card["epic_id"] is None and card["column"] == "backlog"

    updated = await env.write.call("update_card", card_id=card["id"], title="Renomeado", epic_id=epic["id"])
    assert (updated["title"], updated["epic_id"]) == ("Renomeado", epic["id"])
    unlinked = await env.write.call("update_card", card_id=card["id"], unlink=True)
    assert unlinked["epic_id"] is None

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
    steps = [{"agent_id": agent} for agent in agents]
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
    assert [s["step_index"] for s in dispatch["steps"]] == [1, 2]
    assert "previous_output" not in dispatch

    failure = await env.write.fail("stop_card_agent", card_id=card["id"], step_index=2, agent_id=agents[2])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "agent_not_running")


# ---------- feature 016: Play one agent of the card through the MCP ----------


async def _card_play_ready(env: Env) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Planner succeeded, Coder and Reviewer not run yet, card failed: both can be played on their own."""
    project = await env.project()
    agents = []
    for name in ("Planner", "Coder", "Reviewer"):
        response = await env.rest.post(f"/api/v1/projects/{project['id']}/agents", json={"name": name, "prompt": "Faça."})
        assert response.status_code == 201, response.text
        agents.append(response.json()["id"])
    steps = [{"agent_id": agent} for agent in agents]
    board = await _default_board(env, project["id"])
    body = {"columns": {"doing": steps}}
    assert (await env.rest.put(f"/api/v1/boards/{board['id']}/pipeline", json=body)).status_code == 200
    card = (await env.rest.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Login"})).json()
    async with db.session() as session:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.column = "doing"
        stored.status = CardStatus.FAILED
        session.add(
            AgentRun(
                project_id=uuid.UUID(project["id"]),
                job_id=uuid.uuid4(),
                card_id=stored.id,
                scope=PipelineScope.COLUMN,
                target="doing",
                step_index=0,
                agent_id=uuid.UUID(agents[0]),
                output="plano",
                status=AgentRunStatus.SUCCESS,
            )
        )
        await session.commit()
    return project, card, agents


async def test_run_card_agent_plays_only_the_chosen_step(env: Env) -> None:
    project, card, agents = await _card_play_ready(env)
    chain = await env.read.call("get_card_chain", card_id=card["id"])
    assert chain["isolated_step_index"] is None
    assert [(s["can_run"], s["run_blocked_reason"]) for s in chain["steps"]] == [
        (False, "step_not_runnable"),
        (True, None),
        (True, None),
    ]

    await env.write.call("set_card_agentic_execution", card_id=card["id"], enabled=False)
    runner = await _connect_runner(project["id"])
    played = await env.write.call("run_card_agent", card_id=card["id"], step_index=1, agent_id=agents[1])
    assert (played["status"], played["agentic_execution"]) == ("running", False)
    dispatch = next(m for m in runner.sent if m.get("type") == "JOB_DISPATCH")
    assert [(s["step_index"], s["agent_id"]) for s in dispatch["steps"]] == [(1, agents[1])]
    assert "previous_output" not in dispatch

    chain = await env.read.call("get_card_chain", card_id=card["id"])
    assert (chain["card_status"], chain["isolated_step_index"]) == ("running", 1)
    assert [(s["can_run"], s["run_blocked_reason"]) for s in chain["steps"]] == [
        (False, "card_busy"),
        (False, "card_busy"),
        (False, "card_busy"),
    ]
    runs = (await env.read.call("list_card_runs", card_id=card["id"]))["items"]
    new_runs = [r for r in runs if r["job_id"] == played["current_job_id"]]
    assert [(r["step_index"], r["status"]) for r in new_runs] == [(1, "pending")]

    failure = await env.write.fail("run_card_agent", card_id=card["id"], step_index=2, agent_id=agents[2])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "card_busy")


async def test_run_card_agent_without_runner_queues_and_keeps_the_isolated_step(env: Env) -> None:
    _, card, agents = await _card_play_ready(env)
    queued = await env.write.call("run_card_agent", card_id=card["id"], step_index=2, agent_id=agents[2])
    assert queued["status"] == "queued"
    chain = await env.read.call("get_card_chain", card_id=card["id"])
    assert (chain["card_status"], chain["isolated_step_index"]) == ("queued", 2)


async def test_run_card_agent_propagates_the_play_errors(env: Env) -> None:
    project, card, agents = await _card_play_ready(env)
    failure = await env.write.fail("run_card_agent", card_id=card["id"], step_index=0, agent_id=agents[0])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "step_not_runnable")
    failure = await env.write.fail("run_card_agent", card_id=card["id"], step_index=1, agent_id=agents[2])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "chain_changed")
    failure = await env.read.fail("run_card_agent", card_id=card["id"], step_index=1, agent_id=agents[1])
    assert failure.categoria == "sem_permissao"

    epic = await env.epic(project["id"])
    failure = await env.write.fail(
        "run_card_agent", card_id=epic["cards"][0]["id"], step_index=0, agent_id=agents[0]
    )
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "epic_card_agent_forbidden")

    async with db.session() as session:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.is_archived = True
        await session.commit()
    failure = await env.write.fail("run_card_agent", card_id=card["id"], step_index=1, agent_id=agents[1])
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "card_not_restartable")


# ---------- Discover: idea -> PRD -> epic (features 019 and 029, contracts/mcp-tools.md) ----------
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
    conn = await _runner_of_admin(socket, project_id)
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


async def _registered(env: Env, text: str = "Quero login com GitHub") -> tuple[dict[str, Any], DiscoverRunner, dict[str, Any]]:
    """A project with its runner online and an idea registered through MCP, still `awaiting`."""
    project = await env.project()
    runner = await _discover_runner(project["id"])
    idea = await env.write.call("create_idea", project_id=project["id"], text=text)
    assert idea["status"] == "awaiting" and idea["active_turn"] is None and idea["messages"] == []
    return project, runner, idea


async def _idea(env: Env) -> tuple[dict[str, Any], DiscoverRunner, dict[str, Any]]:
    """An idea in refinement with its first turn running: registered and started through MCP."""
    project, runner, registered = await _registered(env)
    started = await env.write.call(
        "start_idea_refinement",
        idea_id=registered["id"],
        expected_revision=registered["context_revision"],
        confirm=True,
    )
    return project, runner, started


@requires_discover_backend
async def test_discover_create_registers_without_starting_the_agent(env: Env) -> None:
    project, runner, idea = await _registered(env)
    assert "DISCOVER_DISPATCH" not in runner.socket.types()
    page = await env.read.call("list_ideas", project_id=project["id"], status="awaiting")
    assert [item["id"] for item in page["items"]] == [idea["id"]] and page["items"][0]["status"] == "awaiting"
    assert (await env.read.call("list_ideas", project_id=project["id"], status="refining"))["items"] == []

    failure = await env.write.fail("send_idea_message", idea_id=idea["id"], text="Oi")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_not_started")
    assert "DISCOVER_DISPATCH" not in runner.socket.types()


@requires_discover_backend
async def test_discover_prepares_the_context_then_starts_with_the_same_rules_as_the_web(env: Env) -> None:
    _, runner, idea = await _registered(env)

    edited = await env.write.call(
        "update_idea_text",
        idea_id=idea["id"],
        text="Login com GitHub e Google",
        expected_revision=idea["context_revision"],
    )
    assert edited["initial_text"] == "Login com GitHub e Google" and edited["context_revision"] > idea["context_revision"]

    # The stale revision of the edit is refused.
    failure = await env.write.fail(
        "update_idea_text", idea_id=idea["id"], text="Outro", expected_revision=idea["context_revision"]
    )
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_changed")

    added = await env.write.call(
        "add_idea_files",
        idea_id=idea["id"],
        files=[{"name": "contexto.md", "content": "# Contexto\n\nRegras de login."}, {"name": "a.txt", "content": "x"}],
    )
    assert [f["name"] for f in added["idea"]["context"]["files"]] == ["contexto.md"]
    assert [r["name"] for r in added["rejected"]] == ["a.txt"] and added["rejected"][0]["code"] and added["rejected"][0]["message"]
    file_id = added["idea"]["context"]["files"][0]["id"]
    file = await env.read.call("get_idea_file", idea_id=idea["id"], file_id=file_id)
    assert file["content"] == "# Contexto\n\nRegras de login."

    linked = await env.write.call(
        "add_idea_link", idea_id=idea["id"], url="https://example.com/spec", title="Spec", description="Regras"
    )
    link_id = linked["context"]["links"][0]["id"]
    failure = await env.write.fail("add_idea_link", idea_id=idea["id"], url="HTTPS://EXAMPLE.com/spec")
    assert (failure.categoria, failure.payload["code"]) == ("validacao", "link_duplicate")
    failure = await env.write.fail("add_idea_link", idea_id=idea["id"], url="ftp://example.com/a")
    assert (failure.categoria, failure.payload["code"]) == ("validacao", "link_invalid")

    removed = await env.write.call("delete_idea_link", idea_id=idea["id"], link_id=link_id)
    assert removed["context"]["links"] == []
    removed = await env.write.call("delete_idea_file", idea_id=idea["id"], file_id=file_id)
    assert removed["context"]["files"] == []
    await env.write.call("add_idea_files", idea_id=idea["id"], files=[{"name": "contexto.md", "content": "# Contexto"}])
    ready = await env.read.call("get_idea", idea_id=idea["id"])
    assert len(ready["context"]["files"]) == 1 and ready["context"]["limits"]["files"]["used"] == 1
    assert "DISCOVER_DISPATCH" not in runner.socket.types()

    # The revision the summary was built from is the one the start must carry.
    stale = await env.write.fail(
        "start_idea_refinement", idea_id=idea["id"], expected_revision=idea["context_revision"], confirm=True
    )
    assert (stale.categoria, stale.payload["code"]) == ("conflito", "idea_changed")
    assert (await env.read.call("get_idea", idea_id=idea["id"]))["status"] == "awaiting"
    assert "DISCOVER_DISPATCH" not in runner.socket.types()

    started = await env.write.call(
        "start_idea_refinement", idea_id=idea["id"], expected_revision=ready["context_revision"], confirm=True
    )
    assert started["status"] == "refining" and started["active_turn"]["status"] == "running"
    assert started["messages"][0]["body"] == "Login com GitHub e Google"
    assert runner.last_dispatch()["idea_id"] == idea["id"]


@requires_discover_backend
async def test_discover_start_without_confirm_is_refused_and_nothing_starts(env: Env) -> None:
    _, runner, idea = await _registered(env)
    for confirm in ({}, {"confirm": False}):
        failure = await env.write.fail(
            "start_idea_refinement", idea_id=idea["id"], expected_revision=idea["context_revision"], **confirm
        )
        assert failure.categoria == "validacao"
    assert (await env.read.call("get_idea", idea_id=idea["id"]))["status"] == "awaiting"
    assert "DISCOVER_DISPATCH" not in runner.socket.types()


@requires_discover_backend
async def test_discover_a_started_idea_freezes_its_context_and_cannot_start_again(env: Env) -> None:
    _, runner, idea = await _registered(env)
    added = await env.write.call("add_idea_files", idea_id=idea["id"], files=[{"name": "a.md", "content": "# A"}])
    file_id = added["idea"]["context"]["files"][0]["id"]
    linked = await env.write.call("add_idea_link", idea_id=idea["id"], url="https://example.com/a")
    link_id = linked["context"]["links"][0]["id"]
    revision = linked["context_revision"]
    await env.write.call("start_idea_refinement", idea_id=idea["id"], expected_revision=revision, confirm=True)
    dispatches = len([m for m in runner.socket.sent if m.get("type") == "DISCOVER_DISPATCH"])

    frozen = [
        ("update_idea_text", {"text": "Mudou", "expected_revision": revision}),
        ("add_idea_files", {"files": [{"name": "b.md", "content": "# B"}]}),
        ("delete_idea_file", {"file_id": file_id}),
        ("add_idea_link", {"url": "https://example.com/b"}),
        ("delete_idea_link", {"link_id": link_id}),
        ("start_idea_refinement", {"expected_revision": revision, "confirm": True}),
    ]
    for tool, arguments in frozen:
        failure = await env.write.fail(tool, idea_id=idea["id"], **arguments)
        assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_already_started"), tool

    # The file stays readable after the start, and nothing was dispatched again.
    assert (await env.read.call("get_idea_file", idea_id=idea["id"], file_id=file_id))["content"] == "# A"
    assert len([m for m in runner.socket.sent if m.get("type") == "DISCOVER_DISPATCH"]) == dispatches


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
async def test_discover_close_then_confirm_creates_the_epic(env: Env) -> None:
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

    created = await env.rest.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Specs", "prefix": "SPEC"})
    assert created.status_code == 201, created.text
    spec_board = created.json()

    prd = idea["draft"]["prd"] + "\n\nEditado na revisão."
    confirmed = await env.write.call(
        "confirm_idea",
        idea_id=idea["id"],
        title="Login (revisado)",
        objective=idea["draft"]["objective"],
        prd=prd,
        board_id="SPEC",
    )
    epic_id = confirmed["epic_id"]
    assert confirmed["idea"]["status"] == "closed" and confirmed["idea"]["epic_id"] == epic_id

    epic = await env.read.call("get_epic", project_id=project["id"], epic_id=epic_id)
    assert (epic["title"], epic["status"], epic["prd"]) == ("Login (revisado)", "planning", prd)
    assert epic["source_idea_id"] == idea["id"] and epic["prd_approved_at"] is not None
    assert epic["target_board_id"] == spec_board["id"]
    assert [(c["type"], c["board_id"]) for c in epic["cards"]] == [("epic", spec_board["id"])]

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
async def test_discover_without_runner_the_idea_is_registered_awaiting(env: Env) -> None:
    project = await env.project()
    idea = await env.write.call("create_idea", project_id=project["id"], text="Ideia")
    assert (idea["status"], idea["messages"], idea["active_turn"]) == ("awaiting", [], None)
    page = await env.read.call("list_ideas", project_id=project["id"])
    assert [(i["id"], i["status"]) for i in page["items"]] == [(idea["id"], "awaiting")]

    failure = await env.write.fail("send_idea_message", idea_id=idea["id"], text="Oi")
    assert (failure.categoria, failure.payload["code"]) == ("conflito", "idea_not_started")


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

    with pytest.raises(ToolFailed, match="validacao"):
        await env.write.call("move_card", card_id="SPEC-1", project_id=project["id"], column="nope")

    await env.write.call(
        "set_column_auto_advance", project_id=project["id"], board_id="SPEC", column="todo", auto_advance=True
    )
    pipeline = await env.read.call("get_pipeline", project_id=project["id"], board_id="SPEC")
    assert pipeline["columns"]["todo"]["auto_advance"] is True


async def test_us4_global_agents_create_promote_read_and_delete_conflict(env: Env) -> None:
    project_a = await env.project(name="Projeto Alpha", repositories=[{"repo_url": "https://github.com/acme/alpha"}])
    project_b = await env.project(name="Projeto Beta", repositories=[{"repo_url": "https://github.com/acme/beta"}])

    # 1. Criação local padrão quando is_global é omitido
    local_agent = await env.write.call(
        "create_agent", project_id=project_a["id"], name="Local Alpha", prompt="Faça local."
    )
    assert (local_agent["is_global"], local_agent["project_id"]) == (False, project_a["id"])

    # 2. update_agent sem is_global mantém escopo local
    updated_local = await env.write.call(
        "update_agent", project_id=project_a["id"], agent_id=local_agent["id"], description="Ainda local"
    )
    assert (updated_local["is_global"], updated_local["project_id"]) == (False, project_a["id"])

    # 3. Criação direta como agente global
    global_agent = await env.write.call(
        "create_agent",
        project_id=project_a["id"],
        name="Revisor Global",
        prompt="Revise tudo.",
        is_global=True,
    )
    assert (global_agent["is_global"], global_agent["project_id"]) == (True, None)

    # 4. update_agent sem is_global em agente global não envia is_global e mantém escopo global
    updated_global = await env.write.call(
        "update_agent", project_id=project_a["id"], agent_id=global_agent["id"], description="Continua global"
    )
    assert (updated_global["is_global"], updated_global["project_id"]) == (True, None)

    # 5. Promoção unilateral de local -> global via update_agent(is_global=True)
    promoted = await env.write.call(
        "update_agent", project_id=project_a["id"], agent_id=local_agent["id"], is_global=True
    )
    assert (promoted["is_global"], promoted["project_id"]) == (True, None)

    # 6. Tentativa de rebaixar agente global com is_global=False propaga erro 422 (validacao)
    failure = await env.write.fail(
        "update_agent", project_id=project_a["id"], agent_id=global_agent["id"], is_global=False
    )
    assert failure.categoria == "validacao"

    # 7. Uso em pipelines de dois projetos, leitura unificada e bloqueio de exclusão com usages entre projetos
    # Inserção direta via PipelineStep para não depender do card que libera PUT /pipeline para agentes globais.
    board_a = await _default_board(env, project_a["id"])
    board_b = await _default_board(env, project_b["id"])
    async with db.session() as session:
        session.add_all(
            [
                PipelineStep(
                    project_id=uuid.UUID(project_a["id"]),
                    board_id=uuid.UUID(board_a["id"]),
                    scope=PipelineScope.COLUMN,
                    target="review",
                    position=0,
                    agent_id=uuid.UUID(global_agent["id"]),
                ),
                PipelineStep(
                    project_id=uuid.UUID(project_b["id"]),
                    board_id=uuid.UUID(board_b["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    position=0,
                    agent_id=uuid.UUID(global_agent["id"]),
                ),
            ]
        )
        await session.commit()

    list_b = await env.read.call("list_agents", project_id=project_b["id"])
    [listed_in_b] = [a for a in list_b["items"] if a["id"] == global_agent["id"]]
    assert (listed_in_b["is_global"], listed_in_b["project_id"], listed_in_b["usage_count"]) == (True, None, 1)

    detail = await env.read.call("get_agent", project_id=project_b["id"], agent_id=global_agent["id"])
    assert (detail["is_global"], detail["project_id"]) == (True, None)
    assert {u["project_id"] for u in detail["usages"]} == {project_a["id"], project_b["id"]}

    delete_failure = await env.write.fail(
        "delete_agent", project_id=project_b["id"], agent_id=global_agent["id"], confirm=True
    )
    assert delete_failure.categoria == "conflito"
    assert {u["project_id"] for u in delete_failure.payload["detalhes"]["usages"]} == {
        project_a["id"],
        project_b["id"],
    }


@requires_discover_backend
async def test_discover_title_adjust_is_read_back_and_does_not_start_the_agent(env: Env) -> None:
    project, runner, idea = await _registered(env, "Login com GitHub\nDetalhes do fluxo")
    assert idea["title"] == "Login com GitHub"

    adjusted = await env.write.call(
        "update_idea_title", idea_id=idea["id"], title="Entrada\ncom conta", expected_title=idea["title"]
    )
    assert adjusted["title"] == "Entrada com conta"
    assert (await env.read.call("get_idea", idea_id=idea["id"]))["title"] == "Entrada com conta"
    page = await env.read.call("list_ideas", project_id=project["id"], status="awaiting")
    assert [item["title"] for item in page["items"]] == ["Entrada com conta"]
    assert "DISCOVER_DISPATCH" not in runner.socket.types()

    # The title is independent of the text: editing the text leaves it as adjusted.
    edited = await env.write.call(
        "update_idea_text",
        idea_id=idea["id"],
        text="Outra primeira linha",
        expected_revision=adjusted["context_revision"],
    )
    assert edited["title"] == "Entrada com conta"


@requires_discover_backend
async def test_discover_title_refusals_use_the_same_codes_as_the_web(env: Env) -> None:
    _, _, idea = await _registered(env)

    stale = await env.write.fail("update_idea_title", idea_id=idea["id"], title="Novo", expected_title="Outro")
    assert (stale.categoria, stale.payload["code"]) == ("conflito", "idea_title_changed")
    assert stale.payload["detalhes"]["current_title"] == idea["title"]

    blank = await env.write.fail("update_idea_title", idea_id=idea["id"], title="   ", expected_title=idea["title"])
    assert (blank.categoria, blank.payload["code"]) == ("validacao", "idea_title_invalid")
    long = await env.write.fail("update_idea_title", idea_id=idea["id"], title="x" * 121, expected_title=idea["title"])
    assert long.payload["code"] == "idea_title_invalid"

    await env.write.call("discard_idea", idea_id=idea["id"], confirm=True)
    closed = await env.write.fail("update_idea_title", idea_id=idea["id"], title="Novo", expected_title=idea["title"])
    assert (closed.categoria, closed.payload["code"]) == ("conflito", "idea_not_refining")


# ---------- agent tags ----------


async def test_agent_tags_crud_and_delete_conflict_flow(env: Env) -> None:
    project = await env.project()
    tag = await env.write.call("create_agent_tag", name="Backend", color="indigo")
    assert (tag["name"], tag["color"], tag["agent_count"], tag["project_count"]) == ("Backend", "indigo", 0, 0)

    # Read token can list tags, cannot mutate.
    listed = await env.read.call("list_agent_tags")
    assert [item["id"] for item in listed["items"]] == [tag["id"]]
    ro_fail = await env.read.fail("create_agent_tag", name="Blocked")
    assert (ro_fail.categoria, ro_fail.payload["code"]) == ("sem_permissao", "token_read_only")

    updated = await env.write.call("update_agent_tag", tag_id=tag["id"], name="API", color="teal")
    assert (updated["name"], updated["color"]) == ("API", "teal")

    agent = await env.write.call(
        "create_agent",
        project_id=project["id"],
        name="Coder",
        prompt="Implement.",
        tag_ids=[tag["id"]],
    )
    assert [t["id"] for t in agent["tags"]] == [tag["id"]]
    detail = await env.read.call("get_agent", project_id=project["id"], agent_id=agent["id"])
    assert [t["name"] for t in detail["tags"]] == ["API"]

    # Deleting a tag in use without confirm=True returns conflito with counts.
    conflict = await env.write.fail("delete_agent_tag", tag_id=tag["id"])
    assert (conflict.categoria, conflict.payload["code"]) == ("conflito", "tag_in_use")
    assert conflict.payload["detalhes"]["agent_count"] == 1
    assert conflict.payload["detalhes"]["project_count"] == 1

    # Omitting tag_ids preserves existing tags; passing [] clears all.
    kept = await env.write.call(
        "update_agent",
        project_id=project["id"],
        agent_id=agent["id"],
        description="Preserves tags",
    )
    assert [t["id"] for t in kept["tags"]] == [tag["id"]]

    cleared = await env.write.call(
        "update_agent",
        project_id=project["id"],
        agent_id=agent["id"],
        tag_ids=[],
    )
    assert cleared["tags"] == []

    # Unused tag deletes directly without confirm=True.
    await env.write.call("delete_agent_tag", tag_id=tag["id"])
    assert (await env.read.call("list_agent_tags"))["items"] == []

    # Tag in use can be deleted with confirm=True.
    tag2 = await env.write.call("create_agent_tag", name="Temp")
    await env.write.call("update_agent", project_id=project["id"], agent_id=agent["id"], tag_ids=[tag2["id"]])
    await env.write.call("delete_agent_tag", tag_id=tag2["id"], confirm=True)
    assert (await env.read.call("get_agent", project_id=project["id"], agent_id=agent["id"]))["tags"] == []


async def test_list_agents_filters_by_scope_q_tags_and_untagged(env: Env) -> None:
    project = await env.project()
    tag_a = await env.write.call("create_agent_tag", name="Alpha")
    tag_b = await env.write.call("create_agent_tag", name="Beta")

    local_ab = await env.write.call(
        "create_agent",
        project_id=project["id"],
        name="Local AB",
        prompt="Run.",
        tag_ids=[tag_a["id"], tag_b["id"]],
    )
    global_a = await env.write.call(
        "create_agent",
        project_id=project["id"],
        name="Global A",
        prompt="Run.",
        is_global=True,
        tag_ids=[tag_a["id"]],
    )
    untagged = await env.write.call(
        "create_agent",
        project_id=project["id"],
        name="Plain Agent",
        prompt="Run.",
    )

    assert {a["id"] for a in (await env.read.call("list_agents", project_id=project["id"], scope="global"))["items"]} == {
        global_a["id"]
    }
    project_ids = {a["id"] for a in (await env.read.call("list_agents", project_id=project["id"], scope="project"))["items"]}
    assert {local_ab["id"], untagged["id"]} <= project_ids
    assert global_a["id"] not in project_ids
    assert {a["id"] for a in (await env.read.call("list_agents", project_id=project["id"], q="plain"))["items"]} == {
        untagged["id"]
    }
    assert {
        a["id"]
        for a in (
            await env.read.call(
                "list_agents", project_id=project["id"], tag_ids=[tag_a["id"], tag_b["id"]], tag_mode="and"
            )
        )["items"]
    } == {local_ab["id"]}
    assert {
        a["id"]
        for a in (
            await env.read.call(
                "list_agents", project_id=project["id"], tag_ids=[tag_a["id"], tag_b["id"]], tag_mode="or"
            )
        )["items"]
    } == {local_ab["id"], global_a["id"]}
    untagged_ids = {a["id"] for a in (await env.read.call("list_agents", project_id=project["id"], untagged=True))["items"]}
    assert untagged["id"] in untagged_ids
    assert local_ab["id"] not in untagged_ids
    assert global_a["id"] not in untagged_ids

    bad = await env.read.fail("list_agents", project_id=project["id"], untagged=True, tag_ids=[tag_a["id"]])
    assert bad.categoria == "validacao"
