"""The technical epic (feature 029, US2): the technical conversation, its rounds and the decisions they produce."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, EpicStatus
from app.services.discover_defaults import TECH_CLOSE_INSTRUCTION
from tests.conftest import (
    finish_discover_turn,
    get_idea,
    make_epic,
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

    assert started["open_round"]["kind"] == "initial" and started["open_round"]["seq"] == 1
    assert started["open_round"]["closed_at"] is None
    idea = conversation(client, epic)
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
