"""The technical epic (feature 029, US2): the technical conversation, its rounds and the decisions they produce."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiscoverAuthor, DiscoverMessage, DiscoverMessageKind, Epic, EpicStatus
from app.services.discover_defaults import TECH_CLOSE_INSTRUCTION, TECH_COMPLEMENT_CLOSE_INSTRUCTION
from tests.conftest import (
    ADMIN_LOGIN,
    default_board,
    finish_discover_turn,
    get_idea,
    get_user,
    make_epic,
    make_epic_cards,
    make_project,
    run_db,
    runner_online,
    sync_runner,
)

TEXT_REPLY = {"type": "text", "text": "Vamos olhar o módulo de sessões."}
DECISIONS = {
    "type": "decisions",
    "summary": "## Arquitetura\n\nReaproveita o Discover.",
    "decisions": [
        {
            "key": "D1",
            "title": "Chat técnico sobre o Discover",
            "description": "Uma ideia `technical` por épico.",
            "requirement_refs": ["RF-01"],
            "tradeoffs": "Acoplamento",
            "impacts": "discover.py",
            "adr": "# ADR 1",
        },
        {
            # Repeated key: the backend assigns the next one.
            "key": "D1",
            "title": "Logs estruturados",
            "description": "JSON em todos os serviços.",
            "requirement_refs": [],
            "cross_cutting": True,
            "tradeoffs": "Volume",
            "impacts": "Todos os serviços",
        },
    ],
}


def epic_url(epic: dict[str, Any], suffix: str = "") -> str:
    return f"/api/v1/projects/{epic['project_id']}/epics/{epic['id']}{suffix}"


def start(client: TestClient, epic: dict[str, Any]) -> dict[str, Any]:
    response = client.post(epic_url(epic, "/technical/start"))
    assert response.status_code == 202, response.text
    body: dict[str, Any] = response.json()
    return body


def conversation(client: TestClient, epic: dict[str, Any]) -> dict[str, Any]:
    return get_idea(client, client.get(epic_url(epic)).json()["technical_conversation_id"])


def test_start_creates_the_conversation_and_the_initial_round(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"], title="Login GitHub", objective="Entrar com GitHub")
    with runner_online(client, project) as runner:
        started = start(client, epic)
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        # Read while the runner is connected: its disconnection fails the running turn.
        idea = conversation(client, epic)

    assert started["open_round"]["kind"] == "initial" and started["open_round"]["seq"] == 1
    assert started["open_round"]["closed_at"] is None
    assert idea["id"] == started["technical_conversation_id"] == dispatch["idea_id"]
    assert [(m["author"], m["kind"]) for m in idea["messages"]] == [("system", "text")]
    assert "Login GitHub" in idea["messages"][0]["body"] and "Entrar com GitHub" in idea["messages"][0]["body"]
    assert idea["active_turn"]["kind"] == "chat"
    assert dispatch["conversation_kind"] == "technical"
    assert dispatch["step"]["name"] == "Arquiteto técnico" and not dispatch["step"]["can_write"]
    # The technical conversation is not a Discover idea.
    assert client.get(f"/api/v1/projects/{project['id']}/ideas").json()["items"] == []
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [s["agent"]["name"] for s in pipeline["technical"]] == ["Arquiteto técnico"]


def test_start_twice_is_a_conflict(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project):
        start(client, epic)
        again = client.post(epic_url(epic, "/technical/start"))
    assert again.status_code == 409 and again.json()["code"] == "technical_started"


def test_start_without_runner_creates_nothing(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    response = client.post(epic_url(epic, "/technical/start"))
    assert response.status_code == 409 and response.json()["code"] == "runner_offline"
    body = client.get(epic_url(epic)).json()
    assert body["technical_conversation_id"] is None and body["open_round"] is None


def empty_stage_with_agents(client: TestClient, scope: str, agents: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A project whose `scope` stage was emptied, with its agents named in `agents` set to the given
    fields (created when missing)."""
    from sqlalchemy import select

    from app.models import Agent

    project = make_project(client)
    assert client.put(f"/api/v1/projects/{project['id']}/pipeline", json={scope: []}).status_code == 200
    pid = uuid.UUID(project["id"])

    async def adjust(session: AsyncSession) -> None:
        for name, fields in agents.items():
            agent = await session.scalar(select(Agent).where(Agent.project_id == pid, Agent.name == name))
            if agent is None:
                agent = Agent(project_id=pid, name=name, description="", prompt="Meu prompt", skills=[])
                session.add(agent)
            for key, value in fields.items():
                setattr(agent, key, value)

    run_db(adjust)
    return project


def test_first_use_of_an_empty_stage_links_the_default_again(client: TestClient) -> None:
    project = empty_stage_with_agents(client, "technical", {})
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        start(client, epic)
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
    assert dispatch["step"]["name"] == "Arquiteto técnico"
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [s["agent"]["name"] for s in pipeline["technical"]] == ["Arquiteto técnico"]


def test_an_incompatible_architect_gets_the_default_under_the_fallback_name(client: TestClient) -> None:
    project = empty_stage_with_agents(client, "technical", {"Arquiteto técnico": {"can_write": True}})
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        start(client, epic)
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
    assert dispatch["step"]["name"] == "Arquiteto técnico (padrão)" and not dispatch["step"]["can_write"]
    agents = {a["name"]: a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()}
    assert agents["Arquiteto técnico"]["can_write"] is True
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [s["agent"]["name"] for s in pipeline["technical"]] == ["Arquiteto técnico (padrão)"]


def test_without_a_usable_name_the_start_is_refused(client: TestClient) -> None:
    project = empty_stage_with_agents(
        client,
        "technical",
        {"Arquiteto técnico": {"can_write": True}, "Arquiteto técnico (padrão)": {"command": "make chat"}},
    )
    epic = make_epic(client, project["id"])
    with runner_online(client, project):
        refused = client.post(epic_url(epic, "/technical/start"))
    assert refused.status_code == 409 and refused.json()["code"] == "discover_agent_missing"
    assert "refinamento técnico" in refused.json()["detail"]
    assert client.get(f"/api/v1/projects/{project['id']}/pipeline").json()["technical"] == []


def test_chat_and_close_produce_the_decisions(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        sent = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Use OAuth"})
        assert sent.status_code == 202, sent.text
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        # Product-only operations are refused on the technical conversation.
        assert client.post(f"/api/v1/ideas/{idea['id']}/close").json()["code"] == "technical_conversation"
        assert client.post(f"/api/v1/ideas/{idea['id']}/discard").json()["code"] == "technical_conversation"

        closing = client.post(epic_url(epic, "/technical/close"))
        assert closing.status_code == 202, closing.text
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        assert dispatch["kind"] == "tech_close" and dispatch["message"] == TECH_CLOSE_INSTRUCTION
        finish_discover_turn(client, idea, DECISIONS, runner=runner)

    body = client.get(epic_url(epic)).json()
    assert body["technical_summary"] == DECISIONS["summary"]
    assert body["technical_revision"] == 1 and body["open_round"] is None
    assert [d["key"] for d in body["decisions"]] == ["D1", "D2"]
    assert {d["review_state"] for d in body["decisions"]} == {"approved"}
    first, second = body["decisions"]
    assert first["current"]["version"] == 1 and first["previous"] is None and first["versions_count"] == 1
    assert first["current"]["adr"] == "# ADR 1" and first["current"]["requirement_refs"] == ["RF-01"]
    assert second["current"]["cross_cutting"] and second["current"]["adr"] is None
    status = conversation(client, epic)["messages"][-1]
    assert (status["kind"], status["body"]) == ("prd_status", "Decisões técnicas geradas")

    versions = client.get(epic_url(epic, "/decisions/d2/versions"))
    assert versions.status_code == 200 and [v["title"] for v in versions.json()] == ["Logs estruturados"]
    assert client.get(epic_url(epic, "/decisions/D9/versions")).status_code == 404


def test_messages_need_an_open_round(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        client.post(epic_url(epic, "/technical/close"))
        sync_runner(runner)
        finish_discover_turn(client, idea, DECISIONS, runner=runner)
        late = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais uma"})
        closing = client.post(epic_url(epic, "/technical/close"))
    assert late.status_code == 409 and late.json()["code"] == "round_not_open"
    assert closing.status_code == 409 and closing.json()["code"] == "round_not_open"


def test_invalid_close_reply_keeps_the_round_open(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        client.post(epic_url(epic, "/technical/close"))
        sync_runner(runner)
        no_summary = {**DECISIONS, "summary": ""}
        finished = finish_discover_turn(client, idea, json.dumps(no_summary), runner=runner)

    assert [m["kind"] for m in finished["messages"][-2:]] == ["prd_status", "error"]
    assert finished["messages"][-2]["body"] == "Falha ao gerar as decisões técnicas"
    assert "resumo" in finished["messages"][-1]["body"]
    body = client.get(epic_url(epic)).json()
    assert body["open_round"] is not None and body["decisions"] == [] and body["technical_revision"] == 0


def test_cancel_uses_the_discover_route(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project):
        idea = conversation(client, start(client, epic))
        response = client.post(f"/api/v1/ideas/{idea['id']}/turns/{idea['active_turn']['id']}/cancel")
    assert response.status_code == 200 and response.json()["active_turn"] is None


def test_start_only_while_planning(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])

    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.status = EpicStatus.EXECUTING

    run_db(work)
    with runner_online(client, project):
        response = client.post(epic_url(epic, "/technical/start"))
    assert response.status_code == 409 and response.json()["code"] == "epic_state"


# ---------- review rounds and approval (US3) ----------

THREE: dict[str, Any] = {
    "type": "decisions",
    "summary": "## Arquitetura",
    "decisions": [
        {"title": f"Decisão {n}", "description": f"Descrição {n}", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}
        for n in (1, 2, 3)
    ],
}


def refined_epic(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """An epic whose initial round closed with decisions D1, D2 and D3 (revision 1), and its conversation."""
    epic = make_epic(client, project["id"])
    idea = conversation(client, start(client, epic))
    finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
    assert client.post(epic_url(epic, "/technical/close")).status_code == 202
    sync_runner(runner)
    finish_discover_turn(client, idea, THREE, runner=runner)
    body = client.get(epic_url(epic)).json()
    assert body["technical_revision"] == 1
    return body, idea


def review(client: TestClient, epic: dict[str, Any], items: list[dict[str, Any]], revision: int = 1) -> Any:
    return client.post(epic_url(epic, "/technical/review"), json={"revision": revision, "items": items})


def close_with(client: TestClient, epic: dict[str, Any], idea: dict[str, Any], runner: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
    assert client.post(epic_url(epic, "/technical/close")).status_code == 202
    sync_runner(runner)
    finish_discover_turn(client, idea, envelope, runner=runner)
    body: dict[str, Any] = client.get(epic_url(epic)).json()
    return body


def changed(key: str, title: str) -> dict[str, Any]:
    return {"key": key, "title": title, "description": "nova", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}


def test_review_opens_a_scoped_round(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        response = review(client, epic, [{"key": "d1", "comment": "E o refresh?"}, {"key": "D3"}])
        assert response.status_code == 202, response.text
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        scope_message = conversation(client, epic)["messages"][-1]

    body = response.json()
    assert body["open_round"]["kind"] == "review" and body["open_round"]["seq"] == 2
    assert body["open_round"]["scope"] == [{"key": "D1", "comment": "E o refresh?"}, {"key": "D3", "comment": None}]
    states = {d["key"]: (d["review_state"], d["review_comment"]) for d in body["decisions"]}
    assert states == {"D1": ("review", "E o refresh?"), "D2": ("approved", None), "D3": ("review", None)}
    assert (scope_message["author"], scope_message["kind"]) == ("system", "review_scope")
    assert scope_message["payload"]["items"] == body["open_round"]["scope"]
    assert dispatch["kind"] == "chat" and dispatch["message"].startswith("Rodada de revisão: D1, D3")
    assert dispatch["context"]["review_scope"] == body["open_round"]["scope"]


@pytest.mark.parametrize(
    ("items", "revision", "status", "code"),
    [
        ([], 1, 422, None),  # schema errors carry no domain code
        ([{"key": "D9"}], 1, 422, "validation_error"),
        ([{"key": "D1"}, {"key": "d1"}], 1, 422, "validation_error"),
        ([{"key": "D1"}], 0, 409, "technical_changed"),
    ],
)
def test_invalid_review_requests(
    client: TestClient, items: list[dict[str, Any]], revision: int, status: int, code: str
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        response = review(client, epic, items, revision)
    assert response.status_code == status and response.json().get("code") == code


def test_review_needs_no_open_round_nor_running_turn(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        # The review round is open and its first turn is running.
        again = review(client, epic, [{"key": "D2"}])
    assert again.status_code == 409 and again.json()["code"] == "round_open"


def test_review_round_versions_only_what_changed(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert review(client, epic, [{"key": "D1", "comment": "Rever"}, {"key": "D2"}]).status_code == 202
        sync_runner(runner)
        body = close_with(
            client,
            epic,
            idea,
            runner,
            {
                "type": "decisions",
                "decisions": [
                    changed("D1", "Decisão 1 revisada"),
                    changed("D3", "Decisão 3 impactada"),
                    {**changed("D9", "Decisão nova"), "requirement_refs": [], "cross_cutting": True},
                ],
                "removed": ["D2"],
            },
        )

    assert body["technical_revision"] == 2 and body["open_round"] is None
    assert body["technical_summary"] == "## Arquitetura"  # optional in a review round: kept
    assert body["last_round"]["seq"] == 2 and body["last_round"]["changed_outside_scope"] == ["D3"]
    by_key = {d["key"]: d for d in body["decisions"]}
    assert list(by_key) == ["D1", "D3", "D4"]  # D2 removed; the new one takes the next free key
    assert by_key["D1"]["current"]["title"] == "Decisão 1 revisada" and by_key["D1"]["current"]["version"] == 2
    assert by_key["D1"]["previous"]["title"] == "Decisão 1" and by_key["D1"]["changed_in_round_seq"] is None
    assert by_key["D3"]["current"]["version"] == 2 and by_key["D3"]["changed_in_round_seq"] == 2
    assert by_key["D4"]["current"]["version"] == 1 and by_key["D4"]["current"]["cross_cutting"]
    assert {(d["review_state"], d["review_comment"]) for d in body["decisions"]} == {("approved", None)}
    # The removed decision keeps its history.
    assert [v["title"] for v in client.get(epic_url(epic, "/decisions/D2/versions")).json()] == ["Decisão 2"]


def round_snapshots(epic: dict[str, Any]) -> dict[int, str | None]:
    """The summary each active round of the epic closed with, by seq."""
    from app.models import TechRound

    async def work(session: AsyncSession) -> dict[int, str | None]:
        rows = await session.execute(
            select(TechRound.seq, TechRound.summary_snapshot).where(
                TechRound.epic_id == uuid.UUID(epic["id"]), TechRound.archived_at.is_(None)
            )
        )
        return {seq: snapshot for seq, snapshot in rows.all()}

    return run_db(work)


def test_closing_a_round_keeps_its_summary(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert round_snapshots(epic) == {1: "## Arquitetura"}
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        sync_runner(runner)
        assert round_snapshots(epic) == {1: "## Arquitetura", 2: None}  # open: nothing yet
        close_with(client, epic, idea, runner, {"type": "decisions", "summary": "## Nova", "decisions": []})
        assert review(client, epic, [{"key": "D1"}], revision=2).status_code == 202
        sync_runner(runner)
        # A review round without a summary keeps the current one.
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": []})

    assert round_snapshots(epic) == {1: "## Arquitetura", 2: "## Nova", 3: "## Nova"}


def test_review_close_removing_an_unknown_decision_fails(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        review(client, epic, [{"key": "D1"}])
        sync_runner(runner)
        body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [], "removed": ["D7"]})
    assert body["open_round"] is not None and body["technical_revision"] == 1


def approve(client: TestClient, epic: dict[str, Any], revision: int = 1, board_id: str | None = None) -> Any:
    board = board_id or default_board(client, epic["project_id"])["id"]
    return client.post(epic_url(epic, "/approve"), json={"revision": revision, "board_id": board})


def test_approve_records_the_gate_and_starts_preparing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import epic_execution

    prepared: list[tuple[str, uuid.UUID | None]] = []

    async def fake_start(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
        prepared.append((str(epic.id), requested_by))

    monkeypatch.setattr(epic_execution, "start_preparation", fake_start)
    project = make_project(client)
    other = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert other.status_code == 201, other.text
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
    response = approve(client, epic, board_id=other.json()["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "preparing"
    assert body["approved_at"] is not None and body["approved_by"] == ADMIN_LOGIN
    assert body["approved_revision"] == 1 and body["target_board_id"] == other.json()["id"]
    # The preparation runs on the approver's runners (D1).
    assert prepared == [(epic["id"], get_user().id)]


def test_approve_refusals(client: TestClient) -> None:
    project = make_project(client)
    fresh = make_epic(client, project["id"])
    assert approve(client, fresh, revision=0).json()["code"] == "epic_state"
    foreign = default_board(client, make_project(client, name="Other")["id"])
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic, revision=0).json()["code"] == "technical_changed"
        assert approve(client, epic, board_id=foreign["id"]).status_code == 404
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        assert approve(client, epic).json()["code"] == "round_open"


def test_review_after_approval_invalidates_it_and_keeps_cards(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        cards = make_epic_cards(client, project["id"], epic["id"], ["Login"])

        # Preparing (US4) ends with the epic executing its cards.
        async def executing(session: AsyncSession) -> None:
            row = await session.get(Epic, uuid.UUID(epic["id"]))
            assert row is not None
            row.status = EpicStatus.EXECUTING

        run_db(executing)
        response = review(client, epic, [{"key": "D2", "comment": "Mudou"}])

    body = response.json()
    assert response.status_code == 202, response.text
    assert body["status"] == "planning"
    assert (body["approved_at"], body["approved_by"], body["approved_revision"]) == (None, None, None)
    task_cards = [c for c in body["cards"] if c["type"] != "epic"]
    assert [c["id"] for c in task_cards] == [cards[0]["id"]]
    assert task_cards[0]["column"] == cards[0]["column"] and body["target_board_id"] is not None


# ---------- complement round (AD-506) ----------


def complement(client: TestClient, epic: dict[str, Any], objective: Any = "Cobrir o módulo de relatórios") -> Any:
    return client.post(epic_url(epic, "/technical/complement"), json={"objective": objective})


def set_epic(epic: dict[str, Any], **fields: Any) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        for name, value in fields.items():
            setattr(row, name, value)

    run_db(work)


@pytest.mark.parametrize("status", [EpicStatus.PLANNING, EpicStatus.PREPARE_FAILED, EpicStatus.EXECUTING])
def test_complement_opens_an_additive_round(
    client: TestClient, status: EpicStatus, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        # Approving starts the preparation job; the epic reaches these statuses once it has ended.
        set_epic(epic, status=status, job_id=None, job_queued_at=None, waiting_clone_at=None, job_action=None)
        before = client.get(epic_url(epic)).json()
        with caplog.at_level("INFO"):
            response = complement(client, epic, "  Cobrir o módulo de relatórios  ")
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        first = conversation(client, epic)["messages"][-1]

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["open_round"]["kind"] == "complement" and body["open_round"]["seq"] == 2
    assert body["open_round"]["objective"] == "Cobrir o módulo de relatórios"
    assert body["open_round"]["scope"] == [] and body["open_round"]["cancelled_at"] is None
    assert body["status"] == status.value
    assert (body["approved_at"], body["approved_revision"]) == (before["approved_at"], before["approved_revision"])
    assert {d["key"]: d["review_state"] for d in body["decisions"]} == {"D1": "approved", "D2": "approved", "D3": "approved"}
    assert (first["author"], first["kind"]) == ("system", "text")
    assert "Cobrir o módulo de relatórios" in first["body"] and dispatch["message"] == first["body"]
    events = [r for r in caplog.records if getattr(r, "event", None) == "epic_complement_opened"]
    assert len(events) == 1
    assert (events[0].epic_id, events[0].project_id, events[0].round_seq, events[0].status) == (
        epic["id"],
        epic["project_id"],
        2,
        status.value,
    )


@pytest.mark.parametrize("objective", ["", "   \n ", "x" * 2001, None])
def test_complement_requires_a_valid_objective(client: TestClient, objective: Any) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        response = complement(client, epic, objective)
        body = client.get(epic_url(epic)).json()
    assert response.status_code == 422, response.text
    assert body["open_round"] is None


def test_complement_accepts_the_longest_objective(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        response = complement(client, epic, "x" * 2000)
    assert response.status_code == 202, response.text


def hold_the_turn(idea: dict[str, Any]) -> None:
    """Marks the conversation as answering, with no round open."""
    from app.models import DiscoverIdea, DiscoverTurn

    async def work(session: AsyncSession) -> None:
        row = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert row is not None
        turn_id = await session.scalar(select(DiscoverTurn.id).where(DiscoverTurn.idea_id == row.id).limit(1))
        assert turn_id is not None
        row.active_turn_id = turn_id

    run_db(work)


@pytest.mark.parametrize(
    ("blocker", "code"),
    [
        ("archived", "epic_archived"),
        ("completed", "epic_state"),
        ("product_review", "product_in_review"),
        ("job", "epic_state"),
        ("job_action", "epic_state"),
        ("job_queued_at", "epic_state"),
        ("waiting_clone_at", "epic_state"),
        ("round_open", "round_open"),
        ("turn_running", "turn_in_progress"),
    ],
)
def test_complement_is_blocked(client: TestClient, blocker: str, code: str) -> None:
    from app.models.mixins import utcnow

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        if blocker == "archived":
            set_epic(epic, archived_at=utcnow(), archived_by="admin", archive_reason="teste")
        elif blocker == "completed":
            set_epic(epic, status=EpicStatus.COMPLETED)
        elif blocker == "product_review":
            set_product_review(epic)
        elif blocker == "job":
            set_epic(epic, job_id=uuid.uuid4())
        elif blocker == "job_action":
            set_epic(epic, job_action="comment_adrs")
        elif blocker == "job_queued_at":
            set_epic(epic, job_queued_at=utcnow())
        elif blocker == "waiting_clone_at":
            set_epic(epic, waiting_clone_at=utcnow())
        elif blocker == "round_open":
            assert review(client, epic, [{"key": "D1"}]).status_code == 202
            finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        else:
            hold_the_turn(idea)
        response = complement(client, epic)
        rounds = client.get(epic_url(epic)).json()["open_round"]
    assert response.status_code == 409, response.text
    assert response.json()["code"] == code
    assert (rounds is not None) == (blocker == "round_open")


def test_closing_a_complement_round_does_not_flag_changes_outside_scope(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        sync_runner(runner)
        body = close_with(
            client, epic, idea, runner, {"type": "decisions", "decisions": [changed("D1", "Decisão 1 ajustada")]}
        )
    assert body["open_round"] is None and body["last_round"]["kind"] == "complement"
    assert body["last_round"]["changed_outside_scope"] == []
    by_key = {d["key"]: d for d in body["decisions"]}
    assert by_key["D1"]["current"]["version"] == 2 and by_key["D1"]["changed_in_round_seq"] is None


def test_complement_needs_decisions(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        response = complement(client, epic)
    assert response.status_code == 409, response.text


def mark_for_review(epic: dict[str, Any], key: str) -> None:
    from app.models import DecisionReviewState, TechDecision

    async def work(session: AsyncSession) -> None:
        row = await session.scalar(
            select(TechDecision).where(TechDecision.epic_id == uuid.UUID(epic["id"]), TechDecision.key == key)
        )
        assert row is not None
        row.review_state = DecisionReviewState.REVIEW

    run_db(work)


def test_complement_turn_context_tells_the_round_and_what_was_approved(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        set_epic(
            epic, status=EpicStatus.EXECUTING, job_id=None, job_queued_at=None, waiting_clone_at=None, job_action=None
        )
        mark_for_review(epic, "D3")
        assert complement(client, epic).status_code == 202
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")

    context = dispatch["context"]
    assert context["round_kind"] == "complement" and context["objective"] == "Cobrir o módulo de relatórios"
    assert {d["key"]: d["approved"] for d in context["decisions"]} == {"D1": True, "D2": True, "D3": False}
    assert "review_scope" not in context


def test_initial_turn_context_has_no_approved_decision(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        start(client, epic)
        context = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")["context"]
    assert context["round_kind"] == "initial" and context["objective"] is None
    assert all(d["approved"] is False for d in context["decisions"])


def test_closing_a_complement_round_sends_its_own_instruction(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH" and m["kind"] == "tech_close")
    assert dispatch["message"] == TECH_COMPLEMENT_CLOSE_INSTRUCTION != TECH_CLOSE_INSTRUCTION


def cancel_complement(client: TestClient, epic: dict[str, Any]) -> Any:
    return client.post(epic_url(epic, "/technical/complement/cancel"))


def round_rows(epic: dict[str, Any]) -> list[Any]:
    from app.models import TechRound

    async def work(session: AsyncSession) -> list[Any]:
        rows = (
            await session.scalars(
                select(TechRound).where(TechRound.epic_id == uuid.UUID(epic["id"])).order_by(TechRound.started_at)
            )
        ).all()
        return [(r.seq, r.kind.value, r.closed_at, r.cancelled_at, r.archived_at, r.scope) for r in rows]

    return run_db(work)


def version_count(epic: dict[str, Any]) -> int:
    from app.models import TechDecisionVersion

    async def work(session: AsyncSession) -> int:
        total = await session.scalar(
            select(func.count())
            .select_from(TechDecisionVersion)
            .where(TechDecisionVersion.round_id.is_not(None))
        )
        return int(total or 0)

    return run_db(work)


@pytest.mark.parametrize("active_turn", [True, False])
def test_cancel_complement_archives_the_round_and_keeps_the_approval(
    client: TestClient, active_turn: bool, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        set_epic(epic, status=EpicStatus.EXECUTING, job_id=None, job_queued_at=None, waiting_clone_at=None, job_action=None)
        before = client.get(epic_url(epic)).json()
        versions_before = version_count(epic)
        assert complement(client, epic).status_code == 202
        sync_runner(runner)
        if not active_turn:
            finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        with caplog.at_level("INFO"):
            response = cancel_complement(client, epic)
        sent = [m["type"] for m in sync_runner(runner)]
        after = conversation(client, epic)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["open_round"] is None and body["status"] == "executing"
    assert (body["approved_at"], body["approved_revision"], body["technical_revision"]) == (
        before["approved_at"],
        before["approved_revision"],
        before["technical_revision"],
    )
    assert {d["key"]: d["review_state"] for d in body["decisions"]} == {"D1": "approved", "D2": "approved", "D3": "approved"}
    assert version_count(epic) == versions_before
    seq, kind, closed_at, cancelled_at, archived_at, _ = round_rows(epic)[-1]
    assert (seq, kind) == (2, "complement")
    assert closed_at is not None and cancelled_at is not None and archived_at is not None
    assert after["active_turn"] is None
    last = after["messages"][-1]
    assert (last["author"], last["kind"], last["body"]) == ("system", "text", "Rodada complementar cancelada")
    assert last["payload"] == {"round_seq": 2, "cancelled": True}
    assert ("JOB_CANCEL" in sent) == active_turn
    events = [r for r in caplog.records if getattr(r, "event", None) == "epic_complement_cancelled"]
    assert len(events) == 1
    assert (events[0].round_seq, events[0].had_active_turn) == (2, active_turn)


def test_cancel_complement_restores_the_keys_in_review(client: TestClient) -> None:
    from app.models import TechRound

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        mark_for_review(epic, "D1")

        async def scope_it(session: AsyncSession) -> None:
            row = await session.scalar(select(TechRound).where(TechRound.epic_id == uuid.UUID(epic["id"]), TechRound.seq == 2))
            assert row is not None
            row.scope = [{"key": "D1", "comment": "ajustar"}]

        run_db(scope_it)
        response = cancel_complement(client, epic)

    assert response.status_code == 200, response.text
    assert {d["key"]: d["review_state"] for d in response.json()["decisions"]} == {
        "D1": "approved",
        "D2": "approved",
        "D3": "approved",
    }


def test_after_cancelling_a_complement_the_next_round_keeps_seq_and_revision_aligned(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        assert cancel_complement(client, epic).status_code == 200
        assert complement(client, epic, "Outro objetivo").status_code == 202
        sync_runner(runner)
        body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [changed("D1", "Ajustada")]})

    assert body["technical_revision"] == 2 and body["last_round"]["seq"] == 2
    assert [(r[0], r[3] is not None, r[4] is not None) for r in round_rows(epic)] == [
        (1, False, False),
        (2, True, True),
        (2, False, False),
    ]


@pytest.mark.parametrize("opened", ["none", "review"])
def test_cancel_complement_only_takes_an_open_complement_round(client: TestClient, opened: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        if opened == "review":
            assert review(client, epic, [{"key": "D1"}]).status_code == 202
        response = cancel_complement(client, epic)
        body = client.get(epic_url(epic)).json()
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "round_not_open"
    assert (body["open_round"] is not None) == (opened == "review")


# ---------- archived technical epic (recomeçar conversas, D8) ----------


def archive_rows(epic: dict[str, Any]) -> None:
    """Archives the epic's technical conversation, rounds, decisions and versions, as a reconfirmed PRD does."""
    from sqlalchemy import update

    from app.models import DiscoverIdea, IdeaKind, TechDecision, TechDecisionVersion, TechRound
    from app.models.mixins import utcnow

    epic_id = uuid.UUID(epic["id"])

    async def work(session: AsyncSession) -> None:
        now = utcnow()
        decisions = select(TechDecision.id).where(TechDecision.epic_id == epic_id)
        await session.execute(
            update(TechDecisionVersion).where(TechDecisionVersion.decision_id.in_(decisions)).values(archived_at=now)
        )
        await session.execute(update(TechDecision).where(TechDecision.epic_id == epic_id).values(archived_at=now))
        await session.execute(update(TechRound).where(TechRound.epic_id == epic_id).values(archived_at=now))
        await session.execute(
            update(DiscoverIdea)
            .where(DiscoverIdea.epic_id == epic_id, DiscoverIdea.kind == IdeaKind.TECHNICAL)
            .values(archived_at=now)
        )

    run_db(work)


def test_archived_technical_epic_is_out_of_every_read(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        archive_rows(epic)
        body = client.get(epic_url(epic)).json()
        # Not started anymore: the epic can start a new technical conversation, from a new initial round.
        restarted = start(client, epic)

    assert body["technical_conversation_id"] is None
    assert body["open_round"] is None and body["last_round"] is None and body["decisions"] == []
    assert body["technical_revision"] == 1  # never goes back
    assert client.get(epic_url(epic, "/decisions/D1/versions")).status_code == 404
    assert restarted["technical_conversation_id"] not in (None, body["technical_conversation_id"])
    assert restarted["open_round"]["kind"] == "initial" and restarted["decisions"] == []


def test_approve_needs_active_decisions(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        archive_rows(epic)
    # The revision still matches, but nothing active was refined.
    response = approve(client, epic, revision=1)
    assert response.status_code == 409 and response.json()["code"] == "epic_state"


# ---------- reconfirming the PRD of a reopened product (recomeçar conversas, D7/D8) ----------

NEW_PRD = {"title": "Login GitHub v2", "objective": "Entrar com GitHub e GitLab", "prd": "# PRD v2"}


def reopen_product(epic: dict[str, Any], *, in_review: bool = True) -> str:
    """The epic's product idea back in refinement with a new draft, as reopening the product leaves it
    (the reopening card sets `product_review_at`). Returns the idea id."""
    from app.models import DiscoverIdea, IdeaStatus
    from app.models.mixins import utcnow

    epic_id = uuid.UUID(epic["id"])

    async def work(session: AsyncSession) -> str:
        idea = DiscoverIdea(
            project_id=uuid.UUID(epic["project_id"]),
            title="Login",
            initial_text="Login",
            status=IdeaStatus.REFINING,
            epic_id=epic_id,
            draft_title=NEW_PRD["title"],
            draft_objective=NEW_PRD["objective"],
            draft_prd=NEW_PRD["prd"],
            drafted_at=utcnow(),
        )
        session.add(idea)
        row = await session.get(Epic, epic_id)
        assert row is not None
        row.product_review_at = utcnow() if in_review else None
        await session.flush()
        return str(idea.id)

    return run_db(work)


def confirm(client: TestClient, idea_id: str) -> Any:
    return client.post(f"/api/v1/ideas/{idea_id}/confirm", json=NEW_PRD)


def technical_rows(epic: dict[str, Any]) -> dict[str, list[bool]]:
    """Whether each technical row of the epic is archived, per table."""
    from app.models import DiscoverIdea, IdeaKind, TechDecision, TechDecisionVersion, TechRound

    epic_id = uuid.UUID(epic["id"])

    async def work(session: AsyncSession) -> dict[str, list[bool]]:
        decisions = select(TechDecision.id).where(TechDecision.epic_id == epic_id)
        queries = {
            "ideas": select(DiscoverIdea.archived_at).where(
                DiscoverIdea.epic_id == epic_id, DiscoverIdea.kind == IdeaKind.TECHNICAL
            ),
            "rounds": select(TechRound.archived_at).where(TechRound.epic_id == epic_id),
            "decisions": select(TechDecision.archived_at).where(TechDecision.epic_id == epic_id),
            "versions": select(TechDecisionVersion.archived_at).where(TechDecisionVersion.decision_id.in_(decisions)),
        }
        return {name: sorted(at is not None for at in await session.scalars(q)) for name, q in queries.items()}

    return run_db(work)


def test_reconfirm_replaces_the_prd_and_archives_the_technical_epic(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        idea_id = reopen_product(epic)
        response = confirm(client, idea_id)
        body = client.get(epic_url(epic)).json()

    assert response.status_code == 201, response.text
    assert response.json()["epic_id"] == epic["id"]  # the same epic (RF-11)
    assert response.json()["idea"]["status"] == "closed"
    assert (body["title"], body["objective"], body["prd"]) == tuple(NEW_PRD.values())
    assert body["prd_approved_at"] != epic["prd_approved_at"] and body["prd_approved_by"] == ADMIN_LOGIN
    assert body["status"] == "planning"
    assert (body["approved_at"], body["approved_by"], body["approved_revision"]) == (None, None, None)
    assert body["target_board_id"] == default_board(client, project["id"])["id"]
    assert sum(1 for c in body["cards"] if c["type"] == "epic") == 1
    assert body["source_idea_id"] == idea_id
    # Técnico não iniciado (CA-09), with the revision kept.
    assert body["technical_conversation_id"] is None and body["technical_summary"] is None
    assert body["open_round"] is None and body["last_round"] is None and body["decisions"] == []
    assert body["technical_revision"] == 1
    # Archived, not deleted (RNF-01).
    assert technical_rows(epic) == {
        "ideas": [True],
        "rounds": [True],
        "decisions": [True, True, True],
        "versions": [True, True, True],
    }

    async def product_review(session: AsyncSession) -> Any:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        return row.product_review_at

    assert run_db(product_review) is None


def test_after_reconfirming_the_technical_refinement_starts_over(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, old_idea = refined_epic(client, project, runner)
        assert confirm(client, reopen_product(epic)).status_code == 201
        # A new conversation for the same epic, next to the archived one (RNF-04).
        started = start(client, epic)
        idea = conversation(client, epic)
        assert idea["id"] != old_idea["id"]
        # The new initial round follows the revision: round seq n still closes as revision n.
        assert started["open_round"]["seq"] == 2 and started["open_round"]["kind"] == "initial"
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        assert dispatch["context"]["prd"] == NEW_PRD["prd"] and dispatch["context"]["decisions"] == []
        body = close_with(client, epic, idea, runner, THREE)

    assert body["technical_revision"] == 2 and body["last_round"]["seq"] == 2
    assert [d["key"] for d in body["decisions"]] == ["D1", "D2", "D3"]
    assert all(d["versions_count"] == 1 for d in body["decisions"])
    assert approve(client, epic, revision=1).json()["code"] == "technical_changed"
    assert approve(client, epic, revision=2).status_code == 200


def test_reconfirm_closes_an_open_round(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert confirm(client, reopen_product(epic)).status_code == 201
        restarted = start(client, epic)

    assert technical_rows(epic)["rounds"] == [False, True]
    assert restarted["open_round"]["seq"] == 1 and restarted["open_round"]["closed_at"] is None


def test_reconfirm_refusals(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        idea_id = reopen_product(epic, in_review=False)
        not_in_review = confirm(client, idea_id)

        async def mark_review(session: AsyncSession) -> None:
            from app.models.mixins import utcnow

            row = await session.get(Epic, uuid.UUID(epic["id"]))
            assert row is not None
            row.product_review_at = utcnow()

        # The technical agent is still answering the review round's first turn (opened before the product
        # went into review, which blocks new rounds).
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        run_db(mark_review)
        busy = confirm(client, idea_id)
        body = client.get(epic_url(epic)).json()

    assert not_in_review.status_code == 409 and not_in_review.json()["code"] == "epic_state"
    assert busy.status_code == 409 and busy.json()["code"] == "turn_in_progress"
    # Nothing was archived nor replaced.
    assert body["prd"] != NEW_PRD["prd"] and body["technical_conversation_id"] is not None
    assert len(body["decisions"]) == 3 and body["open_round"] is not None
    assert get_idea(client, idea_id)["status"] == "refining"


# ---------- product in review blocks the technical actions and the approval (recomeçar conversas, D6) ----------


def set_product_review(epic: dict[str, Any], in_review: bool = True) -> None:
    """Marks the epic's product as reopened, as restarting its product conversation does."""
    from app.models.mixins import utcnow

    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.product_review_at = utcnow() if in_review else None

    run_db(work)


def test_product_in_review_blocks_start(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    set_product_review(epic)
    with runner_online(client, project):
        response = client.post(epic_url(epic, "/technical/start"))
        body = client.get(epic_url(epic)).json()

    assert response.status_code == 409 and response.json()["code"] == "product_in_review"
    assert body["product_in_review"] is True and body["technical_conversation_id"] is None


def test_product_in_review_blocks_review_and_approval(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        set_product_review(epic)
        reviewing = review(client, epic, [{"key": "D1"}])
        approving = approve(client, epic)
        body = client.get(epic_url(epic)).json()

    for refused in (reviewing, approving):
        assert refused.status_code == 409 and refused.json()["code"] == "product_in_review", refused.text
    assert body["open_round"] is None and body["approved_at"] is None and body["status"] == "planning"


def test_product_in_review_blocks_the_open_round(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        set_product_review(epic)
        message = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais uma"})
        closing = client.post(epic_url(epic, "/technical/close"))
        set_product_review(epic, in_review=False)
        allowed = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais uma"})

    for refused in (message, closing):
        assert refused.status_code == 409 and refused.json()["code"] == "product_in_review", refused.text
    assert allowed.status_code == 202, allowed.text


def test_reconfirm_ends_the_product_review(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        idea_id = reopen_product(epic)
        before = client.get(epic_url(epic)).json()
        assert confirm(client, idea_id).status_code == 201
        after = client.get(epic_url(epic)).json()
        restarted = client.post(epic_url(epic, "/technical/start"))

    assert before["product_in_review"] is True and after["product_in_review"] is False
    assert restarted.status_code == 202, restarted.text


# ---------- reverting rounds when the technical chat restarts (recomeçar conversas, D9) ----------

REVISED: dict[str, Any] = {
    "type": "decisions",
    "summary": "## Nova",
    "decisions": [changed("D1", "Decisão 1 revisada"), changed("D3", "Decisão 3 impactada"), changed("D9", "Decisão nova")],
    "removed": ["D2"],
}


def reviewed_epic(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """An epic with its initial round and a review round closed (revision 2): the review revised D1 (in its
    scope, with D2), impacted D3, created D4 and removed D2."""
    epic, idea = refined_epic(client, project, runner)
    assert review(client, epic, [{"key": "D1", "comment": "Rever"}, {"key": "D2"}]).status_code == 202
    sync_runner(runner)
    body = close_with(client, epic, idea, runner, REVISED)
    assert body["technical_revision"] == 2 and [d["key"] for d in body["decisions"]] == ["D1", "D3", "D4"]
    return body, idea


def revert(epic: dict[str, Any], seq: int) -> None:
    """Reverts the epic's technical refinement to its active round `seq`, as a restart does."""
    from app.models import TechRound
    from app.services import epic_technical

    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        round_ = await session.scalar(
            select(TechRound).where(
                TechRound.epic_id == uuid.UUID(epic["id"]), TechRound.seq == seq, TechRound.archived_at.is_(None)
            )
        )
        assert row is not None and round_ is not None
        await epic_technical.revert_to_round(session, row, round_, None)

    run_db(work)


def approve_in_planning(epic: dict[str, Any]) -> None:
    """Approval fields set on an epic still in planning, to see the revert withdraw them."""
    from app.models.mixins import utcnow

    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.approved_at = utcnow()
        row.approved_revision = row.technical_revision

    run_db(work)


def test_revert_to_the_initial_round_undoes_every_decision(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = reviewed_epic(client, project, runner)
    approve_in_planning(epic)
    revert(epic, 1)
    body = client.get(epic_url(epic)).json()

    # The review round and the versions of both closes are archived: no decision is left (CA-11).
    assert technical_rows(epic) == {
        "ideas": [False],
        "rounds": [False, True],
        "decisions": [True, True, True, True],
        "versions": [True] * 6,
    }
    assert body["decisions"] == [] and body["technical_summary"] is None
    assert body["technical_revision"] == 3 and (body["approved_at"], body["approved_revision"]) == (None, None)
    assert body["open_round"]["kind"] == "initial" and body["open_round"]["closed_at"] is None
    # Round seq n still closes as revision n.
    assert body["open_round"]["seq"] == 4 and body["last_round"] is None
    assert client.get(epic_url(epic, "/decisions/D1/versions")).status_code == 404


def test_revert_to_a_review_round_restores_the_decisions_before_its_close(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = reviewed_epic(client, project, runner)
    revert(epic, 2)
    body = client.get(epic_url(epic)).json()

    # The decision created in the review is gone, the removed one is back (CA-11).
    by_key = {d["key"]: d for d in body["decisions"]}
    assert list(by_key) == ["D1", "D2", "D3"]
    assert {key: (d["current"]["title"], d["current"]["version"]) for key, d in by_key.items()} == {
        "D1": ("Decisão 1", 1),
        "D2": ("Decisão 2", 1),
        "D3": ("Decisão 3", 1),
    }
    assert by_key["D3"]["changed_in_round_seq"] is None
    # The scope is in review again with its original comments.
    states = {key: (d["review_state"], d["review_comment"]) for key, d in by_key.items()}
    assert states == {"D1": ("review", "Rever"), "D2": ("review", None), "D3": ("approved", None)}
    assert body["open_round"]["kind"] == "review" and body["open_round"]["seq"] == 4
    assert body["open_round"]["changed_outside_scope"] == []
    assert body["open_round"]["scope"] == [{"key": "D1", "comment": "Rever"}, {"key": "D2", "comment": None}]
    assert body["technical_summary"] == "## Arquitetura" and body["technical_revision"] == 3
    assert technical_rows(epic)["versions"] == [False, False, False, True, True, True]
    assert [v["title"] for v in client.get(epic_url(epic, "/decisions/D1/versions")).json()] == ["Decisão 1"]
    assert client.get(epic_url(epic, "/decisions/D4/versions")).status_code == 404

    # The reopened round closes again: the next versions reuse the archived numbers.
    with runner_online(client, project) as runner:
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "De novo"}).status_code == 202
        closed = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [changed("D1", "Outra")]})
    by_key = {d["key"]: d for d in closed["decisions"]}
    assert by_key["D1"]["current"]["title"] == "Outra" and by_key["D1"]["current"]["version"] == 2
    assert by_key["D1"]["previous"]["title"] == "Decisão 1" and by_key["D1"]["versions_count"] == 2
    assert closed["technical_revision"] == 4 and closed["last_round"]["seq"] == 4


def test_revert_archives_the_later_rounds(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = reviewed_epic(client, project, runner)
        assert review(client, epic, [{"key": "D4"}], revision=2).status_code == 202
        sync_runner(runner)
        third = {"type": "decisions", "summary": "## Terceira", "decisions": [], "removed": ["D4"]}
        close_with(client, epic, idea, runner, third)
        assert review(client, epic, [{"key": "D1"}], revision=3).status_code == 202
        sync_runner(runner)
    # Round 4 is still open: it is archived closed, so round 2 can reopen.
    revert(epic, 2)
    body = client.get(epic_url(epic)).json()

    assert technical_rows(epic)["rounds"] == [False, False, True, True]
    assert body["open_round"]["seq"] == 5 and body["technical_revision"] == 4
    assert [d["key"] for d in body["decisions"]] == ["D1", "D2", "D3"]
    assert body["technical_summary"] == "## Arquitetura"


def test_revert_to_the_open_round_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert review(client, epic, [{"key": "D1", "comment": "Rever"}]).status_code == 202
        before = client.get(epic_url(epic)).json()
    revert(epic, 2)
    after = client.get(epic_url(epic)).json()
    assert after == before


def restart_url(idea: dict[str, Any], message: dict[str, Any], suffix: str = "restart") -> str:
    return f"/api/v1/ideas/{idea['id']}/messages/{message['id']}/{suffix}"


def agent_replies(client: TestClient, epic: dict[str, Any]) -> list[dict[str, Any]]:
    return [m for m in conversation(client, epic)["messages"] if m["author"] == "agent"]


def test_restart_from_a_closed_review_round_reverts_and_reopens_it(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = reviewed_epic(client, project, runner)
        first, in_review = agent_replies(client, epic)
        preview = client.get(restart_url(idea, in_review, "restart-preview"))
        response = client.post(restart_url(idea, in_review))
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        restarted = conversation(client, epic)
        body = client.get(epic_url(epic)).json()

    assert preview.status_code == 200, preview.text
    impact = preview.json()
    assert (impact["rounds_reverted"], impact["decisions_reverted"]) == ([2], ["D1", "D2", "D3", "D4"])
    assert impact["reopens_product"] is False and impact["draft_discarded"] is False
    assert response.status_code == 202, response.text
    # The review scope the reply answered triggers the new turn, with the reopened round's scope (CA-11).
    assert dispatch["kind"] == "chat" and dispatch["message"].startswith("Rodada de revisão: D1, D2")
    assert dispatch["context"]["review_scope"] == [{"key": "D1", "comment": "Rever"}, {"key": "D2", "comment": None}]
    assert dispatch["session_id"] is None
    assert [d["key"] for d in dispatch["context"]["decisions"]] == ["D1", "D2", "D3"]
    assert dispatch["context"]["technical_summary"] == "## Arquitetura"
    assert restarted["messages"][-1]["kind"] == "review_scope" and restarted["active_turn"] is not None
    assert first["id"] in {m["id"] for m in restarted["messages"]}
    assert body["open_round"]["kind"] == "review" and body["technical_revision"] == 3
    assert [d["key"] for d in body["decisions"]] == ["D1", "D2", "D3"]
    assert technical_rows(epic)["versions"] == [False, False, False, True, True, True]


@pytest.mark.parametrize("suffix", ["restart", "restart-preview"])
def test_restart_from_a_cancelled_complement_round_is_refused(client: TestClient, suffix: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        in_cancelled = agent_replies(client, epic)[-1]
        assert cancel_complement(client, epic).status_code == 200
        before = round_rows(epic)
        response = (
            client.post(restart_url(idea, in_cancelled))
            if suffix == "restart"
            else client.get(restart_url(idea, in_cancelled, suffix))
        )
        after = conversation(client, epic)

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "message_not_restartable"
    assert round_rows(epic) == before and after["active_turn"] is None


def test_restart_still_works_in_the_round_after_a_cancelled_one(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        assert cancel_complement(client, epic).status_code == 200
        assert complement(client, epic, "Outro objetivo").status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        in_next = agent_replies(client, epic)[-1]
        response = client.get(restart_url(idea, in_next, "restart-preview"))
    assert response.status_code == 200, response.text


def test_restart_from_the_initial_round_reverts_every_decision(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = reviewed_epic(client, project, runner)
        first = agent_replies(client, epic)[0]
        impact = client.get(restart_url(idea, first, "restart-preview")).json()
        assert client.post(restart_url(idea, first)).status_code == 202
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        restarted = conversation(client, epic)
        body = client.get(epic_url(epic)).json()

    assert (impact["rounds_reverted"], impact["decisions_reverted"]) == ([1, 2], ["D1", "D2", "D3", "D4"])
    # The conversation's opening triggers the new turn again.
    assert [(m["author"], m["kind"]) for m in restarted["messages"]] == [("system", "text")]
    assert dispatch["message"] == restarted["messages"][0]["body"] and "review_scope" not in dispatch["context"]
    assert body["decisions"] == [] and body["technical_summary"] is None
    assert body["open_round"]["kind"] == "initial" and body["technical_revision"] == 3
    assert technical_rows(epic) == {
        "ideas": [False],
        "rounds": [False, True],
        "decisions": [True] * 4,
        "versions": [True] * 6,
    }


def test_restart_in_the_open_round_reverts_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert review(client, epic, [{"key": "D1"}]).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "E o cache?"}).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        before = client.get(epic_url(epic)).json()
        last = agent_replies(client, epic)[-1]
        impact = client.get(restart_url(idea, last, "restart-preview")).json()
        assert client.post(restart_url(idea, last)).status_code == 202
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        after = client.get(epic_url(epic)).json()

    assert (impact["rounds_reverted"], impact["decisions_reverted"]) == ([], [])
    assert dispatch["message"] == "E o cache?"
    assert after["technical_revision"] == before["technical_revision"] == 1
    assert after["open_round"] == before["open_round"] and after["decisions"] == before["decisions"]


@pytest.mark.parametrize("blocker", ["executing", "product_in_review"])
def test_technical_restart_needs_planning_without_product_in_review(client: TestClient, blocker: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = reviewed_epic(client, project, runner)
        reply = agent_replies(client, epic)[-1]
        if blocker == "product_in_review":
            set_product_review(epic)
        else:

            async def executing(session: AsyncSession) -> None:
                row = await session.get(Epic, uuid.UUID(epic["id"]))
                assert row is not None
                row.status = EpicStatus.EXECUTING

            run_db(executing)
        preview = client.get(restart_url(idea, reply, "restart-preview"))
        response = client.post(restart_url(idea, reply))
        body = client.get(epic_url(epic)).json()

    code = "epic_state" if blocker == "executing" else "product_in_review"
    for refused in (preview, response):
        assert refused.status_code == 409 and refused.json()["code"] == code, refused.text
    # Nothing was reverted (RF-13).
    assert body["technical_revision"] == 2 and body["open_round"] is None
    assert [d["key"] for d in body["decisions"]] == ["D1", "D3", "D4"]
    assert len(agent_replies(client, epic)) == 2


def test_close_round_and_submit_review_archive_active_errors(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        # 1. Failed close_round + cancelled close_round ("Interrompido"), then close_round again.
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, json.dumps({**DECISIONS, "summary": ""}), runner=runner)

        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        running = conversation(client, epic)
        assert client.post(f"/api/v1/ideas/{idea['id']}/turns/{running['active_turn']['id']}/cancel").status_code == 200

        reclosed = client.post(epic_url(epic, "/technical/close"))
        assert reclosed.status_code == 202, reclosed.text
        reread = conversation(client, epic)
        assert [m for m in reread["messages"] if m["kind"] == "error"] == []
        assert [(m["payload"]["status"], m["body"]) for m in reread["messages"] if m["kind"] == "prd_status"] == [
            ("generating", "Gerando decisões técnicas…")
        ]
        sync_runner(runner)
        finish_discover_turn(client, idea, DECISIONS, runner=runner)

        # 2. submit_review archives any active error or failed prd_status while keeping ready.
        async def add_stale_error(session: AsyncSession) -> None:
            uid = uuid.UUID(idea["id"])
            seq = int(
                await session.scalar(
                    select(func.coalesce(func.max(DiscoverMessage.seq), 0)).where(DiscoverMessage.idea_id == uid)
                )
                or 0
            ) + 1
            session.add(
                DiscoverMessage(
                    idea_id=uid,
                    seq=seq,
                    author=DiscoverAuthor.SYSTEM,
                    kind=DiscoverMessageKind.ERROR,
                    body="erro residual",
                )
            )
            session.add(
                DiscoverMessage(
                    idea_id=uid,
                    seq=seq + 1,
                    author=DiscoverAuthor.SYSTEM,
                    kind=DiscoverMessageKind.PRD_STATUS,
                    body="Interrompido",
                    payload={"status": "failed"},
                )
            )

        run_db(add_stale_error)
        review = client.post(
            epic_url(epic, "/technical/review"),
            json={"revision": 1, "items": [{"key": "D1", "comment": "Detalhar contrato"}]},
        )
        assert review.status_code == 202, review.text
        reread_review = conversation(client, epic)
        assert [m for m in reread_review["messages"] if m["kind"] == "error"] == []
        assert [(m["payload"]["status"], m["body"]) for m in reread_review["messages"] if m["kind"] == "prd_status"] == [
            ("ready", "Decisões técnicas geradas")
        ]


def test_technical_precondition_failure_preserves_active_errors(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, json.dumps({**DECISIONS, "summary": ""}), runner=runner)

    # Runner is offline: close_round fails precondition before start_turn and preserves errors.
    offline = client.post(epic_url(epic, "/technical/close"))
    assert offline.status_code == 409 and offline.json()["code"] == "runner_offline"
    assert conversation(client, epic)["messages"] == failed["messages"]


# ---------- impacted repositories (epic 1e9a218d, D9, D10) ----------


_BASE_DECISION = DECISIONS["decisions"][0]


def test_decision_repositories_resolve_alias_slug_folder_and_preserve_versions(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "Backend", "default_branch": "main"},
            {"repo_url": "https://github.com/acme/web", "alias": None, "default_branch": "develop"},
            {"repo_url": "https://github.com/acme/docs", "alias": "Docs", "default_branch": "main"},
        ],
    )
    api_link, web_link, docs_link = project["repositories"]
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        assert first["context"]["repositories"] == [
            {"label": "Backend", "slug": "acme/api", "folder": "api", "base_branch": "main"},
            {"label": "acme/web", "slug": "acme/web", "folder": "web", "base_branch": "develop"},
            {"label": "Docs", "slug": "acme/docs", "folder": "docs", "base_branch": "main"},
        ]
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        initial = {
            "type": "decisions",
            "summary": "## Arquitetura",
            "decisions": [
                {
                    **_BASE_DECISION,
                    "key": "D1",
                    # alias (case-insensitive), slug, folder with trailing slash, duplicate alias
                    "repositories": ["backend", "ACME/WEB", "api/", "BACKEND"],
                },
                {
                    **_BASE_DECISION,
                    "key": "D2",
                    "title": "Padrão de logs",
                    "repositories": [],
                    "cross_cutting": True,
                    "requirement_refs": [],
                },
                {
                    **_BASE_DECISION,
                    "key": "D3",
                    "title": "Sem campo em multi-repo",
                },
            ],
            "removed": [],
        }
        finish_discover_turn(client, idea, json.dumps(initial), runner=runner)

        body = client.get(epic_url(epic)).json()
        by_key = {d["key"]: d for d in body["decisions"]}
        assert by_key["D1"]["current"]["repositories"] == [
            {"id": api_link["id"], "label": "Backend", "unlinked": False},
            {"id": web_link["id"], "label": "acme/web", "unlinked": False},
        ]
        assert by_key["D2"]["current"]["repositories"] == []
        assert by_key["D3"]["current"]["repositories"] == []

        # Review round changes D1 to target only Docs; version 1 keeps api+web.
        assert review(client, epic, [{"key": "D1", "comment": "Mover para docs"}]).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        reviewed = {
            "type": "decisions",
            "summary": "## Arquitetura v2",
            "decisions": [{**_BASE_DECISION, "key": "D1", "repositories": ["docs"]}],
            "removed": [],
        }
        finish_discover_turn(client, idea, json.dumps(reviewed), runner=runner)

    # Unlink web_link directly (simulating a link detached after the epic closed); D1 v1 must mark it as unlinked.
    async def unlink_web(session: AsyncSession) -> None:
        from app.models import ProjectRepository
        from app.models.mixins import utcnow

        row = await session.get(ProjectRepository, uuid.UUID(web_link["id"]))
        assert row is not None
        row.unlinked_at = utcnow()

    run_db(unlink_web)

    versions = client.get(epic_url(epic, "/decisions/D1/versions")).json()
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[0]["repositories"] == [
        {"id": api_link["id"], "label": "Backend", "unlinked": False},
        {"id": web_link["id"], "label": "acme/web", "unlinked": True},
    ]
    assert versions[1]["repositories"] == [{"id": docs_link["id"], "label": "Docs", "unlinked": False}]


def test_decision_repositories_unknown_or_unlinked_fails_atomically(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api", "default_branch": "main"},
            {"repo_url": "https://github.com/acme/old", "alias": "old", "default_branch": "main"},
        ],
    )
    _, old_link = project["repositories"]
    assert client.delete(f"/api/v1/projects/{project['id']}/repositories/{old_link['id']}").status_code == 204

    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        for bad_ref in ("inexistente", "old"):
            assert client.post(epic_url(epic, "/technical/close")).status_code == 202
            sync_runner(runner)
            payload = {
                "type": "decisions",
                "summary": "## Resumo",
                "decisions": [
                    {**_BASE_DECISION, "key": "D1", "repositories": ["api"]},
                    {**_BASE_DECISION, "key": "D2", "repositories": [bad_ref]},
                ],
                "removed": [],
            }
            failed = finish_discover_turn(client, idea, json.dumps(payload), runner=runner)
            expected = f"Resposta de fechamento cita repositório desconhecido: {bad_ref}"
            assert failed["messages"][-1]["kind"] == "error"
            assert expected in failed["messages"][-1]["body"]
            body = client.get(epic_url(epic)).json()
            assert body["open_round"] is not None
            assert body["decisions"] == []


def test_review_decision_repositories_unknown_or_unlinked_fails_atomically(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api", "default_branch": "main"},
            {"repo_url": "https://github.com/acme/old", "alias": "old", "default_branch": "main"},
        ],
    )
    api_link, old_link = project["repositories"]
    assert client.delete(f"/api/v1/projects/{project['id']}/repositories/{old_link['id']}").status_code == 204

    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        initial = {
            "type": "decisions",
            "summary": "## Resumo inicial",
            "decisions": [
                {**_BASE_DECISION, "key": "D1", "title": "Decisão 1", "repositories": ["api"]},
                {**_BASE_DECISION, "key": "D2", "title": "Decisão 2", "repositories": ["api"]},
            ],
            "removed": [],
        }
        finish_discover_turn(client, idea, json.dumps(initial), runner=runner)

        assert review(client, epic, [{"key": "D1", "comment": "Ajustar"}]).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        for bad_ref in ("inexistente", "old"):
            assert client.post(epic_url(epic, "/technical/close")).status_code == 202
            sync_runner(runner)
            payload = {
                "type": "decisions",
                "summary": "## Resumo alterado",
                "decisions": [
                    {**_BASE_DECISION, "key": "D1", "title": "Decisão 1 revisada", "repositories": ["api"]},
                    {**_BASE_DECISION, "key": "D3", "title": "Nova decisão", "repositories": [bad_ref]},
                ],
                "removed": ["D2"],
            }
            failed = finish_discover_turn(client, idea, json.dumps(payload), runner=runner)
            expected = f"Resposta de fechamento cita repositório desconhecido: {bad_ref}"
            assert failed["messages"][-1]["kind"] == "error"
            assert expected in failed["messages"][-1]["body"]

            body = client.get(epic_url(epic)).json()
            assert body["open_round"] is not None
            assert body["technical_summary"] == "## Resumo inicial"
            assert [d["key"] for d in body["decisions"]] == ["D1", "D2"]
            d1, d2 = body["decisions"]
            assert d1["versions_count"] == 1
            assert d1["current"]["version"] == 1
            assert d1["current"]["title"] == "Decisão 1"
            assert d1["current"]["repositories"] == [
                {"id": api_link["id"], "label": api_link["label"], "unlinked": False}
            ]
            assert d2["current"]["version"] == 1
            assert d2["current"]["title"] == "Decisão 2"
            assert [v["version"] for v in client.get(epic_url(epic, "/decisions/D1/versions")).json()] == [1]


def test_single_repo_omitted_repositories_defaults_to_sole_link(client: TestClient) -> None:
    project = make_project(client)
    sole = project["repositories"][0]
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, json.dumps(DECISIONS), runner=runner)

    body = client.get(epic_url(epic)).json()
    assert body["decisions"][0]["current"]["repositories"] == [
        {"id": sole["id"], "label": sole["label"], "unlinked": False}
    ]


def test_tech_close_fallback_invalid_envelope_fails_with_composed_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Epic 3d2a411e (D3/RF-10): TECH_CLOSE under fallback normalizes once with fallback model, then fails."""
    from app.models.discover import DiscoverTurn
    from app.models.enums import DiscoverTurnKind, DiscoverTurnStatus
    from app.services import discover, discover_envelope

    seen_models: list[str | None] = []

    async def fake_normalize(session: Any, output: str, kind: Any, **kwargs: Any) -> Any:
        seen_models.append(kwargs.get("agent_model_identifier"))
        return None

    monkeypatch.setattr(discover_envelope, "normalize_discover_envelope", fake_normalize)

    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(epic_url(epic, "/technical/close")).status_code == 202
        sync_runner(runner)

        async def work(session: AsyncSession) -> DiscoverTurn:
            found = await discover.lock_idea(session, uuid.UUID(idea["id"]))
            turn = await session.scalar(
                select(DiscoverTurn).where(
                    DiscoverTurn.idea_id == found.id,
                    DiscoverTurn.kind == DiscoverTurnKind.TECH_CLOSE,
                    DiscoverTurn.status == DiscoverTurnStatus.RUNNING,
                )
            )
            assert turn is not None
            turn.fallback_info = {
                "status": "success",
                "model": "backup-tech-model",
                "title": "Backup Tech",
                "harness": "agy",
                "primary_error": "API Error: 529 overloaded_error",
            }
            await discover.finish_turn(
                session, found, turn, DiscoverTurnStatus.SUCCEEDED, output="not valid decisions json"
            )
            await session.commit()
            return turn

        turn = run_db(work)

    assert seen_models == ["backup-tech-model"]
    assert turn.status == DiscoverTurnStatus.FAILED
    assert turn.fallback_info is not None
    assert turn.fallback_info["status"] == "failed"
    assert turn.error is not None
    assert "529" in turn.error
    assert "Backup Tech" in turn.error



# ---------- closing a complement round (AD-507) ----------


def approved_complement(
    client: TestClient, project: dict[str, Any], runner: Any, status: EpicStatus = EpicStatus.EXECUTING
) -> tuple[dict[str, Any], dict[str, Any]]:
    """An approved epic (revision 1, D1-D3) in `status` with a complement round (seq 2) open."""
    epic, idea = refined_epic(client, project, runner)
    assert approve(client, epic).status_code == 200
    set_epic(epic, status=status, job_id=None, job_queued_at=None, waiting_clone_at=None, job_action=None)
    assert complement(client, epic).status_code == 202
    sync_runner(runner)
    return epic, idea


def new_decision(title: str) -> dict[str, Any]:
    return {"title": title, "description": "nova", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}


@pytest.mark.parametrize("status", [EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED])
def test_closing_an_additive_complement_keeps_the_approval(
    client: TestClient, status: EpicStatus, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = approved_complement(client, project, runner, status)
        before = client.get(epic_url(epic)).json()
        with caplog.at_level("INFO"):
            body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [new_decision("Nova")]})
    assert body["open_round"] is None and body["technical_revision"] == 2
    assert body["status"] == status.value
    assert (body["approved_at"], body["approved_revision"]) == (before["approved_at"], 1)
    by_key = {d["key"]: d for d in body["decisions"]}
    assert sorted(by_key) == ["D1", "D2", "D3", "D4"]
    assert by_key["D4"]["current"]["version"] == 1 and by_key["D4"]["changed_in_round_seq"] is None
    assert body["last_round"]["changed_outside_scope"] == []
    events = [r for r in caplog.records if getattr(r, "event", None) == "epic_complement_closed"]
    assert len(events) == 1
    assert (events[0].outcome, events[0].new_count, events[0].altered_count, events[0].removed_count) == (
        "additive",
        1,
        0,
        0,
    )


def test_closing_an_empty_complement_keeps_the_round_open(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    from app.services.discover_defaults import COMPLEMENT_EMPTY_TEXT

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = approved_complement(client, project, runner)
        with caplog.at_level("INFO"):
            body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": []})
        messages = conversation(client, epic)["messages"]
    assert body["open_round"] is not None and body["open_round"]["kind"] == "complement"
    assert body["technical_revision"] == 1 and body["approved_revision"] == 1 and body["status"] == "executing"
    status_message = next(m for m in reversed(messages) if m["kind"] == "prd_status")
    assert status_message["payload"] == {"status": "empty"} and status_message["body"] == COMPLEMENT_EMPTY_TEXT
    assert not [m for m in messages if m["kind"] == "error"]
    events = [r for r in caplog.records if getattr(r, "event", None) == "epic_complement_closed"]
    assert [(e.outcome, e.new_count, e.altered_count, e.removed_count) for e in events] == [("empty", 0, 0, 0)]


@pytest.mark.parametrize(
    ("envelope", "changed_keys", "counts"),
    [
        ({"decisions": [changed("D1", "Decisão 1 ajustada"), new_decision("Nova")]}, ["D1"], (1, 1, 0)),
        ({"decisions": [], "removed": ["D2"]}, ["D2"], (0, 0, 1)),
    ],
)
def test_closing_a_complement_that_touches_an_approved_decision_drops_the_approval(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    envelope: dict[str, Any],
    changed_keys: list[str],
    counts: tuple[int, int, int],
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = approved_complement(client, project, runner)
        with caplog.at_level("INFO"):
            body = close_with(client, epic, idea, runner, {"type": "decisions", **envelope})
    assert body["open_round"] is None and body["technical_revision"] == 2
    assert body["status"] == "planning"
    assert (body["approved_at"], body["approved_by"], body["approved_revision"]) == (None, None, None)
    assert body["last_round"]["changed_outside_scope"] == changed_keys
    by_key = {d["key"]: d for d in body["decisions"]}
    for key in changed_keys:
        if key in by_key:
            assert by_key[key]["changed_in_round_seq"] == 2
    untouched = [k for k in ("D1", "D2", "D3") if k not in changed_keys]
    assert all(by_key[k]["changed_in_round_seq"] is None for k in untouched)
    events = [r for r in caplog.records if getattr(r, "event", None) == "epic_complement_closed"]
    assert [(e.outcome, e.new_count, e.altered_count, e.removed_count) for e in events] == [("altered", *counts)]


def test_closing_a_complement_in_planning_without_approval_joins_the_normal_flow(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        assert complement(client, epic).status_code == 202
        sync_runner(runner)
        body = close_with(
            client,
            epic,
            idea,
            runner,
            {"type": "decisions", "decisions": [changed("D1", "Ajustada"), new_decision("Nova")]},
        )
    assert body["status"] == "planning" and body["approved_revision"] is None and body["technical_revision"] == 2
    assert body["last_round"]["changed_outside_scope"] == []
    assert {d["key"]: d["review_state"] for d in body["decisions"]}["D4"] == "approved"


# ---------- confirming novelties and focused adjustment (AD-509) ----------

IDLE = {"job_id": None, "job_queued_at": None, "waiting_clone_at": None, "job_action": None}


def with_pending_decision(
    client: TestClient, project: dict[str, Any], runner: Any, status: EpicStatus = EpicStatus.EXECUTING
) -> tuple[dict[str, Any], dict[str, Any]]:
    """An epic approved at revision 1 whose complement round (revision 2) added D4, not approved yet."""
    epic, idea = refined_epic(client, project, runner)
    assert approve(client, epic).status_code == 200
    set_epic(epic, status=status, **IDLE)
    assert complement(client, epic).status_code == 202
    sync_runner(runner)
    body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [changed("D9", "Nova")]})
    assert body["technical_revision"] == 2 and [d["key"] for d in body["decisions"]] == ["D1", "D2", "D3", "D4"]
    assert (body["status"], body["approved_revision"], body["open_round"]) == (status.value, 1, None)
    return body, idea


def confirm_changes(client: TestClient, epic: dict[str, Any], revision: int = 2) -> Any:
    return client.post(epic_url(epic, "/technical/confirm"), json={"revision": revision})


def opened_events(caplog: pytest.LogCaptureFixture) -> list[Any]:
    return [r for r in caplog.records if getattr(r, "event", None) == "epic_review_opened"]


@pytest.mark.parametrize("status", [EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED])
def test_review_of_only_pending_decisions_opens_a_focused_round_and_keeps_the_approval(
    client: TestClient, status: EpicStatus, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner, status)
        with caplog.at_level("INFO"):
            response = review(client, epic, [{"key": "d4", "comment": "Detalhar"}], revision=2)
        scope_message = conversation(client, epic)["messages"][-1]

    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["status"], body["approved_revision"]) == (status.value, 1)
    assert body["approved_at"] == epic["approved_at"] and body["approved_by"] == epic["approved_by"]
    assert (body["open_round"]["kind"], body["open_round"]["seq"], body["open_round"]["scope"]) == (
        "complement",
        3,
        [{"key": "D4", "comment": "Detalhar"}],
    )
    assert body["open_round"]["objective"] is None
    assert {d["key"]: d["review_state"] for d in body["decisions"]} == {
        "D1": "approved",
        "D2": "approved",
        "D3": "approved",
        "D4": "review",
    }
    assert (scope_message["kind"], scope_message["body"].startswith("Ajuste focado: D4")) == ("review_scope", True)
    assert "já aprovadas não são revisadas" in scope_message["body"]
    [event] = opened_events(caplog)
    assert (event.round_seq, event.after_approval, event.focused) == (3, True, True)


def test_closing_a_focused_round_flags_an_approved_decision_outside_the_scope(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = with_pending_decision(client, project, runner)
        assert review(client, epic, [{"key": "D4", "comment": "Detalhar"}], revision=2).status_code == 202
        sync_runner(runner)
        body = close_with(
            client,
            epic,
            idea,
            runner,
            {"type": "decisions", "decisions": [changed("D4", "Detalhada"), changed("D1", "Mexeu fora")]},
        )

    assert body["last_round"]["kind"] == "complement" and body["last_round"]["changed_outside_scope"] == ["D1"]
    by_key = {d["key"]: d for d in body["decisions"]}
    assert by_key["D1"]["changed_in_round_seq"] == 3 and by_key["D4"]["changed_in_round_seq"] is None


@pytest.mark.parametrize("keys", [["D1"], ["D4", "D1"]])
def test_review_with_an_approved_decision_invalidates_the_approval(
    client: TestClient, keys: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner)
        with caplog.at_level("INFO"):
            response = review(client, epic, [{"key": key} for key in keys], revision=2)
        scope_message = conversation(client, epic)["messages"][-1]

    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["status"], body["approved_at"], body["approved_revision"]) == ("planning", None, None)
    assert (body["open_round"]["kind"], body["open_round"]["seq"]) == ("review", 3)
    assert scope_message["body"].startswith("Rodada de revisão")
    [event] = opened_events(caplog)
    assert (event.after_approval, event.focused) == (True, False)


def test_review_of_a_planning_epic_is_not_after_approval(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        with caplog.at_level("INFO"):
            assert review(client, epic, [{"key": "D1"}]).status_code == 202

    [event] = opened_events(caplog)
    assert (event.after_approval, event.focused) == (False, False)


def test_review_of_a_pending_decision_waits_for_a_running_job(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner)
        set_epic(epic, waiting_clone_at=datetime.now(UTC))
        response = review(client, epic, [{"key": "D4"}], revision=2)

    assert response.status_code == 409
    assert client.get(epic_url(epic)).json()["open_round"] is None


@pytest.mark.parametrize("status", [EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED])
def test_confirm_reapproves_at_the_current_revision(
    client: TestClient, status: EpicStatus, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.services import epic_execution

    prepared: list[uuid.UUID | None] = []

    async def fake_start(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
        prepared.append(requested_by)

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner, status)
        monkeypatch.setattr(epic_execution, "start_preparation", fake_start)
        with caplog.at_level("INFO"):
            response = confirm_changes(client, epic)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["approved_revision"], body["technical_revision"]) == ("preparing", 2, 2)
    assert (body["target_board_id"], body["write_adrs"]) == (epic["target_board_id"], epic["write_adrs"])
    assert len(prepared) == 1
    [event] = [r for r in caplog.records if getattr(r, "event", None) == "epic_changes_confirmed"]
    assert (event.revision, event.new_repository) == (2, True)
    approvals = [r for r in caplog.records if getattr(r, "event", None) == "epic_approved"]
    assert [r.first_approval for r in approvals][-1] is False


def test_confirm_with_a_stale_revision_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner)
        response = confirm_changes(client, epic, revision=1)
        after = client.get(epic_url(epic)).json()

    assert response.status_code == 409 and response.json()["code"] == "technical_changed"
    assert (after["status"], after["approved_revision"]) == ("executing", 1)


def test_confirm_needs_pending_novelties(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic).status_code == 200
        set_epic(epic, status=EpicStatus.EXECUTING, **IDLE)
        response = confirm_changes(client, epic, revision=1)

    assert response.status_code == 409
    assert client.get(epic_url(epic)).json()["status"] == "executing"


@pytest.mark.parametrize("blocker", ["planning", "round", "review", "job", "product"])
def test_confirm_is_blocked(client: TestClient, blocker: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = with_pending_decision(client, project, runner)
        if blocker == "planning":
            set_epic(epic, status=EpicStatus.PLANNING)
        elif blocker == "round":
            assert complement(client, epic).status_code == 202
        elif blocker == "review":
            mark_for_review(epic, "D4")
        elif blocker == "job":
            set_epic(epic, waiting_clone_at=datetime.now(UTC))
        else:
            set_epic(epic, product_review_at=datetime.now(UTC))
        response = confirm_changes(client, epic)

    assert response.status_code == 409, response.text
    assert client.get(epic_url(epic)).json()["approved_revision"] == 1


def test_confirm_rejects_unknown_fields(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    assert client.post(epic_url(epic, "/technical/confirm"), json={"revision": 1, "x": 1}).status_code == 422
