"""Resumo do contexto entregue por execução: listagem leve e detalhe com o texto (epic 04edd5a0, D9)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentRun, AgentRunContext, AgentRunStatus, PipelineScope
from tests.conftest import chain_card, make_agent, make_project, run_db

API = "/api/v1"
TEXT = "## Resumo\nTexto exato do contexto variável"


def _add_run(card: dict[str, Any], agent_id: str, *, context: dict[str, Any] | None) -> uuid.UUID:
    run_id = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                id=run_id,
                project_id=uuid.UUID(card["project_id"]),
                job_id=uuid.uuid4(),
                card_id=uuid.UUID(card["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                step_index=0,
                agent_id=uuid.UUID(agent_id),
                agent_snapshot={"name": "Implementer", "version": 1},
                output="",
                status=AgentRunStatus.SUCCESS,
            )
        )
        await session.flush()
        if context is not None:
            session.add(AgentRunContext(agent_run_id=run_id, **context))

    run_db(work)
    return run_id


CONTEXT = {
    "sources": [{"handoff_id": str(uuid.uuid4()), "agent_name": "Planner", "agent_version": 3, "seq": 2, "column_key": "todo"}],
    "fields": {"received": ["summary", "extras.notes"], "missing": ["decisions"], "truncated": ["context_truncated"]},
    "chars": len(TEXT),
    "text": TEXT,
    "warnings": [{"code": "context_truncated", "detail": "2 item(ns) cortado(s)"}],
}


def _setup(client: TestClient) -> tuple[dict[str, Any], dict[str, Any], uuid.UUID]:
    project = make_project(client)
    card = chain_card(client, project["id"], status="success")
    agent = make_agent(client, project["id"], name="Implementer", skills=[])
    return card, agent, _add_run(card, agent["id"], context=CONTEXT)


def test_listing_carries_the_summary_without_the_text(client: TestClient) -> None:
    card, _, run_id = _setup(client)
    [run] = client.get(f"{API}/cards/{card['id']}/runs").json()
    context = run["context"]
    assert context["total_chars"] == len(TEXT)
    assert context["consumed"][0]["agent_name"] == "Planner"
    assert context["consumed"][0]["agent_version"] == 3
    assert context["fields_report"] == {
        "received": ["summary", "extras.notes"],
        "missing": ["decisions"],
        "missing_unexpected": ["pending", "risks"],
        "truncated": True,
    }
    assert context["warnings"][0]["code"] == "context_truncated"
    assert "context_text" not in context and "text" not in context
    assert TEXT not in client.get(f"{API}/cards/{card['id']}/runs").text
    assert run["id"] == str(run_id)


def test_detail_returns_the_exact_text(client: TestClient) -> None:
    card, _, run_id = _setup(client)
    response = client.get(f"{API}/cards/{card['id']}/runs/{run_id}/context")
    assert response.status_code == 200, response.text
    assert response.json()["context_text"] == TEXT
    assert response.json()["total_chars"] == len(TEXT)


def test_run_without_record_has_null_context_and_detail_404(client: TestClient) -> None:
    project = make_project(client)
    card = chain_card(client, project["id"], status="success")
    agent = make_agent(client, project["id"], name="Implementer", skills=[])
    run_id = _add_run(card, agent["id"], context=None)
    [run] = client.get(f"{API}/cards/{card['id']}/runs").json()
    assert run["context"] is None
    assert client.get(f"{API}/cards/{card['id']}/runs/{run_id}/context").status_code == 404


def test_detail_404_for_other_card_unknown_run_and_unknown_card(client: TestClient) -> None:
    card, agent, run_id = _setup(client)
    other = chain_card(client, card["project_id"], status="success")
    assert client.get(f"{API}/cards/{other['id']}/runs/{run_id}/context").status_code == 404
    assert client.get(f"{API}/cards/{card['id']}/runs/{uuid.uuid4()}/context").status_code == 404
    assert client.get(f"{API}/cards/{uuid.uuid4()}/runs/{run_id}/context").status_code == 404


def test_record_survives_agent_deletion(client: TestClient) -> None:
    card, agent, run_id = _setup(client)

    async def drop(session: AsyncSession) -> None:
        await session.execute(delete(Agent).where(Agent.id == uuid.UUID(agent["id"])))

    run_db(drop)
    response = client.get(f"{API}/cards/{card['id']}/runs/{run_id}/context")
    assert response.status_code == 200, response.text
    assert response.json()["context_text"] == TEXT
    [run] = client.get(f"{API}/cards/{card['id']}/runs").json()
    assert run["context"]["consumed"][0]["agent_version"] == 3
