"""Discover REST API (feature 019, contracts/discover-api.md): ideas, messages, answers, close / confirm, list, discard."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import (
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverMessage,
    DiscoverMessageKind,
    DiscoverRestart,
    DiscoverTurn,
    Epic,
    IdeaKind,
    IdeaStatus,
    TechRound,
    UsageRecord,
    User,
)
from app.models.mixins import utcnow
from app.services.discover_defaults import DISCOVER_CLOSE_INSTRUCTION, TECH_CLOSE_INSTRUCTION
from app.services.discover_envelope import TRANSCRIPT_CUT_MARKER, TRANSCRIPT_LIMIT
from app.services.orchestrator import orchestrator
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION
from tests.conftest import (
    simulate_protocol,
    ADMIN_LOGIN,
    bearer,
    issue,
    finish_discover_turn,
    get_user,
    machine_online,
    make_agent,
    make_epic,
    make_idea,
    make_project,
    run_db,
    runner_online,
    sync_runner,
)
from tests.test_discover_orchestration import six_message_idea
from tests.test_dispatch_requester import _real_gate
from tests.test_github_repos import authorize
from tests.test_waiting_clone import no_clone_machine
from tests.test_websocket_protocol import receive_until

TEXT_REPLY = {"type": "text", "text": "Entendi. Quem vai exportar?"}
# The technical part of a restart impact, empty for a product idea (recomeçar conversas, D9).
NOTHING_REVERTED = {"rounds_reverted": [], "decisions_reverted": []}
QUESTIONS = {
    "type": "questions",
    "text": "Duas decisões:",
    "questions": [
        {
            "question": "Qual formato?",
            "header": "Formato",
            "multiSelect": False,
            "options": [
                {"label": "PDF", "description": "Documento", "recommended": True},
                {"label": "CSV", "description": "Planilha"},
            ],
        },
        {
            "question": "Quem acessa?",
            "header": "Acesso",
            "multiSelect": True,
            "options": [
                {"label": "Admins", "description": "Só administradores"},
                {"label": "Todos", "description": "Qualquer membro"},
            ],
        },
    ],
}
PRD = {"type": "prd", "title": "Exportar PDF", "objective": "Relatórios em PDF.", "prd": "# PRD\n\n## Problema"}


def ideas_url(project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/ideas"


def register(client: TestClient, project: dict[str, Any], text: str = "Quero exportar relatórios em PDF") -> dict[str, Any]:
    """POST /projects/{pid}/ideas: the idea registered `awaiting` its refinement."""
    response = client.post(ideas_url(project), json={"text": text})
    assert response.status_code == 201, response.text
    return response.json()


def create(client: TestClient, project: dict[str, Any], text: str = "Quero exportar relatórios em PDF") -> dict[str, Any]:
    """An idea already in refinement (the route only registers it; starting has no route yet): see `make_idea`."""
    return make_idea(client, project["id"], text)


def dispatches(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH"]


def idea_count(project_id: str) -> int:
    async def work(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count()).select_from(DiscoverIdea).where(DiscoverIdea.project_id == uuid.UUID(project_id))
            )
            or 0
        )

    return run_db(work)


def stored_turns(project_id: str) -> int:
    async def work(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(DiscoverTurn)
                .join(DiscoverIdea, DiscoverIdea.id == DiscoverTurn.idea_id)
                .where(DiscoverIdea.project_id == uuid.UUID(project_id))
            )
            or 0
        )

    return run_db(work)


def stored_turn(turn_id: str) -> DiscoverTurn:
    async def work(session: AsyncSession) -> DiscoverTurn:
        turn = await session.get(DiscoverTurn, uuid.UUID(turn_id))
        assert turn is not None
        return turn

    return run_db(work)


def error_code(response: Any) -> str:
    body = response.json()
    code: str = body["code"]
    return code


# ---------- US1: create, chat, cancel, retry ----------


def test_create_idea_registers_it_awaiting_without_starting_the_agent(client: TestClient) -> None:
    project = make_project(client)
    long_first_line = "x" * 150
    # A runner is online to prove nothing is sent to it: registering never dispatches.
    with runner_online(client, project) as runner:
        idea = register(client, project, f"\n  {long_first_line}  \nresto da ideia")
        sent = dispatches(runner)

    assert idea["title"] == "x" * 120
    assert idea["status"] == "awaiting" and idea["project_id"] == project["id"]
    assert idea["initial_text"] == f"{long_first_line}  \nresto da ideia"
    assert idea["messages"] == [] and idea["active_turn"] is None and idea["has_active_turn"] is False
    assert idea["started_at"] is None and idea["context_revision"] == 0 and idea["retry_turn_id"] is None
    assert sent == []
    assert stored_turns(project["id"]) == 0


def test_create_idea_works_without_runner_and_without_discover_agent(client: TestClient) -> None:
    project = make_project(client)
    cleared = client.put(f"/api/v1/projects/{project['id']}/pipeline", json={"discover": []})
    assert cleared.status_code == 200, cleared.text

    idea = register(client, project, "Ideia")

    assert idea["status"] == "awaiting"
    assert idea_count(project["id"]) == 1 and stored_turns(project["id"]) == 0
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "awaiting"


@pytest.mark.parametrize(
    ("issue_title", "title"),
    [("Exportar PDF", "Exportar PDF"), ("x" * 150, "x" * 120)],
)
@pytest.mark.parametrize("body", ["\n\nCorpo da issue\ncom duas linhas", ""])
def test_imported_issue_titles_the_idea(client: TestClient, issue_title: str, title: str, body: str) -> None:
    # Same format as formatIssueIdea in the frontend.
    text = f"{issue_title}\nhttps://github.com/acme/demo/issues/7{body}"
    project = make_project(client)
    idea = register(client, project, text)

    assert idea["title"] == title
    assert idea["initial_text"] == text


def test_create_idea_records_its_author(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    async def work(session: AsyncSession) -> uuid.UUID | None:
        found = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert found is not None
        return found.created_by_id

    assert run_db(work) is not None


@pytest.mark.parametrize("text", ["", "   \n ", "x" * 20_001])
def test_create_idea_rejects_blank_or_long_text(client: TestClient, text: str) -> None:
    project = make_project(client)
    assert client.post(ideas_url(project), json={"text": text}).status_code == 422
    assert idea_count(project["id"]) == 0


def test_create_idea_accepts_the_longest_text(client: TestClient) -> None:
    project = make_project(client)
    assert register(client, project, "x" * 20_000)["initial_text"] == "x" * 20_000


def test_create_idea_in_unknown_project_is_404(client: TestClient) -> None:
    assert client.post(f"/api/v1/projects/{uuid.uuid4()}/ideas", json={"text": "x"}).status_code == 404


def test_get_idea_returns_the_active_turn(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        idea = create(client, project)
        response = client.get(f"/api/v1/ideas/{idea['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["active_turn"]["id"] == idea["active_turn"]["id"]
    assert body["active_turn"]["agent_name"] == "Discover"
    assert body["active_turn"]["effort"] is None
    assert body["draft"] is None and body["closed_at"] is None
    assert client.get(f"/api/v1/ideas/{uuid.uuid4()}").status_code == 404


def test_message_during_a_turn_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        idea = create(client, project)
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "E mais"})
    assert response.status_code == 409
    assert error_code(response) == "turn_in_progress"


def test_message_after_the_reply_starts_a_new_turn(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project)
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "  Só admins  "})
        sent = dispatches(runner)

    assert response.status_code == 202, response.text
    body = response.json()
    assert [(m["author"], m["kind"]) for m in body["messages"]] == [("user", "text"), ("agent", "text"), ("user", "text")]
    assert body["messages"][-1]["body"] == "Só admins"
    assert body["active_turn"]["status"] == "running"
    assert sent[-1]["message"] == "Só admins"
    assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": " "}).status_code == 422


def test_cancel_interrupts_the_turn_and_cancels_the_job(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = create(client, project)
        sync_runner(runner)
        turn_id = idea["active_turn"]["id"]
        response = client.post(f"/api/v1/ideas/{idea['id']}/turns/{turn_id}/cancel")
        received = sync_runner(runner)
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["active_turn"] is None and body["has_active_turn"] is False
    assert body["messages"][0]["state"] == "interrupted"
    assert stored_turn(turn_id).status == "cancelled"
    cancels = [m for m in received if m["type"] == "JOB_CANCEL"]
    assert len(cancels) == 1 and cancels[0]["task_id"] is None
    assert cancels[0]["job_id"] == str(stored_turn(turn_id).job_id)
    assert update["idea_id"] == idea["id"]

    again = client.post(f"/api/v1/ideas/{idea['id']}/turns/{turn_id}/cancel")
    assert again.status_code == 409 and error_code(again) == "turn_not_running"


def test_retry_only_the_last_failed_message(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        first = idea["messages"][0]
        finished = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        assert finished["messages"][0]["state"] == "failed"
        assert (finished["messages"][-1]["author"], finished["messages"][-1]["kind"]) == ("system", "error")

        response = client.post(f"/api/v1/ideas/{idea['id']}/messages/{first['id']}/retry")
        sent = dispatches(runner)
        assert response.status_code == 202, response.text
        body = response.json()
        assert body["messages"][0]["state"] == "normal"
        assert body["messages"][0]["turn_id"] == body["active_turn"]["id"] != idea["active_turn"]["id"]
        assert len([m for m in body["messages"] if m["author"] == "user"]) == 1
        assert sent[-1]["message"] == "Primeira"

        # A message that did not fail cannot be retried.
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        refused = client.post(f"/api/v1/ideas/{idea['id']}/messages/{first['id']}/retry")
        assert refused.status_code == 409 and error_code(refused) == "not_retryable"


def test_retry_of_an_older_failed_message_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        # The user moves on: a new message after the failed one.
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Segunda"}).status_code == 202
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages/{idea['messages'][0]['id']}/retry")
    assert response.status_code == 409 and error_code(response) == "not_retryable"


def test_retry_unknown_message_is_404(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        idea = create(client, project)
    assert client.post(f"/api/v1/ideas/{idea['id']}/messages/{uuid.uuid4()}/retry").status_code == 404


# ---------- US2: questions and answers ----------


def questions_idea(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    idea = create(client, project)
    sync_runner(runner)
    finished = finish_discover_turn(client, idea, QUESTIONS, runner=runner)
    card = finished["messages"][-1]
    assert card["kind"] == "questions" and card["payload"]["answered"] is False
    return idea, card


def test_pending_questions_block_messages(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, _ = questions_idea(client, project, runner)
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Ignora"})
    assert response.status_code == 409 and error_code(response) == "questions_pending"


def test_valid_answers_start_a_turn_with_rendered_text(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, card = questions_idea(client, project, runner)
        answers = [
            {"index": 0, "selected": ["PDF"]},
            {"index": 1, "selected": [], "other": "  Só o financeiro  "},
        ]
        response = client.post(
            f"/api/v1/ideas/{idea['id']}/answers", json={"question_message_id": card["id"], "answers": answers}
        )
        sent = dispatches(runner)

    assert response.status_code == 202, response.text
    body = response.json()
    stored_card = next(m for m in body["messages"] if m["id"] == card["id"])
    assert stored_card["payload"]["answered"] is True
    reply = body["messages"][-1]
    assert (reply["author"], reply["kind"]) == ("user", "answers")
    assert reply["payload"]["question_message_id"] == card["id"]
    assert [a["index"] for a in reply["payload"]["answers"]] == [0, 1]
    expected = "Respostas:\n1. [Formato] Qual formato? → PDF\n2. [Acesso] Quem acessa? → Outro: Só o financeiro"
    assert reply["body"] == expected
    assert body["active_turn"]["status"] == "running" and reply["turn_id"] == body["active_turn"]["id"]
    assert sent[-1]["message"] == expected


def test_multi_select_answer_lists_every_label(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, card = questions_idea(client, project, runner)
        answers = [{"index": 0, "selected": ["CSV"]}, {"index": 1, "selected": ["Admins", "Todos"]}]
        response = client.post(
            f"/api/v1/ideas/{idea['id']}/answers", json={"question_message_id": card["id"], "answers": answers}
        )
    assert response.status_code == 202, response.text
    assert response.json()["messages"][-1]["body"].endswith("Quem acessa? → Admins, Todos")


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param([{"index": 0, "selected": ["PDF"]}], id="missing-question"),
        pytest.param([{"index": 0, "selected": ["DOCX"]}, {"index": 1, "selected": ["Todos"]}], id="unknown-label"),
        pytest.param(
            [{"index": 0, "selected": ["PDF", "CSV"]}, {"index": 1, "selected": ["Todos"]}], id="two-on-single-select"
        ),
        pytest.param([{"index": 0, "selected": [], "other": "   "}, {"index": 1, "selected": ["Todos"]}], id="blank-other"),
        pytest.param([{"index": 0, "selected": ["PDF"]}, {"index": 0, "selected": ["CSV"]}], id="repeated-index"),
        pytest.param([{"index": 0, "selected": ["PDF"]}, {"index": 2, "selected": ["Todos"]}], id="index-out-of-range"),
    ],
)
def test_invalid_answers_are_refused(client: TestClient, answers: list[dict[str, Any]]) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, card = questions_idea(client, project, runner)
        response = client.post(
            f"/api/v1/ideas/{idea['id']}/answers", json={"question_message_id": card["id"], "answers": answers}
        )
        after = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert response.status_code == 422, response.text
    assert error_code(response) == "answers_invalid"
    assert after["active_turn"] is None and after["messages"][-1]["payload"]["answered"] is False


def test_answers_must_target_the_latest_pending_card(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, card = questions_idea(client, project, runner)
        user_message = idea["messages"][0]
        for target in (user_message["id"], str(uuid.uuid4())):
            response = client.post(
                f"/api/v1/ideas/{idea['id']}/answers",
                json={"question_message_id": target, "answers": [{"index": 0, "selected": ["PDF"]}]},
            )
            assert response.status_code == 422 and error_code(response) == "answers_invalid"
        # Once answered, the card is no longer pending.
        valid = [{"index": 0, "selected": ["PDF"]}, {"index": 1, "selected": ["Todos"]}]
        url = f"/api/v1/ideas/{idea['id']}/answers"
        assert client.post(url, json={"question_message_id": card["id"], "answers": valid}).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        again = client.post(url, json={"question_message_id": card["id"], "answers": valid})
    assert again.status_code == 422 and error_code(again) == "answers_invalid"


def test_answers_during_a_turn_are_refused(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        idea = create(client, project)
        response = client.post(
            f"/api/v1/ideas/{idea['id']}/answers",
            json={"question_message_id": idea["messages"][0]["id"], "answers": []},
        )
    assert response.status_code == 409 and error_code(response) == "turn_in_progress"


# ---------- US3: close and confirm ----------


def replied_idea(client: TestClient, project: dict[str, Any], runner: Any) -> dict[str, Any]:
    idea = create(client, project)
    sync_runner(runner)
    return finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)


def test_close_starts_a_close_turn(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        response = client.post(f"/api/v1/ideas/{idea['id']}/close")
        sent = dispatches(runner)

    assert response.status_code == 202, response.text
    body = response.json()
    status = body["messages"][-1]
    assert (status["author"], status["kind"], status["payload"]) == ("system", "prd_status", {"status": "generating"})
    assert body["active_turn"]["kind"] == "close" and status["turn_id"] == body["active_turn"]["id"]
    assert sent[-1]["kind"] == "close" and sent[-1]["message"] == DISCOVER_CLOSE_INSTRUCTION


def test_close_turn_with_prd_fills_the_draft(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        finished = finish_discover_turn(client, idea, PRD, runner=runner)

    assert finished["draft"]["title"] == "Exportar PDF" and finished["draft"]["prd"] == PRD["prd"]
    assert finished["messages"][-1]["payload"] == {"status": "ready"}
    assert finished["active_turn"] is None


def test_close_turn_with_invalid_reply_fails(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        turn_id = client.post(f"/api/v1/ideas/{idea['id']}/close").json()["active_turn"]["id"]
        finished = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

    assert stored_turn(turn_id).status == "failed"
    assert finished["draft"] is None
    status = next(m for m in finished["messages"] if m["kind"] == "prd_status")
    assert status["payload"] == {"status": "failed"}


def test_close_with_pending_questions_or_running_turn_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        running = create(client, project)
        busy = client.post(f"/api/v1/ideas/{running['id']}/close")
        sync_runner(runner)
        idea, _ = questions_idea(client, project, runner)
        pending = client.post(f"/api/v1/ideas/{idea['id']}/close")
    assert busy.status_code == 409 and error_code(busy) == "turn_in_progress"
    assert pending.status_code == 409 and error_code(pending) == "questions_pending"


def drafted_idea(client: TestClient, project: dict[str, Any], runner: Any) -> dict[str, Any]:
    idea = replied_idea(client, project, runner)
    client.post(f"/api/v1/ideas/{idea['id']}/close")
    return finish_discover_turn(client, idea, PRD, runner=runner)


def test_confirm_creates_the_epic_with_the_prd_approved(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = drafted_idea(client, project, runner)
        edited = {"title": "Exportar (revisado)", "objective": "Objetivo editado", "prd": PRD["prd"] + "\n\nEditado."}
        response = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json=edited)
        epic_event = receive_until(browser, lambda m: m["type"] == "EPIC_UPDATED")
        idea_event = receive_until(
            browser, lambda m: m["type"] == "DISCOVER_UPDATED" and m["idea_id"] == idea["id"], limit=40
        )

    assert response.status_code == 201, response.text
    body = response.json()
    epic_id = body["epic_id"]
    assert body["idea"]["status"] == "closed" and body["idea"]["epic_id"] == epic_id
    assert body["idea"]["closed_at"] is not None
    assert epic_event["epic_id"] == epic_id and idea_event["idea_id"] == idea["id"]

    epic = client.get(f"/api/v1/projects/{project['id']}/epics/{epic_id}").json()
    assert (epic["title"], epic["objective"], epic["prd"]) == (edited["title"], edited["objective"], edited["prd"])
    assert epic["source_idea_id"] == idea["id"]
    # Confirming is the PRD's approval (feature 029).
    assert epic["status"] == "planning"
    assert epic["prd_approved_at"] is not None and epic["prd_approved_by"] == ADMIN_LOGIN


def test_confirm_links_the_turns_usage_to_the_new_epic(client: TestClient) -> None:
    project = make_project(client)
    other_project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
    with runner_online(client, other_project) as other_runner:
        other = replied_idea(client, other_project, other_runner)

    async def usage_of(session: AsyncSession, idea_id: str) -> list[uuid.UUID | None]:
        turns = select(DiscoverTurn.id).where(DiscoverTurn.idea_id == uuid.UUID(idea_id))
        rows = await session.scalars(select(UsageRecord.epic_id).where(UsageRecord.discover_turn_id.in_(turns)))
        return list(rows)

    before = run_db(lambda s: usage_of(s, idea["id"]))
    assert len(before) >= 2 and set(before) == {None}
    response = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "objective": "", "prd": "P"})
    assert response.status_code == 201, response.text
    epic_id = uuid.UUID(response.json()["epic_id"])
    assert set(run_db(lambda s: usage_of(s, idea["id"]))) == {epic_id}
    assert set(run_db(lambda s: usage_of(s, other["id"]))) == {None}


def test_epic_without_idea_has_no_source(client: TestClient) -> None:
    project = make_project(client)
    response = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Manual"})
    assert response.status_code == 201
    assert response.json()["source_idea_id"] is None


def test_confirm_without_draft_or_during_a_turn_is_refused(client: TestClient) -> None:
    project = make_project(client)
    payload = {"title": "T", "objective": "", "prd": "P"}
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        no_draft = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json=payload)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        finish_discover_turn(client, idea, PRD, runner=runner)
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais um detalhe"})
        busy = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json=payload)
    assert no_draft.status_code == 409 and error_code(no_draft) == "no_draft"
    assert busy.status_code == 409 and error_code(busy) == "turn_in_progress"


@pytest.mark.parametrize("payload", [{"title": " ", "prd": "P"}, {"title": "T", "prd": "  "}])
def test_confirm_requires_title_and_prd(client: TestClient, payload: dict[str, Any]) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
    assert client.post(f"/api/v1/ideas/{idea['id']}/confirm", json=payload).status_code == 422


def test_confirm_is_atomic(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import epics

    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
    real = epics.build_epic

    def broken(*args: Any, **kwargs: Any) -> None:
        real(*args, **kwargs)  # the epic is in the session when the failure happens
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(epics, "build_epic", broken)
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "objective": "", "prd": "P"})

    after = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert after["status"] == "refining" and after["epic_id"] is None

    async def count(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count()).select_from(Epic).where(Epic.project_id == uuid.UUID(project["id"]))
            )
            or 0
        )

    assert run_db(count) == 0


@pytest.fixture
def foreign_keys(client: TestClient) -> Iterator[None]:
    """Foreign keys enforced for the test: PostgreSQL always does; SQLite only on request.

    The engine also serves the worker's next tests, so the listener goes away with this one."""
    assert db.engine is not None
    if db.engine.dialect.name != "sqlite":
        yield
        return
    engine = db.engine.sync_engine

    def enforce_foreign_keys(connection: Any, _record: Any) -> None:
        connection.cursor().execute("PRAGMA foreign_keys=ON")

    event.listen(engine, "connect", enforce_foreign_keys)
    try:
        yield
    finally:
        event.remove(engine, "connect", enforce_foreign_keys)


def test_confirm_inserts_the_epic_before_pointing_the_idea_at_it(client: TestClient, foreign_keys: None) -> None:
    """No relationship links the idea to the epic, so nothing orders the flush but confirm itself."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
    confirm = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "objective": "", "prd": "P"})
    assert confirm.status_code == 201
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["epic_id"] == confirm.json()["epic_id"]


def test_closed_idea_is_read_only(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
        confirm = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "objective": "", "prd": "P"})
        assert confirm.status_code == 201
        base = f"/api/v1/ideas/{idea['id']}"
        responses = [
            client.post(f"{base}/messages", json={"text": "Mais"}),
            client.post(f"{base}/answers", json={"question_message_id": str(uuid.uuid4()), "answers": []}),
            client.post(f"{base}/close"),
            client.post(f"{base}/discard"),
            client.post(f"{base}/confirm", json={"title": "T", "objective": "", "prd": "P"}),
        ]
    for response in responses:
        assert response.status_code == 409, response.text
        assert error_code(response) == "idea_not_refining"


# ---------- US4: list, resume, discard ----------


def test_list_ideas_by_last_activity_with_filter_and_pages(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        first = create(client, project, "Primeira")
        sync_runner(runner)
        finish_discover_turn(client, first, TEXT_REPLY, runner=runner)
        second = create(client, project, "Segunda")
        sync_runner(runner)
        third = create(client, project, "Terceira")
        sync_runner(runner)
        finish_discover_turn(client, third, TEXT_REPLY, runner=runner)
        client.post(f"/api/v1/ideas/{third['id']}/discard")
        # New activity on the first idea puts it back on top.
        client.post(f"/api/v1/ideas/{first['id']}/messages", json={"text": "Atualizando"})

        page = client.get(ideas_url(project)).json()
        refining = client.get(ideas_url(project), params={"status": "refining"}).json()
        first_page = client.get(ideas_url(project), params={"limit": 2}).json()
        second_page = client.get(ideas_url(project), params={"limit": 2, "offset": first_page["next_offset"]}).json()

    assert [i["id"] for i in page["items"]] == [first["id"], third["id"], second["id"]]
    assert page["next_offset"] is None
    assert [i["has_active_turn"] for i in page["items"]] == [True, False, True]
    assert [i["status"] for i in page["items"]] == ["refining", "discarded", "refining"]
    assert [i["id"] for i in refining["items"]] == [first["id"], second["id"]]
    assert [i["id"] for i in first_page["items"]] == [first["id"], third["id"]]
    assert first_page["next_offset"] == 2
    assert [i["id"] for i in second_page["items"]] == [second["id"]] and second_page["next_offset"] is None
    assert set(page["items"][0]) == {
        "id", "project_id", "title", "status", "created_at", "updated_at", "epic_id", "has_active_turn"
    }


def test_list_ideas_leaves_out_technical_conversations(client: TestClient) -> None:
    project = make_project(client)
    product = make_idea(client, project["id"], "Produto", dispatch=False)
    technical = make_idea(client, project["id"], "Técnico", dispatch=False)

    async def work(session: AsyncSession) -> None:
        idea = await session.get(DiscoverIdea, uuid.UUID(technical["id"]))
        assert idea is not None
        idea.kind = IdeaKind.TECHNICAL

    run_db(work)
    page = client.get(ideas_url(project)).json()
    assert [i["id"] for i in page["items"]] == [product["id"]]


def set_idea_status(idea: dict[str, Any], status: IdeaStatus) -> None:
    async def work(session: AsyncSession) -> None:
        await session.execute(update(DiscoverIdea).where(DiscoverIdea.id == uuid.UUID(idea["id"])).values(status=status))

    run_db(work)


def ideas_by_status(client: TestClient, project: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """One idea per status, registered in the order awaiting, refining, closed, discarded."""
    ideas = {
        "awaiting": register(client, project, "Aguardando"),
        "refining": register(client, project, "Refinando"),
        "closed": register(client, project, "Fechada"),
        "discarded": register(client, project, "Descartada"),
    }
    for name, idea in ideas.items():
        set_idea_status(idea, IdeaStatus(name))
    return ideas


def test_list_ideas_accepts_several_statuses(client: TestClient) -> None:
    project = make_project(client)
    ideas = ideas_by_status(client, project)
    response = client.get(ideas_url(project), params=[("status", "awaiting"), ("status", "closed")])
    assert response.status_code == 200, response.text
    assert {i["id"] for i in response.json()["items"]} == {ideas["awaiting"]["id"], ideas["closed"]["id"]}


def test_list_ideas_all_four_statuses_or_none_list_everything(client: TestClient) -> None:
    project = make_project(client)
    ideas = ideas_by_status(client, project)
    every = [("status", name) for name in ("awaiting", "refining", "closed", "discarded")]
    plain = client.get(ideas_url(project)).json()
    four = client.get(ideas_url(project), params=every).json()
    assert {i["id"] for i in plain["items"]} == {i["id"] for i in ideas.values()}
    assert [i["id"] for i in four["items"]] == [i["id"] for i in plain["items"]]
    assert four["total"] == plain["total"] == four["project_total"] == 4


def test_list_ideas_unknown_status_is_422(client: TestClient) -> None:
    project = make_project(client)
    assert client.get(ideas_url(project), params={"status": "x"}).status_code == 422
    assert client.get(ideas_url(project), params=[("status", "closed"), ("status", "x")]).status_code == 422


def test_list_ideas_totals_with_and_without_filters(client: TestClient) -> None:
    project = make_project(client)
    ideas_by_status(client, project)
    unfiltered = client.get(ideas_url(project)).json()
    filtered = client.get(ideas_url(project), params=[("status", "closed"), ("status", "discarded")]).json()
    paged = client.get(ideas_url(project), params={"status": "refining", "limit": 1}).json()
    assert (unfiltered["total"], unfiltered["project_total"]) == (4, 4)
    assert (filtered["total"], filtered["project_total"]) == (2, 4)
    assert (paged["total"], paged["project_total"], len(paged["items"])) == (1, 4, 1)


def test_list_ideas_totals_leave_out_technical_conversations(client: TestClient) -> None:
    project = make_project(client)
    register(client, project, "Produto")
    technical = register(client, project, "Técnico")

    async def work(session: AsyncSession) -> None:
        idea = await session.get(DiscoverIdea, uuid.UUID(technical["id"]))
        assert idea is not None
        idea.kind = IdeaKind.TECHNICAL

    run_db(work)
    page = client.get(ideas_url(project), params={"status": "awaiting"}).json()
    assert (page["total"], page["project_total"]) == (1, 1)


def test_list_ideas_project_without_ideas_has_zero_project_total(client: TestClient) -> None:
    project = make_project(client)
    page = client.get(ideas_url(project), params=[("status", "closed"), ("q", "algo")]).json()
    assert page == {"items": [], "next_offset": None, "total": 0, "project_total": 0}


def test_list_ideas_filter_without_match_keeps_project_total(client: TestClient) -> None:
    project = make_project(client)
    register(client, project, "Aguardando")
    page = client.get(ideas_url(project), params={"status": "closed"}).json()
    assert (page["items"], page["total"], page["project_total"]) == ([], 0, 1)


def test_list_ideas_order_is_the_same_for_any_filter(client: TestClient) -> None:
    project = make_project(client)
    ideas = ideas_by_status(client, project)
    # A tie on updated_at falls back to the id.
    stamp = utcnow()

    async def work(session: AsyncSession) -> None:
        await session.execute(update(DiscoverIdea).where(DiscoverIdea.project_id == uuid.UUID(project["id"])).values(updated_at=stamp))

    run_db(work)
    expected = sorted(i["id"] for i in ideas.values())
    plain = [i["id"] for i in client.get(ideas_url(project)).json()["items"]]
    four = [i["id"] for i in client.get(ideas_url(project), params=[("status", s) for s in ideas]).json()["items"]]
    assert plain == four == expected
    two = client.get(ideas_url(project), params=[("status", "awaiting"), ("status", "closed")]).json()["items"]
    assert [i["id"] for i in two] == [i for i in expected if i in {ideas["awaiting"]["id"], ideas["closed"]["id"]}]


def test_list_ideas_search_ignores_accents_case_and_blanks(client: TestClient) -> None:
    project = make_project(client)
    target = register(client, project, "Exportar Relatório")
    register(client, project, "Outra coisa")
    for term in ("relatorio", "  RELATÓRIO  ", "portar rel", "ÓRIO"):
        page = client.get(ideas_url(project), params={"q": term}).json()
        assert [i["id"] for i in page["items"]] == [target["id"]], term
        assert (page["total"], page["project_total"]) == (1, 2), term


def test_list_ideas_search_treats_wildcards_and_quotes_as_text(client: TestClient) -> None:
    project = make_project(client)
    percent = register(client, project, "Subir 100% dos testes")
    underscore = register(client, project, "Campo user_id")
    quote = register(client, project, "Botão 'salvar'")
    register(client, project, "Subir 1000 testes e userXid")

    def found(term: str) -> list[str]:
        return [i["id"] for i in client.get(ideas_url(project), params={"q": term}).json()["items"]]

    assert found("100%") == [percent["id"]]
    assert found("r_id") == [underscore["id"]]
    assert found("'salvar'") == [quote["id"]]
    assert found("%") == [percent["id"]]


def test_list_ideas_blank_search_does_not_filter(client: TestClient) -> None:
    project = make_project(client)
    register(client, project, "Um")
    register(client, project, "Dois")
    page = client.get(ideas_url(project), params={"q": "   "}).json()
    assert (len(page["items"]), page["total"], page["project_total"]) == (2, 2, 2)


def test_list_ideas_search_with_huge_text_does_not_fail(client: TestClient) -> None:
    project = make_project(client)
    register(client, project, "Algo")
    response = client.get(ideas_url(project), params={"q": "á" * 5000})
    assert response.status_code == 200, response.text
    assert (response.json()["items"], response.json()["total"], response.json()["project_total"]) == ([], 0, 1)


def test_list_ideas_search_combines_with_status(client: TestClient) -> None:
    project = make_project(client)
    open_one = register(client, project, "Relatório aberto")
    closed = register(client, project, "Relatório fechado")
    set_idea_status(closed, IdeaStatus.CLOSED)
    page = client.get(ideas_url(project), params={"q": "relatorio", "status": "awaiting"}).json()
    assert [i["id"] for i in page["items"]] == [open_one["id"]]
    assert (page["total"], page["project_total"]) == (1, 2)


def test_list_ideas_of_unknown_project_is_404(client: TestClient) -> None:
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/ideas").status_code == 404


def test_discard_idea(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project)
        busy = client.post(f"/api/v1/ideas/{idea['id']}/discard")
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        response = client.post(f"/api/v1/ideas/{idea['id']}/discard")
    assert busy.status_code == 409 and error_code(busy) == "turn_in_progress"
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "discarded" and body["discarded_at"] is not None


# ---------- awaiting ideas (epic a3d8de89, D1) ----------


def test_conversation_actions_on_an_awaiting_idea_are_refused(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    base = f"/api/v1/ideas/{idea['id']}"
    with runner_online(client, project) as runner:
        responses = [
            client.post(f"{base}/messages", json={"text": "Mais"}),
            client.post(f"{base}/answers", json={"question_message_id": str(uuid.uuid4()), "answers": []}),
            client.post(f"{base}/close"),
            client.post(f"{base}/confirm", json={"title": "T", "objective": "", "prd": "P"}),
        ]
        sent = dispatches(runner)
    for response in responses:
        assert response.status_code == 409, response.text
        assert error_code(response) == "idea_not_started"
    assert responses[0].json()["detail"] == "Inicie o refinamento para conversar com o agente"
    assert sent == [] and stored_turns(project["id"]) == 0
    assert client.get(base).json()["messages"] == []


def test_discard_an_awaiting_idea(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    response = client.post(f"/api/v1/ideas/{idea['id']}/discard")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "discarded" and body["discarded_at"] is not None and body["started_at"] is None
    again = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
    assert again.status_code == 409 and error_code(again) == "idea_not_refining"
    assert client.post(f"/api/v1/ideas/{idea['id']}/discard").status_code == 409


def edit(client: TestClient, idea: dict[str, Any], text: str, revision: int | None = None) -> Any:
    """PATCH /ideas/{id}: `revision` defaults to the one the idea was read with."""
    expected = idea["context_revision"] if revision is None else revision
    return client.patch(f"/api/v1/ideas/{idea['id']}", json={"text": text, "expected_revision": expected})


def test_edit_an_awaiting_idea_updates_text_and_revision_but_keeps_the_title(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Primeira linha\nDetalhe")
    before = client.get(f"/api/v1/projects/{project['id']}/ideas").json()["items"][0]["updated_at"]

    response = edit(client, idea, "  Segunda ideia\nOutro detalhe  ")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["initial_text"] == "Segunda ideia\nOutro detalhe"
    assert body["title"] == "Primeira linha"
    assert body["context_revision"] == idea["context_revision"] + 1
    assert body["updated_at"] > before
    assert body["status"] == "awaiting" and body["messages"] == [] and body["active_turn"] is None
    stored = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert (stored["initial_text"], stored["title"]) == ("Segunda ideia\nOutro detalhe", "Primeira linha")


def test_editing_the_first_line_of_a_never_adjusted_idea_keeps_the_title(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Título original\nDetalhe")

    response = edit(client, idea, "Primeira linha nova\nDetalhe")

    assert response.status_code == 200, response.text
    assert response.json()["initial_text"].startswith("Primeira linha nova")
    assert response.json()["title"] == "Título original"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["title"] == "Título original"


def test_editing_the_text_keeps_a_title_that_differs_from_the_first_line(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Primeira linha\nDetalhe")

    async def adjust(session: AsyncSession) -> None:
        await session.execute(update(DiscoverIdea).where(DiscoverIdea.id == uuid.UUID(idea["id"])).values(title="Título ajustado"))

    run_db(adjust)
    response = edit(client, idea, "Outro texto\nDetalhe")

    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Título ajustado"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["title"] == "Título ajustado"


def test_edit_with_the_same_text_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    idea = client.get(f"/api/v1/ideas/{register(client, project)['id']}").json()

    response = edit(client, idea, idea["initial_text"])

    assert response.status_code == 200, response.text
    assert response.json()["context_revision"] == idea["context_revision"]
    assert response.json()["updated_at"] == idea["updated_at"]


def test_edit_with_a_stale_revision_is_refused_and_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    idea = register(client, project, "Original")
    assert edit(client, idea, "Alterada por outra pessoa").status_code == 200

    with caplog.at_level("INFO", logger="app.services.discover"):
        stale = edit(client, idea, "Minha versão")

    assert stale.status_code == 409 and error_code(stale) == "idea_changed"
    assert "discover.idea_changed" in caplog.text
    current = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert current["initial_text"] == "Alterada por outra pessoa"
    assert current["context_revision"] == idea["context_revision"] + 1


def test_edit_after_the_refinement_started_is_refused(client: TestClient) -> None:
    project = make_project(client)
    started = make_idea(client, project["id"], "Em refinamento", dispatch=False)

    response = edit(client, started, "Nova versão", started["context_revision"])

    assert response.status_code == 409 and error_code(response) == "idea_already_started"
    current = client.get(f"/api/v1/ideas/{started['id']}").json()
    assert current["initial_text"] == "Em refinamento" and current["context_revision"] == started["context_revision"]


def test_edit_a_discarded_idea_is_refused(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    assert client.post(f"/api/v1/ideas/{idea['id']}/discard").status_code == 200

    response = edit(client, idea, "Nova versão")

    assert response.status_code == 409 and error_code(response) == "idea_not_refining"


@pytest.mark.parametrize("text", ["", "   \n ", "x" * 20_001])
def test_edit_rejects_blank_or_long_text(client: TestClient, text: str) -> None:
    project = make_project(client)
    idea = register(client, project, "Original")

    response = edit(client, idea, text)

    assert response.status_code == 422
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["initial_text"] == "Original"


def test_edit_accepts_the_longest_text_and_rejects_a_negative_revision(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    assert edit(client, idea, "x" * 20_000).status_code == 200
    assert edit(client, idea, "Outro", revision=-1).status_code == 422


def test_edit_a_technical_conversation_is_refused(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Original")

    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.kind = IdeaKind.TECHNICAL

    run_db(work)

    response = edit(client, idea, "Nova versão")

    assert response.status_code == 409 and error_code(response) == "technical_conversation"
    current = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert current["initial_text"] == "Original" and current["context_revision"] == idea["context_revision"]


def test_edit_an_unknown_idea_is_404(client: TestClient) -> None:
    response = client.patch(f"/api/v1/ideas/{uuid.uuid4()}", json={"text": "x", "expected_revision": 0})

    assert response.status_code == 404


def test_any_user_can_edit_and_the_project_sees_it_live(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    idea = register(client, project)
    other, _ = login_as()

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = edit(other, idea, "Texto de outra pessoa")
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200, response.text
    assert update["idea_id"] == idea["id"]
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["title"] == idea["title"]


def test_editing_dispatches_nothing(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    with runner_online(client, project) as runner:
        assert edit(client, idea, "Novo texto").status_code == 200
        sent = dispatches(runner)
    assert sent == [] and stored_turns(project["id"]) == 0


# ---------- start the refinement (epic a3d8de89, D6, D7) ----------


def start(client: TestClient, idea: dict[str, Any], revision: int | None = None) -> Any:
    """POST /ideas/{id}/start: `revision` defaults to the one the idea was read with."""
    expected = idea["context_revision"] if revision is None else revision
    return client.post(f"/api/v1/ideas/{idea['id']}/start", json={"expected_revision": expected})


def stored_idea(idea_id: str) -> DiscoverIdea:
    async def work(session: AsyncSession) -> DiscoverIdea:
        found = await session.get(DiscoverIdea, uuid.UUID(idea_id))
        assert found is not None
        return found

    return run_db(work)


def assert_still_awaiting(client: TestClient, idea: dict[str, Any], project: dict[str, Any]) -> None:
    """A refused start changes nothing: no stage, message, turn or revision moved."""
    current = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert current["status"] == "awaiting" and current["started_at"] is None
    assert current["messages"] == [] and current["active_turn"] is None
    assert current["context_revision"] == idea["context_revision"]
    assert current["updated_at"].rstrip("Z") == idea["updated_at"].rstrip("Z")
    assert stored_idea(idea["id"]).started_by_id is None
    assert stored_turns(project["id"]) == 0


def test_start_moves_the_idea_to_refining_with_its_text_as_the_first_message_and_runs_the_agent(
    client: TestClient,
) -> None:
    project = make_project(client)
    idea = register(client, project, "Primeira linha\nDetalhe")
    with runner_online(client, project) as runner:
        response = start(client, idea)
        sent = dispatches(runner)

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "refining" and body["started_at"] is not None
    assert [(m["author"], m["kind"], m["body"]) for m in body["messages"]] == [
        ("user", "text", "Primeira linha\nDetalhe")
    ]
    assert body["active_turn"]["status"] == "running" and body["has_active_turn"] is True
    assert body["context_revision"] == idea["context_revision"]
    assert [m["message"] for m in sent] == ["Primeira linha\nDetalhe"]
    assert sent[0]["kind"] == "chat" and sent[0]["turn_id"] == body["active_turn"]["id"]
    assert stored_idea(idea["id"]).started_by_id == get_user().id
    assert stored_turn(body["active_turn"]["id"]).requested_by_id == get_user().id


def test_start_keeps_the_context_as_it_was_confirmed(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    attached = client.post(
        f"/api/v1/ideas/{idea['id']}/files", json={"files": [{"name": "a.md", "content": "# A"}]}
    ).json()["idea"]
    linked = client.post(f"/api/v1/ideas/{idea['id']}/links", json={"url": "https://example.com/x"}).json()
    assert linked["context_revision"] == attached["context_revision"] + 1
    with runner_online(client, project):
        response = start(client, linked)

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["context_revision"] == linked["context_revision"]
    assert body["context"] == linked["context"]
    assert [f["name"] for f in body["context"]["files"]] == ["a.md"]
    assert [link["url"] for link in body["context"]["links"]] == ["https://example.com/x"]


def test_start_without_a_discover_agent_is_refused_and_the_idea_keeps_waiting(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    assert client.put(f"/api/v1/projects/{project['id']}/pipeline", json={"discover": []}).status_code == 200
    with runner_online(client, project) as runner:
        response = start(client, idea)
        sent = dispatches(runner)

    assert response.status_code == 409 and error_code(response) == "discover_agent_missing"
    assert sent == []
    assert_still_awaiting(client, idea, project)


def test_start_without_an_online_runner_is_refused_and_the_idea_keeps_waiting(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    response = start(client, idea)

    assert response.status_code == 409 and error_code(response) == "runner_offline"
    assert_still_awaiting(client, idea, project)
    # Once a Runner is online the very same idea starts: nothing was spent by the refusal.
    with runner_online(client, project):
        assert start(client, idea).status_code == 202


def test_start_with_an_outdated_runner_on_a_multi_repository_project_is_refused(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[{"repo_url": "https://github.com/acme/api"}, {"repo_url": "https://github.com/acme/web"}],
    )
    idea = register(client, project)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "v15-machine",
                "repos": ["acme/api", "acme/web"],
                "protocol_version": MIN_RUNNER_PROTOCOL_VERSION,
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        simulate_protocol(reply["runner_id"], 15)  # the minimum is 19: an older runner is simulated
        sync_runner(ws)
        response = start(client, idea)
        sent = dispatches(ws)

    assert response.status_code == 409 and error_code(response) == "runner_outdated"
    assert sent == []
    assert_still_awaiting(client, idea, project)


def test_start_is_refused_when_github_denies_the_access_to_the_repositories(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    idea = register(client, project)
    authorize()
    _real_gate(monkeypatch, "denied")
    with runner_online(client, project) as runner:
        response = start(client, idea)
        sent = dispatches(runner)

    assert response.status_code == 403 and error_code(response) == "repo_access_denied"
    assert response.json()["repositories"] == [{"repo_url": "https://github.com/acme/demo", "label": "acme/demo"}]
    assert sent == []
    assert_still_awaiting(client, idea, project)


def test_a_second_start_is_refused_and_only_one_turn_ever_runs(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    with runner_online(client, project) as runner:
        first = start(client, idea)
        second = start(client, idea)
        sent = dispatches(runner)
        # Read while the runner is online: exiting `runner_online` fails the active turn in the background.
        turns = stored_turns(project["id"])
        messages = client.get(f"/api/v1/ideas/{idea['id']}").json()["messages"]

    assert first.status_code == 202, first.text
    assert second.status_code == 409 and error_code(second) == "idea_already_started"
    assert len(sent) == 1 and turns == 1
    assert len(messages) == 1


def test_a_start_with_a_stale_revision_is_refused_and_the_current_idea_is_there_to_read(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    idea = register(client, project, "Original")
    changed = edit(client, idea, "Alterada por outra pessoa").json()
    with runner_online(client, project) as runner, caplog.at_level("INFO", logger="app.services.discover"):
        stale = start(client, idea)
        sent = dispatches(runner)

        assert stale.status_code == 409 and error_code(stale) == "idea_changed"
        assert "discover.idea_changed" in caplog.text
        assert sent == [] and stored_turns(project["id"]) == 0
        current = client.get(f"/api/v1/ideas/{idea['id']}").json()
        assert current["status"] == "awaiting" and current["initial_text"] == "Alterada por outra pessoa"
        # Confirming the summary it was refused for: the next start carries the new revision.
        assert start(client, changed).status_code == 202


def test_a_context_change_makes_the_start_stale_too(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    assert client.post(f"/api/v1/ideas/{idea['id']}/links", json={"url": "https://example.com"}).status_code == 201
    with runner_online(client, project):
        stale = start(client, idea)

    assert stale.status_code == 409 and error_code(stale) == "idea_changed"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "awaiting"


def test_a_participant_who_did_not_register_the_idea_starts_it_and_the_turn_runs_on_their_runner(
    client: TestClient, login_as: Any
) -> None:
    project = make_project(client)
    idea = register(client, project)
    other, user = login_as()
    with (
        runner_online(client, project, "admin-laptop") as admin_runner,
        machine_online(client, no_clone_machine(other), "other-laptop", sync=False) as other_runner,
    ):
        response = start(other, idea)
        admin_sent = dispatches(admin_runner)
        other_received = sync_runner(other_runner)

    assert response.status_code == 202, response.text
    assert stored_idea(idea["id"]).created_by_id == get_user().id
    assert stored_idea(idea["id"]).started_by_id == user.id
    # The turn is the starter's: it waits for the clone on their machine, and the registrant's runner is spared.
    assert response.json()["active_turn"]["status"] == "waiting_clone"
    assert stored_turn(response.json()["active_turn"]["id"]).requested_by_id == user.id
    assert admin_sent == [] and [m for m in other_received if m["type"] == "DISCOVER_DISPATCH"] == []


def test_a_technical_conversation_cannot_be_started(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(DiscoverIdea).where(DiscoverIdea.id == uuid.UUID(idea["id"])).values(kind=IdeaKind.TECHNICAL)
        )

    run_db(work)
    with runner_online(client, project):
        response = start(client, idea)

    assert response.status_code == 409 and error_code(response) == "technical_conversation"


def test_a_discarded_idea_cannot_be_started(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    assert client.post(f"/api/v1/ideas/{idea['id']}/discard").status_code == 200
    with runner_online(client, project):
        response = start(client, idea)

    assert response.status_code == 409 and error_code(response) == "idea_not_refining"
    assert stored_turns(project["id"]) == 0


def test_a_closed_idea_reports_the_start_as_already_done(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(DiscoverIdea).where(DiscoverIdea.id == uuid.UUID(idea["id"])).values(status="closed")
        )

    run_db(work)
    with runner_online(client, project):
        response = start(client, idea)

    assert response.status_code == 409 and error_code(response) == "idea_already_started"


def test_start_of_an_unknown_idea_is_404_and_without_login_is_refused(
    client: TestClient, anonymous_client: TestClient
) -> None:
    assert client.post(f"/api/v1/ideas/{uuid.uuid4()}/start", json={"expected_revision": 0}).status_code == 404
    project = make_project(client)
    idea = register(client, project)
    assert anonymous_client.post(f"/api/v1/ideas/{idea['id']}/start", json={"expected_revision": 0}).status_code == 401


@pytest.mark.parametrize(
    "payload", [{}, {"expected_revision": -1}, {"expected_revision": "x"}, {"expected_revision": 0, "text": "x"}]
)
def test_the_start_payload_is_guarded(client: TestClient, payload: dict[str, Any]) -> None:
    project = make_project(client)
    idea = register(client, project)
    with runner_online(client, project):
        response = client.post(f"/api/v1/ideas/{idea['id']}/start", json=payload)

    assert response.status_code == 422
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "awaiting"


def test_a_failure_after_the_start_is_committed_takes_the_failed_turn_path_and_can_be_retried(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    idea = register(client, project)

    async def lost(*_: Any, **__: Any) -> bool:
        return False

    with runner_online(client, project) as runner:
        with monkeypatch.context() as patch:
            patch.setattr(orchestrator.connections, "send_to_runner", lost)
            response = start(client, idea)
        body = response.json()
        failed = client.get(f"/api/v1/ideas/{idea['id']}").json()
        retried = client.post(f"/api/v1/ideas/{idea['id']}/turns/{failed['retry_turn_id']}/retry")
        sent = dispatches(runner)

    assert response.status_code == 202, response.text
    assert body["status"] == "refining" and body["active_turn"] is None
    assert failed["messages"][0]["state"] == "failed" and failed["messages"][-1]["kind"] == "error"
    assert failed["retry_turn_id"] is not None
    assert retried.status_code == 202 and retried.json()["active_turn"]["status"] == "running"
    assert [m["message"] for m in sent] == [idea["initial_text"]]


# ---------- the refinement is the only trigger of the agent and freezes the idea (D7) ----------


def test_only_the_start_triggers_the_agent_and_every_other_write_never_does(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    triggered: list[str] = []
    real = orchestrator.dispatch_discover_turn

    async def spy(*args: Any, **kwargs: Any) -> bool:
        triggered.append("dispatch")
        return await real(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "dispatch_discover_turn", spy)
    with runner_online(client, project) as runner:
        idea = register(client, project)
        edited = edit(client, idea, "Texto novo").json()
        files = client.post(
            f"/api/v1/ideas/{idea['id']}/files", json={"files": [{"name": "a.md", "content": "# A"}]}
        ).json()["idea"]
        linked = client.post(f"/api/v1/ideas/{idea['id']}/links", json={"url": "https://example.com"}).json()
        file_id = files["context"]["files"][0]["id"]
        assert client.get(f"/api/v1/ideas/{idea['id']}/files/{file_id}").status_code == 200
        assert client.delete(f"/api/v1/ideas/{idea['id']}/files/{file_id}").status_code == 200
        removed = client.delete(f"/api/v1/ideas/{idea['id']}/links/{linked['context']['links'][0]['id']}").json()
        assert edited["status"] == removed["status"] == "awaiting"
        assert triggered == [] and dispatches(runner) == [] and stored_turns(project["id"]) == 0

        assert start(client, removed).status_code == 202
        assert triggered == ["dispatch"] and len(dispatches(runner)) == 1


def test_after_the_start_every_write_to_the_text_and_the_context_is_refused_and_changes_nothing(
    client: TestClient,
) -> None:
    project = make_project(client)
    idea = register(client, project)
    base = f"/api/v1/ideas/{idea['id']}"
    client.post(f"{base}/files", json={"files": [{"name": "a.md", "content": "# A"}]})
    linked = client.post(f"{base}/links", json={"url": "https://example.com"}).json()
    file_id, link_id = linked["context"]["files"][0]["id"], linked["context"]["links"][0]["id"]
    with runner_online(client, project):
        started = start(client, linked).json()
        before = client.get(base).json()
        responses = [
            edit(client, before, "Texto novo"),
            client.post(f"{base}/files", json={"files": [{"name": "b.md", "content": "# B"}]}),
            client.post(f"{base}/links", json={"url": "https://example.com/other"}),
            client.delete(f"{base}/files/{file_id}"),
            client.delete(f"{base}/links/{link_id}"),
        ]

    # The start freezes the text and the context as confirmed: it does not move the revision itself.
    assert started["context_revision"] == linked["context_revision"] == before["context_revision"]
    for response in responses:
        assert response.status_code == 409, response.text
        assert error_code(response) == "idea_already_started"
    after = client.get(base).json()
    assert after["initial_text"] == before["initial_text"]
    assert after["context"] == before["context"] and after["context_revision"] == before["context_revision"]
    assert [f["name"] for f in after["context"]["files"]] == ["a.md"]
    assert [link["url"] for link in after["context"]["links"]] == ["https://example.com"]


def test_list_ideas_filters_the_awaiting_stage(client: TestClient) -> None:
    project = make_project(client)
    started = make_idea(client, project["id"], "Em refinamento", dispatch=False)
    waiting = register(client, project, "Aguardando")

    everything = client.get(ideas_url(project)).json()
    awaiting = client.get(ideas_url(project), params={"status": "awaiting"}).json()
    refining = client.get(ideas_url(project), params={"status": "refining"}).json()

    assert [i["id"] for i in everything["items"]] == [waiting["id"], started["id"]]
    assert [(i["id"], i["status"], i["has_active_turn"]) for i in awaiting["items"]] == [
        (waiting["id"], "awaiting", False)
    ]
    assert [i["id"] for i in refining["items"]] == [started["id"]]


def test_ideas_that_predate_the_two_step_flow_keep_working(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)

    async def predate(session: AsyncSession) -> None:
        found = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert found is not None
        found.started_at = None
        found.started_by_id = None

    run_db(predate)
    with runner_online(client, project) as runner:
        read = client.get(f"/api/v1/ideas/{idea['id']}").json()
        sent = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
        assert sent.status_code == 202, sent.text
        assert len(dispatches(runner)) == 1
    assert read["status"] == "refining" and read["started_at"] is None and read["context_revision"] == 0


def test_second_turn_resumes_the_session_with_the_transcript(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Exportar PDF")
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-77")
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só admins"})
        dispatch = dispatches(runner)[-1]

    assert dispatch["session_id"] == "sess-77"
    assert dispatch["message"] == "Só admins"
    assert "Exportar PDF" in dispatch["transcript"] and TEXT_REPLY["text"] in dispatch["transcript"]
    assert "Só admins" not in dispatch["transcript"]


def test_long_transcript_is_truncated_with_a_marker(client: TestClient) -> None:
    project = make_project(client)
    chunk = "y" * 60_000
    with runner_online(client, project) as runner:
        idea = create(client, project, "Ideia longa")
        sync_runner(runner)
        for i in range(4):
            finish_discover_turn(client, idea, {"type": "text", "text": f"{i}{chunk}"}, runner=runner)
            client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": f"Mensagem {i}"})
        dispatch = dispatches(runner)[-1]

    transcript = dispatch["transcript"]
    assert transcript.startswith(TRANSCRIPT_CUT_MARKER)
    assert len(transcript) <= TRANSCRIPT_LIMIT
    assert "Mensagem 2" in transcript and "Mensagem 3" not in transcript


# ---------- US5: discover agent ----------


def test_without_discover_agent_the_conversation_is_refused_but_the_idea_registered(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    response = client.put(f"/api/v1/projects/{project['id']}/pipeline", json={"discover": []})
    assert response.status_code == 200, response.text
    with runner_online(client, project):
        refused = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
    assert refused.status_code == 409 and error_code(refused) == "discover_agent_missing"
    assert register(client, project)["status"] == "awaiting"


def test_turn_uses_the_linked_discover_agent(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Grill", can_write=False, skills=[])
    client.put(f"/api/v1/projects/{project['id']}/pipeline", json={"discover": [{"agent_id": agent["id"]}]})
    with runner_online(client, project) as runner:
        idea = create(client, project)
        dispatch = dispatches(runner)[-1]
    assert idea["active_turn"]["agent_name"] == "Grill" and dispatch["step"]["name"] == "Grill"


def test_make_idea_helper_creates_a_started_idea(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        idea = make_idea(client, project["id"])
    assert idea["status"] == "refining" and idea["started_at"] is not None
    assert idea["active_turn"] is not None and idea["messages"][0]["kind"] == "text"


# ---------- archived messages (recomeçar conversas, D1) ----------


def archive_from(idea_id: str, seq: int) -> None:
    """Archives the idea's messages from `seq` on, as a restart does."""

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(DiscoverMessage)
            .where(DiscoverMessage.idea_id == uuid.UUID(idea_id), DiscoverMessage.seq >= seq)
            .values(archived_at=utcnow())
        )

    run_db(work)


def test_archived_messages_leave_the_conversation(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, _ = questions_idea(client, project, runner)
        archive_from(idea["id"], 2)
        read = client.get(f"/api/v1/ideas/{idea['id']}").json()
        # The archived questions card no longer blocks the chat, and seqs keep growing past it.
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Outra direção"})
        dispatch = dispatches(runner)[-1]

    assert [m["seq"] for m in read["messages"]] == [1]
    assert response.status_code == 202, response.text
    assert [(m["seq"], m["body"]) for m in response.json()["messages"]] == [
        (1, "Quero exportar relatórios em PDF"),
        (3, "Outra direção"),
    ]
    assert dispatch["transcript"] == "### Usuário\nQuero exportar relatórios em PDF"


def test_archived_failed_message_cannot_be_retried(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        archive_from(idea["id"], 1)
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages/{idea['messages'][0]['id']}/retry")
    assert response.status_code == 409 and error_code(response) == "not_retryable"


# ---------- restart from an agent reply (recomeçar conversas, D2/D5) ----------


def restart_url(idea: dict[str, Any], seq: int, action: str = "restart") -> str:
    message = next(m for m in idea["messages"] if m["seq"] == seq)
    return f"/api/v1/ideas/{idea['id']}/messages/{message['id']}/{action}"


def admin_id() -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        found = await session.scalar(select(User.id).where(User.github_login == ADMIN_LOGIN))
        assert found is not None
        return found

    return run_db(work)


def test_restart_preview_reports_the_impact_and_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        drafted = finish_discover_turn(client, idea, PRD, runner=runner)
        response = client.get(restart_url(drafted, 4, "restart-preview"))

    assert response.status_code == 200, response.text
    assert response.json() == {
        "message_id": drafted["messages"][3]["id"],
        "messages_count": 4,
        "draft_discarded": True,
        "reopens_product": False,
        "rounds_reverted": [],
        "decisions_reverted": [],
    }
    after = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert len(after["messages"]) == 7 and after["draft"] is not None


def test_restart_archives_the_branch_records_the_actor_and_broadcasts(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = six_message_idea(client, project, runner)
        response = client.post(restart_url(idea, 4))
        sent = dispatches(runner)
        update_event = receive_until(
            browser, lambda m: m["type"] == "DISCOVER_UPDATED" and m["idea_id"] == idea["id"]
        )
        # Read while the runner is online: losing it would fail the new turn with an error message.
        reread = client.get(f"/api/v1/ideas/{idea['id']}").json()

    assert response.status_code == 202, response.text
    body = response.json()
    assert [m["seq"] for m in body["messages"]] == [1, 2, 3]
    assert body["active_turn"]["status"] == "running" and body["has_active_turn"] is True
    assert sent[-1]["session_id"] is None and sent[-1]["message"] == "Só admins"
    assert update_event == {"type": "DISCOVER_UPDATED", "idea_id": idea["id"], "turn_status": "running"}

    async def audit(session: AsyncSession) -> tuple[uuid.UUID | None, dict[str, Any], bool]:
        row = await session.scalar(select(DiscoverRestart).where(DiscoverRestart.idea_id == uuid.UUID(idea["id"])))
        assert row is not None
        return row.actor_id, row.impact, row.created_at is not None

    assert run_db(audit) == (
        admin_id(),
        {"messages_count": 3, "draft_discarded": False, "reopens_product": False, **NOTHING_REVERTED},
        True,
    )
    assert [m["seq"] for m in reread["messages"]] == [1, 2, 3]


@pytest.mark.parametrize("action", ["restart", "restart-preview"])
def test_restart_refuses_messages_that_are_not_agent_replies(client: TestClient, action: str) -> None:
    project = make_project(client)
    method = client.post if action == "restart" else client.get
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        other = replied_idea(client, project, runner)
        user = method(restart_url(failed, 1, action))
        system = method(restart_url(failed, 2, action))
        foreign = method(f"/api/v1/ideas/{failed['id']}/messages/{other['messages'][1]['id']}/{action}")
        unknown = method(f"/api/v1/ideas/{failed['id']}/messages/{uuid.uuid4()}/{action}")

    assert failed["messages"][1]["author"] == "system"
    for refused in (user, system, foreign):
        assert refused.status_code == 422 and error_code(refused) == "message_not_restartable", refused.text
    assert unknown.status_code == 404


def test_restart_of_a_discarded_idea_is_a_conflict(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/discard")
        preview = client.get(restart_url(idea, 2, "restart-preview"))
        response = client.post(restart_url(idea, 2))
    for refused in (preview, response):
        assert refused.status_code == 409 and error_code(refused) == "idea_not_refining"


def test_restart_of_an_idea_with_epic_is_refused(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)

        async def link(session: AsyncSession) -> None:
            found = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
            assert found is not None
            found.epic_id = uuid.UUID(epic["id"])

        run_db(link)
        response = client.post(restart_url(idea, 2))
    assert response.status_code == 422 and error_code(response) == "message_not_restartable"


def test_restart_during_a_turn_or_without_runner_archives_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
        busy = client.post(restart_url(idea, 4))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
    offline = client.post(restart_url(idea, 4))

    assert busy.status_code == 409 and error_code(busy) == "turn_in_progress"
    assert offline.status_code == 409 and error_code(offline) == "runner_offline"
    assert offline.json()["detail"] == "Nenhum Local Runner online para este projeto"
    assert len(client.get(f"/api/v1/ideas/{idea['id']}").json()["messages"]) == 8


# ---------- retry a failed turn (tentar novamente, D4) ----------


def retry_turn_url(idea: dict[str, Any], turn_id: str) -> str:
    return f"/api/v1/ideas/{idea['id']}/turns/{turn_id}/retry"


def test_retry_turn_runs_the_failed_turn_again_and_archives_its_error(client: TestClient) -> None:
    project = make_project(client)
    async def archived(session: AsyncSession) -> list[tuple[str, bool, uuid.UUID | None]]:
        rows = await session.scalars(
            select(DiscoverMessage).where(DiscoverMessage.idea_id == uuid.UUID(idea["id"])).order_by(DiscoverMessage.seq)
        )
        return [(m.kind, m.archived_at is not None, m.restart_id) for m in rows]

    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        turn_id = failed["retry_turn_id"]
        response = client.post(retry_turn_url(idea, turn_id))
        sent = dispatches(runner)
        # Read while the runner is online: losing it would fail the new turn with an error message.
        reread = client.get(f"/api/v1/ideas/{idea['id']}").json()
        archived_rows = run_db(archived)
        restarts_count = run_db(lambda s: s.scalar(select(func.count()).select_from(DiscoverRestart)))

    assert turn_id == failed["messages"][-1]["turn_id"] == idea["active_turn"]["id"]
    assert response.status_code == 202, response.text
    body = response.json()
    # The error is gone from the chat, the trigger is sent again in a new turn and nothing is retryable now.
    assert [(m["kind"], m["state"]) for m in body["messages"]] == [("text", "normal")]
    assert body["messages"][0]["turn_id"] == body["active_turn"]["id"] != turn_id
    assert body["retry_turn_id"] is None and reread["retry_turn_id"] is None
    assert sent[-1]["message"] == "Primeira" and sent[-1]["turn_id"] == body["active_turn"]["id"]
    assert archived_rows == [("text", False, None), ("error", True, None)]
    assert restarts_count == 0


def test_retry_turn_again_after_a_second_failure_keeps_a_single_error(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        client.post(retry_turn_url(idea, failed["retry_turn_id"]))
        sync_runner(runner)
        again = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom 2")

    assert [(m["kind"], m["body"]) for m in again["messages"]] == [("text", "Primeira"), ("error", "boom 2")]
    assert again["retry_turn_id"] == again["messages"][-1]["turn_id"] != failed["retry_turn_id"]


def test_retry_turn_retries_a_failed_close_and_replaces_prd_status(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = replied_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        sync_runner(runner)
        closed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        failed_turn_id = closed["retry_turn_id"]
        assert failed_turn_id is not None

        response = client.post(retry_turn_url(idea, failed_turn_id))
        sent = sync_runner(runner)
        retried = response.json()
        assert response.status_code == 202, response.text
        assert retried["active_turn"]["kind"] == "close"
        assert retried["active_turn"]["id"] != failed_turn_id
        assert retried["retry_turn_id"] is None
        assert sent[-1]["kind"] == "close" and sent[-1]["message"] == DISCOVER_CLOSE_INSTRUCTION
        assert [(m["kind"], m["payload"]) for m in retried["messages"] if m["kind"] in ("error", "prd_status")] == [
            ("prd_status", {"status": "generating"})
        ]
        assert retried["messages"][-1]["body"] == "Gerando PRD…"

        # A second failure archives the generating status and offers a new retry_turn_id without duplicating errors.
        again = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom 2")

    assert again["retry_turn_id"] == again["messages"][-1]["turn_id"] != failed_turn_id
    assert [(m["kind"], m["body"]) for m in again["messages"] if m["kind"] in ("error", "prd_status")] == [
        ("prd_status", "Falha ao gerar o PRD"),
        ("error", "boom 2"),
    ]

    async def stored_statuses(session: AsyncSession) -> list[tuple[str, str | None, bool]]:
        rows = await session.scalars(
            select(DiscoverMessage)
            .where(
                DiscoverMessage.idea_id == uuid.UUID(idea["id"]),
                DiscoverMessage.kind.in_((DiscoverMessageKind.ERROR, DiscoverMessageKind.PRD_STATUS)),
            )
            .order_by(DiscoverMessage.seq)
        )
        return [(m.kind, (m.payload or {}).get("status"), m.archived_at is not None) for m in rows]

    assert run_db(stored_statuses) == [
        ("prd_status", "failed", True),
        ("error", None, True),
        ("prd_status", "failed", False),
        ("error", None, False),
    ]


def test_retry_turn_retries_a_failed_tech_close_and_replaces_status(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/start")
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        tech_idea = client.get(f"/api/v1/ideas/{first['idea_id']}").json()
        finish_discover_turn(client, tech_idea, TEXT_REPLY, runner=runner)

        assert client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/close").status_code == 202
        sync_runner(runner)
        failed = finish_discover_turn(client, tech_idea, "", runner=runner, status="failed", error="boom tech")
        failed_turn_id = failed["retry_turn_id"]
        assert failed_turn_id is not None

        response = client.post(retry_turn_url(tech_idea, failed_turn_id))
        sent = sync_runner(runner)

    assert response.status_code == 202, response.text
    retried = response.json()
    assert retried["active_turn"]["kind"] == "tech_close"
    assert retried["active_turn"]["id"] != failed_turn_id
    assert retried["retry_turn_id"] is None
    assert sent[-1]["kind"] == "tech_close" and sent[-1]["message"] == TECH_CLOSE_INSTRUCTION
    assert [(m["kind"], m["payload"], m["body"]) for m in retried["messages"] if m["kind"] in ("error", "prd_status")] == [
        ("prd_status", {"status": "generating"}, "Gerando decisões técnicas…")
    ]


def test_retry_turn_id_is_null_when_conversation_is_not_editable(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/start")
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        tech_idea = client.get(f"/api/v1/ideas/{first['idea_id']}").json()
        finish_discover_turn(client, tech_idea, TEXT_REPLY, runner=runner)
        assert client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/close").status_code == 202
        sync_runner(runner)
        failed = finish_discover_turn(client, tech_idea, "", runner=runner, status="failed", error="boom tech")

    assert failed["retry_turn_id"] is not None
    idea_id = uuid.UUID(tech_idea["id"])
    epic_id = uuid.UUID(epic["id"])

    def db_update(stmt: Any) -> None:
        async def work(session: AsyncSession) -> None:
            await session.execute(stmt)
            await session.commit()

        run_db(work)

    # 1. Product in review hides retry_turn_id.
    db_update(update(Epic).where(Epic.id == epic_id).values(product_review_at=utcnow()))
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is None
    db_update(update(Epic).where(Epic.id == epic_id).values(product_review_at=None))
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is not None

    # 2. Archived epic hides retry_turn_id.
    db_update(
        update(Epic)
        .where(Epic.id == epic_id)
        .values(archived_at=utcnow(), archived_by="admin", archive_reason="cancelado")
    )
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is None
    db_update(
        update(Epic).where(Epic.id == epic_id).values(archived_at=None, archived_by=None, archive_reason=None)
    )

    # 3. Closed round hides retry_turn_id.
    db_update(update(TechRound).where(TechRound.epic_id == epic_id).values(closed_at=utcnow()))
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is None
    db_update(update(TechRound).where(TechRound.epic_id == epic_id).values(closed_at=None))

    # 4. Pending questions hide retry_turn_id.
    async def add_pending_questions(session: AsyncSession) -> uuid.UUID:
        msg = DiscoverMessage(
            id=uuid.uuid4(),
            idea_id=idea_id,
            seq=99,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.QUESTIONS,
            body="Dúvidas",
            payload={"questions": QUESTIONS["questions"], "answered": False},
            created_at=utcnow(),
        )
        session.add(msg)
        await session.commit()
        return msg.id

    q_id = run_db(add_pending_questions)
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is None
    db_update(update(DiscoverMessage).where(DiscoverMessage.id == q_id).values(archived_at=utcnow()))
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is not None

    # 5. Archived technical conversation hides retry_turn_id and refuses the retry.
    db_update(update(DiscoverIdea).where(DiscoverIdea.id == idea_id).values(archived_at=utcnow()))
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["retry_turn_id"] is None

    async def turns_of(session: AsyncSession) -> list[uuid.UUID]:
        return list(await session.scalars(select(DiscoverTurn.id).where(DiscoverTurn.idea_id == idea_id)))

    before = run_db(turns_of)
    # The runner stays online so a missing guard would start a real turn instead of failing for no runner.
    with runner_online(client, project) as runner:
        refused = client.post(retry_turn_url(tech_idea, failed["retry_turn_id"]))
        dispatched = sync_runner(runner)

    assert refused.status_code == 409, refused.text
    assert error_code(refused) == "round_not_open"
    assert refused.json()["detail"] == "A conversa do refinamento técnico foi arquivada"
    assert dispatched == []
    assert run_db(turns_of) == before
    assert client.get(f"/api/v1/ideas/{idea_id}").json()["active_turn"] is None


def test_retry_turn_refuses_older_running_and_unknown_turns(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Segunda"})
        running = client.get(f"/api/v1/ideas/{idea['id']}").json()
        older = client.post(retry_turn_url(idea, failed["retry_turn_id"]))
        current = client.post(retry_turn_url(idea, running["active_turn"]["id"]))
        unknown = client.post(retry_turn_url(idea, str(uuid.uuid4())))
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

    assert running["retry_turn_id"] is None
    for refused in (older, current):
        assert refused.status_code == 409 and error_code(refused) == "not_retryable", refused.text
    assert unknown.status_code == 404


def test_retry_turn_without_runner_or_on_a_discarded_idea_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
    offline = client.post(retry_turn_url(idea, failed["retry_turn_id"]))
    unchanged = client.get(f"/api/v1/ideas/{idea['id']}").json()
    client.post(f"/api/v1/ideas/{idea['id']}/discard")
    discarded = client.post(retry_turn_url(idea, failed["retry_turn_id"]))

    assert offline.status_code == 409 and error_code(offline) == "runner_offline"
    assert unchanged["messages"] == failed["messages"] and unchanged["retry_turn_id"] == failed["retry_turn_id"]
    assert discarded.status_code == 409 and error_code(discarded) == "idea_not_refining"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["retry_turn_id"] is None


# ---------- reopen the product of an epic in planning (recomeçar conversas, D6/D7) ----------


def confirmed_idea(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """An idea confirmed into an epic (user 1, agent 2, prd_status 3), and the epic."""
    idea = drafted_idea(client, project, runner)
    response = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={k: PRD[k] for k in ("title", "objective", "prd")})
    assert response.status_code == 201, response.text
    epic = client.get(f"/api/v1/projects/{project['id']}/epics/{response.json()['epic_id']}").json()
    return response.json()["idea"], epic


def epic_of(epic: dict[str, Any], suffix: str = "") -> str:
    return f"/api/v1/projects/{epic['project_id']}/epics/{epic['id']}{suffix}"


def set_epic(epic: dict[str, Any], **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        for name, value in values.items():
            setattr(row, name, value)

    run_db(work)


def test_restart_reopens_the_product_of_an_epic_in_planning(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea, epic = confirmed_idea(client, project, runner)
        preview = client.get(restart_url(idea, 2, "restart-preview"))
        response = client.post(restart_url(idea, 2))
        epic_event = receive_until(browser, lambda m: m["type"] == "EPIC_UPDATED" and m["product_in_review"])
        in_review = client.get(epic_of(epic)).json()
        technical = client.post(epic_of(epic, "/technical/start"))
        # The reopened conversation goes on, and can be restarted again without reopening anything.
        reopened = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        again = client.get(restart_url(reopened, 4, "restart-preview"))

    assert preview.status_code == 200, preview.text
    assert preview.json()["reopens_product"] is True and preview.json()["draft_discarded"] is True
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "refining" and body["closed_at"] is None and body["epic_id"] == epic["id"]
    assert body["active_turn"]["status"] == "running" and [m["seq"] for m in body["messages"]] == [1]
    assert epic_event == {
        "type": "EPIC_UPDATED",
        "epic_id": epic["id"],
        "status": "planning",
        "archived": False,
        "product_in_review": True,
        "job_state": None,
    }
    # The approved PRD stays in the epic until the new one is confirmed (RF-11).
    assert in_review["product_in_review"] is True and in_review["status"] == "planning"
    assert (in_review["prd"], in_review["prd_approved_at"]) == (epic["prd"], epic["prd_approved_at"])
    assert technical.status_code == 409 and error_code(technical) == "product_in_review"
    assert again.status_code == 200 and again.json()["reopens_product"] is False

    async def audit(session: AsyncSession) -> dict[str, Any]:
        row = await session.scalar(select(DiscoverRestart).where(DiscoverRestart.idea_id == uuid.UUID(idea["id"])))
        assert row is not None
        return row.impact

    assert run_db(audit) == {"messages_count": 2, "draft_discarded": True, "reopens_product": True, **NOTHING_REVERTED}


def test_reconfirming_the_reopened_product_ends_the_review(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, epic = confirmed_idea(client, project, runner)
        assert client.post(restart_url(idea, 2)).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        new_prd = {**PRD, "prd": "# PRD v2"}
        finish_discover_turn(client, idea, new_prd, runner=runner)
        confirmed = client.post(
            f"/api/v1/ideas/{idea['id']}/confirm", json={k: new_prd[k] for k in ("title", "objective", "prd")}
        )
        body = client.get(epic_of(epic)).json()

    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["epic_id"] == epic["id"] and confirmed.json()["idea"]["status"] == "closed"
    assert body["product_in_review"] is False and body["prd"] == "# PRD v2"


@pytest.mark.parametrize("status", ["preparing", "prepare_failed", "executing", "completed"])
def test_restart_of_an_epic_out_of_planning_is_a_conflict(client: TestClient, status: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, epic = confirmed_idea(client, project, runner)
        set_epic(epic, status=status)
        preview = client.get(restart_url(idea, 2, "restart-preview"))
        response = client.post(restart_url(idea, 2))

    for refused in (preview, response):
        assert refused.status_code == 409 and error_code(refused) == "epic_state", refused.text
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "closed"
    assert client.get(epic_of(epic)).json()["product_in_review"] is False


def test_restart_of_a_confirmed_idea_refusals(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, epic = confirmed_idea(client, project, runner)
        set_epic(epic, product_review_at=utcnow())
        in_review = client.post(restart_url(idea, 2))
        set_epic(epic, product_review_at=None)
        # The technical agent is answering its first turn.
        assert client.post(epic_of(epic, "/technical/start")).status_code == 202
        busy = client.post(restart_url(idea, 2))
        archived_idea, archived_epic = confirmed_idea(client, project, runner)
        assert client.post(epic_of(archived_epic, "/archive"), json={"reason": "Fora"}).status_code == 200
        archived = client.get(restart_url(archived_idea, 2, "restart-preview"))

    assert in_review.status_code == 409 and error_code(in_review) == "product_in_review"
    assert busy.status_code == 409 and error_code(busy) == "turn_in_progress"
    assert archived.status_code == 409 and error_code(archived) == "epic_archived"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "closed"


def test_the_reopened_idea_cannot_be_discarded(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, epic = confirmed_idea(client, project, runner)
        assert client.post(restart_url(idea, 2)).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        response = client.post(f"/api/v1/ideas/{idea['id']}/discard")

    assert response.status_code == 409 and error_code(response) == "epic_state"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["status"] == "refining"
    assert client.get(epic_of(epic)).json()["product_in_review"] is True


def test_confirm_creates_controller_card_on_chosen_board_and_reconfirm_preserves_it(client: TestClient) -> None:
    project = make_project(client)
    other_board = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Specs", "prefix": "SPEC"}).json()
    third_board = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Docs", "prefix": "DOC"}).json()

    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
        with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
            assert browser.receive_json()["type"] == "RUNNER_STATUS"
            res = client.post(
                f"/api/v1/ideas/{idea['id']}/confirm",
                json={"title": "Auth V1", "objective": "Obj V1", "prd": "# PRD", "board_id": other_board["id"]},
            )
            assert res.status_code == 201, res.text
            epic_id = res.json()["epic_id"]
            epic = client.get(f"/api/v1/projects/{project['id']}/epics/{epic_id}").json()
            assert epic["target_board_id"] == other_board["id"]
            assert len(epic["cards"]) == 1
            card = epic["cards"][0]
            assert (card["type"], card["board_id"], card["column"], card["status"]) == (
                "epic",
                other_board["id"],
                "backlog",
                "idle",
            )
            assert (card["title"], card["description"], card["agentic_execution"]) == ("Auth V1", "Obj V1", False)

            ws_types = {browser.receive_json()["type"] for _ in range(3)}
            assert {"EPIC_UPDATED", "CARD_UPDATED"} <= ws_types

        # Reconfirm without board_id preserves target_board_id and does not duplicate or sync the controller card.
        assert client.post(restart_url(idea, 2)).status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        finish_discover_turn(client, idea, {**PRD, "title": "Auth V2", "objective": "Obj V2", "prd": "# PRD v2"}, runner=runner)
        reconf = client.post(
            f"/api/v1/ideas/{idea['id']}/confirm",
            json={"title": "Auth V2", "objective": "Obj V2", "prd": "# PRD v2"},
        )
        assert reconf.status_code == 201, reconf.text
        after = client.get(f"/api/v1/projects/{project['id']}/epics/{epic_id}").json()
        assert after["target_board_id"] == other_board["id"]
        assert [c["id"] for c in after["cards"]] == [card["id"]]
        assert (after["cards"][0]["title"], after["cards"][0]["description"]) == ("Auth V1", "Obj V1")

        # Reconfirm with explicit board_id updates target_board_id without creating a second controller card.
        idea = client.get(f"/api/v1/ideas/{idea['id']}").json()
        agent_msg = next(m for m in idea["messages"] if m["author"] == "agent")
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages/{agent_msg['id']}/restart").status_code == 202
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        finish_discover_turn(client, idea, {**PRD, "prd": "# PRD v3"}, runner=runner)
        reconf2 = client.post(
            f"/api/v1/ideas/{idea['id']}/confirm",
            json={"title": "Auth V3", "objective": "Obj V3", "prd": "# PRD v3", "board_id": third_board["id"]},
        )
        assert reconf2.status_code == 201, reconf2.text
        after2 = client.get(f"/api/v1/projects/{project['id']}/epics/{epic_id}").json()
        assert after2["target_board_id"] == third_board["id"]
        assert [c["id"] for c in after2["cards"]] == [card["id"]]


def test_confirm_is_atomic_when_card_allocation_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import boards as board_service

    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)

    async def broken_alloc(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("card allocation failed")

    monkeypatch.setattr(board_service, "allocate_card_numbers", broken_alloc)
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "objective": "", "prd": "P"})

    after = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert after["status"] == "refining" and after["epic_id"] is None

    async def count(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count()).select_from(Epic).where(Epic.project_id == uuid.UUID(project["id"]))
            )
            or 0
        )

    assert run_db(count) == 0


def _inject_active_error_and_failed_prd(idea_id: str, *, before_seq: int | None = None) -> None:
    """Inserts an active error (and optional failed prd_status) for archive-on-turn tests."""

    async def insert(session: AsyncSession) -> None:
        uid = uuid.UUID(idea_id)
        if before_seq is not None:
            # Shift existing messages at or after before_seq to keep (idea_id, seq) unique.
            rows = (
                await session.scalars(
                    select(DiscoverMessage)
                    .where(DiscoverMessage.idea_id == uid, DiscoverMessage.seq >= before_seq)
                    .order_by(DiscoverMessage.seq.desc())
                )
            ).all()
            for row in rows:
                row.seq += 1
            await session.flush()
            seq = before_seq
        else:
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
                body="erro anterior",
            )
        )
        if before_seq is None:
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

    run_db(insert)


def test_new_turn_entrypoints_archive_active_errors_and_failed_prd_status(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        # 1. send_message archives failed close + cancelled close ("Interrompido").
        idea = replied_idea(client, project, runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 202
        sync_runner(runner)
        running_close = client.get(f"/api/v1/ideas/{idea['id']}").json()
        assert client.post(f"/api/v1/ideas/{idea['id']}/turns/{running_close['active_turn']['id']}/cancel").status_code == 200

        sent = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais detalhes"})
        assert sent.status_code == 202, sent.text
        reread = client.get(f"/api/v1/ideas/{idea['id']}").json()
        assert [m for m in reread["messages"] if m["kind"] in ("error", "prd_status")] == []
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        # 2. close_idea archives previous failed/interrupted prd_status and error, keeping new generating.
        assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom 2")
        reclosed = client.post(f"/api/v1/ideas/{idea['id']}/close")
        assert reclosed.status_code == 202, reclosed.text
        reread_close = client.get(f"/api/v1/ideas/{idea['id']}").json()
        assert [m for m in reread_close["messages"] if m["kind"] == "error"] == []
        assert [(m["payload"]["status"], m["body"]) for m in reread_close["messages"] if m["kind"] == "prd_status"] == [
            ("generating", "Gerando PRD…")
        ]
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        # 3. retry_message archives active error.
        msg_idea = create(client, project, "Primeira")
        sync_runner(runner)
        failed_msg = finish_discover_turn(client, msg_idea, "", runner=runner, status="failed", error="boom msg")
        user_msg = next(m for m in failed_msg["messages"] if m["author"] == "user")
        retried_msg = client.post(f"/api/v1/ideas/{msg_idea['id']}/messages/{user_msg['id']}/retry")
        assert retried_msg.status_code == 202, retried_msg.text
        reread_msg = client.get(f"/api/v1/ideas/{msg_idea['id']}").json()
        assert [m for m in reread_msg["messages"] if m["kind"] == "error"] == []
        finish_discover_turn(client, msg_idea, TEXT_REPLY, runner=runner)

        # 4. answer_questions archives active error and failed prd_status.
        q_idea, card = questions_idea(client, project, runner)
        _inject_active_error_and_failed_prd(q_idea["id"])
        answered = client.post(
            f"/api/v1/ideas/{q_idea['id']}/answers",
            json={
                "question_message_id": card["id"],
                "answers": [
                    {"index": 0, "selected": ["PDF"]},
                    {"index": 1, "selected": ["Todos"]},
                ],
            },
        )
        assert answered.status_code == 202, answered.text
        reread_q = client.get(f"/api/v1/ideas/{q_idea['id']}").json()
        assert [m for m in reread_q["messages"] if m["kind"] in ("error", "prd_status")] == []
        finish_discover_turn(client, q_idea, TEXT_REPLY, runner=runner)

        # 5. restart_from archives active error positioned before the cut.
        r_idea = replied_idea(client, project, runner)
        agent_reply = next(m for m in r_idea["messages"] if m["author"] == "agent")
        _inject_active_error_and_failed_prd(r_idea["id"], before_seq=agent_reply["seq"])
        restarted = client.post(f"/api/v1/ideas/{r_idea['id']}/messages/{agent_reply['id']}/restart")
        assert restarted.status_code == 202, restarted.text
        reread_r = client.get(f"/api/v1/ideas/{r_idea['id']}").json()
        assert [m for m in reread_r["messages"] if m["kind"] == "error"] == []


def test_failed_precondition_before_start_turn_preserves_active_errors(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Primeira")
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 202
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")

    # Runner is offline: every entrypoint fails precondition before start_turn and preserves errors.
    agent_reply = next(m for m in failed["messages"] if m["author"] == "agent")
    assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Oi"}).status_code == 409
    assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 409
    assert client.post(f"/api/v1/ideas/{idea['id']}/messages/{agent_reply['id']}/restart").status_code == 409

    reread = client.get(f"/api/v1/ideas/{idea['id']}").json()
    assert reread["messages"] == failed["messages"]


# ---------- title normalization (ajuste do título, D4) ----------


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("  Exportar PDF  ", "Exportar PDF"),
        ("Exportar\nPDF", "Exportar PDF"),
        ("Exportar\r\n\nPDF", "Exportar PDF"),
        ("\tExportar\tPDF\t", "Exportar PDF"),
        ("Exportar  PDF", "Exportar  PDF"),
        ("🚀" * 120, "🚀" * 120),
        ("x" * 120, "x" * 120),
    ],
)
def test_normalize_idea_title_accepts_and_cleans(raw: str, stored: str) -> None:
    from app.services.discover import normalize_idea_title

    assert normalize_idea_title(raw) == stored


@pytest.mark.parametrize(
    "raw", ["", "   ", "\n\t ", "x" * 121, "🚀" * 121, "a\x00b", "a\x1fb", "\x1fa", "a\x85", "a\x7fb"]
)
def test_normalize_idea_title_refuses(raw: str) -> None:
    from app.services.discover import normalize_idea_title
    from app.services.errors import IdeaTitleInvalidError

    with pytest.raises(IdeaTitleInvalidError):
        normalize_idea_title(raw)


# ---------- PUT /ideas/{id}/title (ajuste do título, D2, D3, D4) ----------


def rename(client: TestClient, idea: dict[str, Any], title: str, expected: str | None = None) -> Any:
    """PUT /ideas/{id}/title: `expected` defaults to the title the idea was read with."""
    return client.put(
        f"/api/v1/ideas/{idea['id']}/title",
        json={"title": title, "expected_title": idea["title"] if expected is None else expected},
    )


def set_idea(idea: dict[str, Any], **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert row is not None
        for name, value in values.items():
            setattr(row, name, value)

    run_db(work)


def read_idea(client: TestClient, idea: dict[str, Any]) -> dict[str, Any]:
    return client.get(f"/api/v1/ideas/{idea['id']}").json()  # type: ignore[no-any-return]


def untouched_except_title(before: dict[str, Any], after: dict[str, Any]) -> bool:
    ignored = {"title", "updated_at"}
    return {k: v for k, v in before.items() if k not in ignored} == {k: v for k, v in after.items() if k not in ignored}


def stored_messages(project_id: str) -> int:
    async def work(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(DiscoverMessage)
                .join(DiscoverIdea, DiscoverIdea.id == DiscoverMessage.idea_id)
                .where(DiscoverIdea.project_id == uuid.UUID(project_id))
            )
            or 0
        )

    return run_db(work)


def test_rename_an_awaiting_idea_without_runner_agent_or_repository_access(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto original")
    authorize()
    _real_gate(monkeypatch, "denied")
    before = read_idea(client, idea)

    response = rename(client, idea, "Novo título")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Novo título" and body["status"] == "awaiting"
    assert body["updated_at"] > before["updated_at"]
    assert untouched_except_title(before, body)
    assert read_idea(client, idea)["title"] == "Novo título"
    assert stored_turns(project["id"]) == 0 and stored_messages(project["id"]) == 0


def test_rename_a_refining_idea_with_an_active_turn_leaves_the_conversation_alone(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project, "Texto original")
        assert dispatches(runner)
        before = read_idea(client, idea)
        assert before["active_turn"] is not None
        turns, messages = stored_turns(project["id"]), stored_messages(project["id"])
        agent_session = stored_idea(idea["id"]).agent_session_id

        response = rename(client, idea, "Outro nome")

        # Check conversation state while the runner is still connected: exiting `runner_online`
        # disconnects the socket and fails the active turn in the background, appending a message.
        assert response.status_code == 200, response.text
        assert response.json()["title"] == "Outro nome" and response.json()["status"] == "refining"
        assert untouched_except_title(before, response.json())
        assert (stored_turns(project["id"]), stored_messages(project["id"])) == (turns, messages)
        assert stored_idea(idea["id"]).agent_session_id == agent_session
        assert stored_idea(idea["id"]).initial_text == "Texto original"


def test_rename_an_idea_with_a_draft_keeps_the_draft(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = drafted_idea(client, project, runner)
    before = read_idea(client, idea)
    assert before["draft"]["title"] == PRD["title"]

    response = rename(client, idea, "Título ajustado")

    assert response.status_code == 200, response.text
    after = response.json()
    assert after["title"] == "Título ajustado"
    assert after["draft"] == before["draft"]
    assert untouched_except_title(before, after)


def test_rename_an_idea_reopened_from_an_epic_keeps_the_epic(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea, epic = confirmed_idea(client, project, runner)
        assert client.post(restart_url(idea, 2)).status_code == 202
        reopened = read_idea(client, idea)
        assert reopened["status"] == "refining"
        stored_epic = stored_idea(idea["id"]).epic_id

        response = rename(client, reopened, "Título depois de reabrir")

    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Título depois de reabrir"
    assert stored_idea(idea["id"]).epic_id == stored_epic
    assert untouched_except_title(reopened, response.json())


@pytest.mark.parametrize("status", [IdeaStatus.CLOSED, IdeaStatus.DISCARDED])
def test_rename_a_finished_idea_is_refused(client: TestClient, status: IdeaStatus) -> None:
    project = make_project(client)
    idea = register(client, project, "Encerrada")
    set_idea(idea, status=status)
    before = read_idea(client, idea)

    response = rename(client, idea, "Outro")

    assert response.status_code == 409 and error_code(response) == "idea_not_refining"
    assert read_idea(client, idea) == before


def test_rename_a_technical_conversation_is_refused_with_its_own_message(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Técnica")
    set_idea(idea, kind=IdeaKind.TECHNICAL)
    before = read_idea(client, idea)

    response = rename(client, idea, "Outro")

    assert response.status_code == 409 and error_code(response) == "technical_conversation"
    assert "título" in response.json()["detail"] and "fechada pelo épico" not in response.json()["detail"]
    assert read_idea(client, idea) == before


def test_rename_an_unknown_idea_is_404(client: TestClient) -> None:
    response = client.put(f"/api/v1/ideas/{uuid.uuid4()}/title", json={"title": "x", "expected_title": "y"})
    assert response.status_code == 404


def test_rename_requires_authentication(client: TestClient, anonymous_client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    response = anonymous_client.put(
        f"/api/v1/ideas/{idea['id']}/title", json={"title": "x", "expected_title": idea["title"]}
    )
    assert response.status_code == 401


def test_rename_with_a_read_token_is_forbidden(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    _, token = issue(scope="read")

    response = client.put(
        f"/api/v1/ideas/{idea['id']}/title",
        json={"title": "Novo", "expected_title": idea["title"]},
        headers=bearer(token),
    )

    assert response.status_code == 403 and response.json()["code"] == "token_read_only"
    assert read_idea(client, idea)["title"] == idea["title"]


def test_rename_with_a_write_token_works(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    _, token = issue(scope="write")

    response = client.put(
        f"/api/v1/ideas/{idea['id']}/title",
        json={"title": "Via assistente", "expected_title": idea["title"]},
        headers=bearer(token),
    )

    assert response.status_code == 200 and response.json()["title"] == "Via assistente"


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        ("  Com pontas  ", "Com pontas"),
        ("Duas\nlinhas", "Duas linhas"),
        ("Com\ttab", "Com tab"),
        ("🚀 Foguete", "🚀 Foguete"),
        ("x" * 120, "x" * 120),
        ("🚀" * 120, "🚀" * 120),
    ],
)
def test_rename_accepts_and_normalizes_the_title(client: TestClient, sent: str, stored: str) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")

    response = rename(client, idea, sent)

    assert response.status_code == 200, response.text
    assert response.json()["title"] == stored


@pytest.mark.parametrize(
    "sent", ["", "   ", "\n\t", "x" * 121, "🚀" * 121, "a\x00b", "a\x07b", "a\x1fb", "a\x7fb", "a\x85b"]
)
def test_rename_refuses_an_invalid_title_whole(client: TestClient, sent: str) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")
    before = read_idea(client, idea)

    response = rename(client, idea, sent)

    assert response.status_code == 422 and error_code(response) == "idea_title_invalid"
    assert response.json()["detail"] and isinstance(response.json()["detail"], str)
    assert read_idea(client, idea) == before


def test_rename_refuses_a_payload_above_the_bound_and_extra_fields(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")
    url = f"/api/v1/ideas/{idea['id']}/title"

    assert client.put(url, json={"title": "x" * 1001, "expected_title": idea["title"]}).status_code == 422
    assert client.put(url, json={"title": "Novo", "expected_title": "x" * 1001}).status_code == 422
    assert client.put(url, json={"title": "Novo"}).status_code == 422
    assert client.put(url, json={"title": "Novo", "expected_title": idea["title"], "text": "x"}).status_code == 422
    assert read_idea(client, idea)["title"] == idea["title"]


def test_rename_to_a_title_used_by_another_idea_is_allowed(client: TestClient) -> None:
    project = make_project(client)
    first = register(client, project, "Repetido")
    second = register(client, project, "Outra")

    response = rename(client, second, first["title"])

    assert response.status_code == 200 and response.json()["title"] == first["title"]


def test_rename_to_the_same_title_changes_nothing_and_sends_no_event(client: TestClient) -> None:
    project = make_project(client)
    first = register(client, project, "Primeira")
    second = register(client, project, "Segunda")
    before = read_idea(client, first)

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        same = rename(client, first, first["title"])
        padded = rename(client, first, f"  {first['title']}\n")
        probe = rename(client, second, "Segunda ajustada")
        event = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert same.status_code == 200 and padded.status_code == 200
    assert same.json() == before and padded.json() == before
    assert event["idea_id"] == second["id"]  # the first event is the probe's: the unchanged ones sent none
    page = client.get(ideas_url(project)).json()
    assert [i["id"] for i in page["items"]] == [second["id"], first["id"]]
    assert read_idea(client, first)["updated_at"] == before["updated_at"]


def test_rename_checks_for_no_change_before_the_conflict(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")
    before = read_idea(client, idea)

    response = rename(client, idea, idea["title"], expected="Um título que já mudou")

    assert response.status_code == 200 and response.json() == before


def test_rename_with_a_stale_expected_title_is_a_conflict_with_the_current_title(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")
    assert rename(client, idea, "Título da outra pessoa").status_code == 200
    changed = read_idea(client, idea)

    response = rename(client, idea, "Meu título")

    assert response.status_code == 409 and error_code(response) == "idea_title_changed"
    assert response.json()["current_title"] == "Título da outra pessoa"
    assert "alterado" in response.json()["detail"]
    assert read_idea(client, idea) == changed


def test_rename_compares_the_expected_title_exactly(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")

    response = rename(client, idea, "Novo", expected=f" {idea['title']}")

    assert response.status_code == 409 and error_code(response) == "idea_title_changed"
    assert response.json()["current_title"] == idea["title"]


def test_a_double_submit_adjusts_the_title_once(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        first = rename(client, idea, "Ajustado")
        second = rename(client, idea, "Ajustado")
        receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")
        after_first = read_idea(client, idea)
        rename(client, after_first, "Depois")
        event = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["updated_at"].rstrip("Z") == first.json()["updated_at"].rstrip("Z")
    assert {**second.json(), "updated_at": ""} == {**first.json(), "updated_at": ""}
    assert event["idea_id"] == idea["id"]


def test_a_rename_broadcasts_one_event_to_the_project(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert rename(client, idea, "Ajustado").status_code == 200
        event = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert event["idea_id"] == idea["id"]


def test_a_rename_lifts_the_idea_to_the_top_of_the_list_only_when_it_changes(client: TestClient) -> None:
    project = make_project(client)
    older = register(client, project, "Mais antiga")
    newer = register(client, project, "Mais nova")
    assert [i["id"] for i in client.get(ideas_url(project)).json()["items"]] == [newer["id"], older["id"]]

    assert rename(client, older, older["title"]).status_code == 200
    assert [i["id"] for i in client.get(ideas_url(project)).json()["items"]] == [newer["id"], older["id"]]

    renamed = rename(client, older, "Mais antiga ajustada")
    assert renamed.status_code == 200
    page = client.get(ideas_url(project)).json()
    assert [i["id"] for i in page["items"]] == [older["id"], newer["id"]]
    assert page["items"][0]["updated_at"].rstrip("Z") == renamed.json()["updated_at"].rstrip("Z")


def test_a_start_with_a_revision_read_before_the_rename_is_still_accepted(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Texto")
    revision = idea["context_revision"]

    assert rename(client, idea, "Título ajustado").status_code == 200
    assert read_idea(client, idea)["context_revision"] == revision
    with runner_online(client, project):
        response = start(client, idea, revision)

    assert response.status_code == 202, response.text
    assert response.json()["title"] == "Título ajustado"


def test_search_finds_the_new_title_and_no_longer_the_old_one(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project, "Exportação de Relatórios")
    old_term = "Exportação"
    assert rename(client, idea, "Painel de Métricas").status_code == 200

    def found(term: str) -> list[str]:
        return [i["id"] for i in client.get(ideas_url(project), params={"q": term}).json()["items"]]

    assert found("metricas") == [idea["id"]] and found("PAINEL DE MÉTRICAS") == [idea["id"]]
    assert found(old_term) == [] and found("exportacao") == []
    # The title is independent of the text: a word only in the text does not find the idea (D7).
    assert found("relatorios") == []


# ---------- title logs (ajuste do título, D9) ----------

MARKER = "MARCADOR-SECRETO-do-titulo"


def title_logs(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("discover.title_")]


def test_title_logs_carry_identifiers_and_channel_and_never_the_content(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    idea = register(client, project, f"Texto {MARKER}")
    user = str(get_user().id)
    _, token = issue(scope="write")

    with caplog.at_level("INFO"):
        assert rename(client, idea, f"Título {MARKER}").status_code == 200
        current = read_idea(client, idea)
        assert rename(client, current, current["title"]).status_code == 200
        assert rename(client, idea, f"Outro {MARKER}", expected=f"Esperado {MARKER}").status_code == 409
        assert rename(client, current, "").status_code == 422
        assert rename(client, current, MARKER * 20).status_code == 422
        via_token = client.put(
            f"/api/v1/ideas/{idea['id']}/title",
            json={"title": f"Pelo assistente {MARKER}", "expected_title": current["title"]},
            headers=bearer(token),
        )
        assert via_token.status_code == 200
        set_idea(idea, status=IdeaStatus.CLOSED)
        assert rename(client, read_idea(client, idea), f"Fechada {MARKER}").status_code == 409

    base = f"idea={idea['id']} user={user}"
    assert title_logs(caplog) == [
        f"discover.title_updated {base} channel=web",
        f"discover.title_unchanged {base} channel=web",
        f"discover.title_conflict {base} channel=web",
        f"discover.title_rejected {base} channel=web code=idea_title_invalid reason=empty",
        f"discover.title_rejected {base} channel=web code=idea_title_invalid reason=too_long",
        f"discover.title_updated {base} channel=assistant",
        f"discover.title_rejected {base} channel=web code=idea_not_refining reason=closed",
    ]
    assert MARKER not in "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))


def test_title_log_of_a_technical_conversation_has_the_reason(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    idea = register(client, project, "Técnica")
    set_idea(idea, kind=IdeaKind.TECHNICAL)

    with caplog.at_level("INFO"):
        assert rename(client, idea, f"Outro {MARKER}").status_code == 409

    assert title_logs(caplog) == [
        f"discover.title_rejected idea={idea['id']} user={get_user().id} channel=web "
        "code=technical_conversation reason=technical_conversation"
    ]


# ---------- turn fallbacks & on-demand logs (epic 3d2a411e, D6) ----------


def _seed_discover_turn(
    idea_id: uuid.UUID,
    *,
    fallback_info: dict[str, Any] | None = None,
    fallback_primary_logs: str | None = None,
) -> uuid.UUID:
    from app.models.enums import DiscoverTurnKind, DiscoverTurnStatus

    turn_id = uuid.uuid4()

    async def insert(session: AsyncSession) -> None:
        session.add(
            DiscoverTurn(
                id=turn_id,
                idea_id=idea_id,
                job_id=uuid.uuid4(),
                kind=DiscoverTurnKind.CHAT,
                status=DiscoverTurnStatus.SUCCEEDED,
                agent_snapshot={},
                fallback_info=fallback_info,
                fallback_primary_logs=fallback_primary_logs,
            )
        )
        await session.commit()

    run_db(insert)
    return turn_id


def test_turn_fallbacks_lists_only_fallback_turns_and_omits_usage_fields(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    idea_id = uuid.UUID(idea["id"])

    assert client.get(f"/api/v1/ideas/{idea['id']}/turn-fallbacks").json() == []

    # Turn without fallback must not appear.
    _seed_discover_turn(idea_id, fallback_info=None)
    # Turn with fallback containing primary_usage_record_id must omit usage/cost fields.
    fallback_turn_id = _seed_discover_turn(
        idea_id,
        fallback_info={
            "status": "success",
            "reason_code": "quota_or_rate_limit",
            "reason_summary": "Limite de uso atingido",
            "model": "claude-haiku-4-5",
            "title": "Haiku",
            "harness": "claude",
            "primary_model": "claude-opus-4-6",
            "primary_harness": "claude",
            "primary_error": "429 rate limit",
            "primary_usage_record_id": str(uuid.uuid4()),
            "primary_logs_available": True,
            "primary_logs_truncated": False,
        },
        fallback_primary_logs="linha 1\nlinha 2",
    )

    resp = client.get(f"/api/v1/ideas/{idea['id']}/turn-fallbacks")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    item = body[0]
    assert item["turn_id"] == str(fallback_turn_id)
    assert item["status"] == "success"
    assert item["reason_code"] == "quota_or_rate_limit"
    assert item["reason_summary"] == "Limite de uso atingido"
    assert item["primary_model"] == "claude-opus-4-6"
    assert item["model"] == "claude-haiku-4-5"
    assert item["primary_logs_available"] is True
    assert item["primary_logs_truncated"] is False
    for forbidden in ("primary_usage", "primary_usage_record_id", "tokens", "cost_usd", "logs"):
        assert forbidden not in item

    # GET /ideas/{id} remains untouched.
    idea_body = read_idea(client, idea)
    for forbidden in ("turn_fallbacks", "fallback_info", "fallback_primary_logs"):
        assert forbidden not in idea_body

    assert client.get(f"/api/v1/ideas/{uuid.uuid4()}/turn-fallbacks").status_code == 404


def test_turn_fallback_logs_loads_on_demand_and_checks_idea_ownership(client: TestClient) -> None:
    project = make_project(client)
    idea_a = make_idea(client, project["id"], dispatch=False)
    idea_b = make_idea(client, project["id"], dispatch=False)
    turn_with_logs = _seed_discover_turn(
        uuid.UUID(idea_a["id"]),
        fallback_info={
            "status": "success",
            "primary_logs_available": True,
            "primary_logs_truncated": True,
        },
        fallback_primary_logs="erro fatal na tentativa principal",
    )
    turn_without_logs = _seed_discover_turn(
        uuid.UUID(idea_a["id"]),
        fallback_info={"status": "outdated_runner", "primary_logs_available": False},
        fallback_primary_logs=None,
    )

    ok = client.get(f"/api/v1/ideas/{idea_a['id']}/turns/{turn_with_logs}/fallback-logs")
    assert ok.status_code == 200
    assert ok.json() == {"logs": "erro fatal na tentativa principal", "truncated": True}

    # Missing logs -> 404.
    assert client.get(f"/api/v1/ideas/{idea_a['id']}/turns/{turn_without_logs}/fallback-logs").status_code == 404
    # Turn belonging to another idea -> 404.
    assert client.get(f"/api/v1/ideas/{idea_b['id']}/turns/{turn_with_logs}/fallback-logs").status_code == 404
    # Unknown idea / unknown turn -> 404.
    assert client.get(f"/api/v1/ideas/{uuid.uuid4()}/turns/{turn_with_logs}/fallback-logs").status_code == 404
    assert client.get(f"/api/v1/ideas/{idea_a['id']}/turns/{uuid.uuid4()}/fallback-logs").status_code == 404
