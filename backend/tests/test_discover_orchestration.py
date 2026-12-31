"""Discover turns on the runner: DISCOVER_DISPATCH / DISCOVER_FINISHED, LOG_STREAM and runner loss (feature 019)."""

import contextlib
import logging
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Agent,
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverIdeaFile,
    DiscoverIdeaLink,
    DiscoverMessage,
    DiscoverMessageKind,
    DiscoverRestart,
    DiscoverTurn,
    DiscoverTurnKind,
    ModelCatalogEntry,
    ModelHarness,
    UsageRecord,
)
from app.models.mixins import utcnow
from app.schemas.discover import RestartPreview
from app.services import discover
from app.services.connection_manager import manager
from app.services.discover_defaults import DISCOVER_CLOSE_INSTRUCTION
from app.services.errors import (
    MessageNotRestartableError,
    NoRunnerError,
    NotFoundError,
    NotRetryableError,
    TurnInProgressError,
)
from app.services.orchestrator import orchestrator
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION
from tests.conftest import (
    simulate_protocol,
    finish_discover_turn,
    get_idea,
    RUNNER_REPOS,
    get_user,
    machine_online,
    machine_token,
    make_idea,
    make_project,
    run_db,
    run_in_app,
    runner_online,
    sync_runner,
)
from tests.test_agent_env_dispatch import make_model
from tests.test_models_api import make_model as make_catalog_model
from tests.test_websocket_protocol import receive_until, wait_for

TEXT_REPLY = {"type": "text", "text": "Entendi. **Quem** vai exportar?"}
# The technical part of a restart impact, empty for a product idea (recomeçar conversas, D9).
NOTHING_REVERTED = {"rounds_reverted": [], "decisions_reverted": []}


def stored_idea(idea_id: str) -> DiscoverIdea:
    async def work(session: AsyncSession) -> DiscoverIdea:
        idea = await session.get(DiscoverIdea, uuid.UUID(idea_id))
        assert idea is not None
        return idea

    return run_db(work)


def stored_turn(turn_id: str) -> DiscoverTurn:
    async def work(session: AsyncSession) -> DiscoverTurn:
        turn = await session.get(DiscoverTurn, uuid.UUID(turn_id))
        assert turn is not None
        return turn

    return run_db(work)


def start_close_turn(client: TestClient, idea_id: str) -> None:
    """What POST /ideas/{id}/close does: a prd_status message and a close turn sent to the runner."""
    requester = get_user().id

    async def work(session: AsyncSession) -> None:
        idea = await discover.lock_idea(session, uuid.UUID(idea_id))
        step = await discover.check_can_start_turn(session, idea)
        status = await discover.add_message(
            session,
            idea,
            author=DiscoverAuthor.SYSTEM,
            kind=DiscoverMessageKind.PRD_STATUS,
            body=discover.PRD_STATUS_TEXT["generating"],
            payload={"status": "generating"},
        )
        turn = await discover.start_turn(
            session, idea, DiscoverTurnKind.CLOSE, status, step, requested_by=requester
        )
        await session.commit()
        await orchestrator.dispatch_discover_turn(session, idea, turn)

    run_in_app(client, work)


def test_turn_is_dispatched_with_the_discover_agent(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar relatórios\nem PDF")
        dispatch = runner.receive_json()

    assert idea["title"] == "Exportar relatórios"
    assert idea["active_turn"]["status"] == "running" and idea["active_turn"]["kind"] == "chat"
    assert idea["active_turn"]["agent_name"] == "Discover"
    assert idea["active_turn"]["effort"] is None
    assert dispatch["type"] == "DISCOVER_DISPATCH"
    assert (dispatch["idea_id"], dispatch["turn_id"], dispatch["kind"]) == (idea["id"], idea["active_turn"]["id"], "chat")
    assert (dispatch["project_name"], dispatch["base_branch"]) == ("Demo", "main")
    assert (dispatch["session_id"], dispatch["transcript"]) == (None, "")
    assert dispatch["message"] == "Exportar relatórios\nem PDF"
    step = dispatch["step"]
    assert (step["name"], step["can_write"], step["command"], step["step_index"]) == ("Discover", False, None, 0)
    assert stored_turn(idea["active_turn"]["id"]).agent_snapshot["name"] == "Discover"


def test_discover_dispatch_carries_the_agent_effort_from_the_snapshot(client: TestClient) -> None:
    """D7: `_discover_step` rebuilds the StepSpec with the effort persisted in the turn's snapshot."""
    project = make_project(client)
    model = make_catalog_model(client, "Effortful", "effortful-model", available_efforts=["low", "high"])
    discover_agent = next(
        a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Discover"
    )
    patched = client.patch(
        f"/api/v1/projects/{project['id']}/agents/{discover_agent['id']}",
        json={"model_id": model["id"], "effort": "high"},
    )
    assert patched.status_code == 200, patched.text

    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()

    assert dispatch["type"] == "DISCOVER_DISPATCH"
    assert (dispatch["step"]["name"], dispatch["step"]["model"], dispatch["step"]["effort"]) == (
        "Discover",
        "effortful-model",
        "high",
    )
    assert idea["active_turn"]["effort"] == "high"
    assert stored_turn(idea["active_turn"]["id"]).agent_snapshot["effort"] == "high"


def test_single_repository_turn_carries_its_workspace_folder(client: TestClient) -> None:
    """D4: a project of one repository uses the same workspace layout, with a single child folder."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        make_idea(client, project["id"])
        dispatch = runner.receive_json()

    assert dispatch["repositories"] == [
        {
            "repository_id": project["repositories"][0]["id"],
            "repo_url": "https://github.com/acme/demo",
            "base_branch": "main",
            "label": "acme/demo",
            "folder": "demo",
        }
    ]


def test_multi_repository_turn_lists_every_active_repository_with_a_unique_folder(client: TestClient) -> None:
    """D4: every active link goes in `repositories`, in display order; repositories sharing a name get
    `<owner>-<repo>`, and the alias is the label."""
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "Backend"},
            {"repo_url": "https://github.com/acme/web", "default_branch": "develop"},
            {"repo_url": "https://github.com/Other/Web"},
        ],
    )
    with runner_online(client, project) as runner:
        make_idea(client, project["id"])
        # A multi-repository machine gets one WORKTREE_SYNC per repository before the turn.
        dispatch = receive_until(runner, lambda m: m["type"] == "DISCOVER_DISPATCH")

    assert [(r["label"], r["folder"], r["base_branch"]) for r in dispatch["repositories"]] == [
        ("Backend", "api", "main"),
        ("acme/web", "acme-web", "develop"),
        ("other/web", "other-web", "main"),
    ]
    assert [r["repository_id"] for r in dispatch["repositories"]] == [r["id"] for r in project["repositories"]]


def test_a_multi_repository_turn_whose_clone_vanished_waits_for_the_whole_batch(client: TestClient) -> None:
    """D4/D5: a turn sent back to the clone wait needs every repository again, as its first dispatch did."""
    from app.models import CloneStatus
    from tests.test_waiting_clone import clone_requests

    project = make_project(
        client,
        repositories=[{"repo_url": "https://github.com/acme/api"}, {"repo_url": "https://github.com/acme/web"}],
    )
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"])
        dispatch = receive_until(runner, lambda m: m["type"] == "DISCOVER_DISPATCH")
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        runner.send_json(
            {
                "type": "DISCOVER_FINISHED",
                "job_id": dispatch["job_id"],
                "idea_id": idea["id"],
                "turn_id": dispatch["turn_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        assert [m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH"] == []
        assert get_idea(client, idea["id"])["active_turn"]["status"] == "waiting_clone"
        requests = clone_requests(project)

    assert {str(r.repository_id) for r in requests} == {r["id"] for r in project["repositories"]}
    assert {r.status for r in requests} == {CloneStatus.AWAITING_CONFIRMATION}


def test_successful_turn_records_reply_and_session(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = make_idea(client, project["id"])
        runner.receive_json()
        receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")
        finished = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-42")
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")
        assert update == {"type": "DISCOVER_UPDATED", "idea_id": idea["id"], "turn_status": None}

    assert finished["active_turn"] is None and finished["has_active_turn"] is False
    reply = finished["messages"][-1]
    assert (reply["author"], reply["kind"], reply["body"]) == ("agent", "text", TEXT_REPLY["text"])
    assert reply["turn_id"] == idea["active_turn"]["id"]
    assert [m["seq"] for m in finished["messages"]] == [1, 2]
    assert stored_idea(idea["id"]).agent_session_id == "sess-42"
    turn = stored_turn(idea["active_turn"]["id"])
    assert (turn.status, turn.session_reset, turn.finished_at is not None) == ("succeeded", False, True)


def test_second_turn_resumes_the_session_with_the_transcript(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar PDF")
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-1")
        requester = get_user().id

        async def second(session: AsyncSession) -> None:
            locked = await discover.lock_idea(session, uuid.UUID(idea["id"]))
            step = await discover.check_can_start_turn(session, locked)
            message = await discover.add_message(
                session, locked, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body="Só admins"
            )
            turn = await discover.start_turn(
                session, locked, DiscoverTurnKind.CHAT, message, step, requested_by=requester
            )
            await session.commit()
            await orchestrator.dispatch_discover_turn(session, locked, turn)

        run_in_app(client, second)
        dispatch = runner.receive_json()

    assert dispatch["session_id"] == "sess-1"
    assert dispatch["message"] == "Só admins"
    assert dispatch["transcript"] == f"### Usuário\nExportar PDF\n\n### Agente\n{TEXT_REPLY['text']}"


def second_turn_dispatch(
    client: TestClient, project: dict, first_model: uuid.UUID, second_model: uuid.UUID | None, before_second: Callable[[], None] | None = None
) -> dict:
    """Runs a first turn on `first_model`, switches the project's agents to `second_model`, and returns the
    second turn's dispatch."""

    def use(model_id: uuid.UUID | None) -> None:
        async def work(session: AsyncSession) -> None:
            await session.execute(update(Agent).where(Agent.project_id == uuid.UUID(project["id"])).values(model_id=model_id))
            await session.commit()

        run_db(work)

    use(first_model)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar PDF")
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-1")
        use(second_model)
        if before_second is not None:
            before_second()
        requester = get_user().id

        async def second(session: AsyncSession) -> None:
            locked = await discover.lock_idea(session, uuid.UUID(idea["id"]))
            step = await discover.check_can_start_turn(session, locked)
            message = await discover.add_message(
                session, locked, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body="Só admins"
            )
            turn = await discover.start_turn(
                session, locked, DiscoverTurnKind.CHAT, message, step, requested_by=requester
            )
            await session.commit()
            await orchestrator.dispatch_discover_turn(session, locked, turn)

        run_in_app(client, second)
        dispatch: dict = runner.receive_json()
    return dispatch


def test_changing_the_model_does_not_resume_the_session(client: TestClient) -> None:
    project = make_project(client)
    first = make_model(with_profile=False, identifier="model-a")
    second = make_model(with_profile=False, identifier="model-b")
    dispatch = second_turn_dispatch(client, project, first, second)

    assert dispatch["session_id"] is None
    assert dispatch["transcript"] == f"### Usuário\nExportar PDF\n\n### Agente\n{TEXT_REPLY['text']}"


def test_changing_the_provider_profile_does_not_resume_the_session(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(identifier="glm-4.6")

    def unlink_profile() -> None:
        async def work(session: AsyncSession) -> None:
            await session.execute(update(ModelCatalogEntry).where(ModelCatalogEntry.id == model).values(provider_profile_id=None))
            await session.commit()

        run_db(work)

    # Same model identifier throughout: only its provider profile changes between the turns.
    dispatch = second_turn_dispatch(client, project, model, model, before_second=unlink_profile)

    assert dispatch["session_id"] is None
    assert dispatch["transcript"].startswith("### Usuário\nExportar PDF")


def test_same_model_and_profile_keeps_resuming_the_session(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(identifier="glm-4.6")
    dispatch = second_turn_dispatch(client, project, model, model)

    assert dispatch["session_id"] == "sess-1"


def test_changing_the_effort_bumps_the_version_and_keeps_resuming_the_session(client: TestClient) -> None:
    project = make_project(client)

    async def create_model_with_efforts(session: AsyncSession) -> uuid.UUID:
        model = ModelCatalogEntry(
            title="Effort model",
            identifier="effort-model",
            available_efforts=["low", "high"],
        )
        session.add(model)
        await session.commit()
        return model.id

    model = run_db(create_model_with_efforts)

    async def assign(session: AsyncSession) -> None:
        await session.execute(
            update(Agent).where(Agent.project_id == uuid.UUID(project["id"])).values(model_id=model)
        )
        await session.commit()

    run_db(assign)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar PDF")
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-1")
        discover_agent = next(
            a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Discover"
        )
        changed = client.patch(
            f"/api/v1/projects/{project['id']}/agents/{discover_agent['id']}", json={"effort": "high"}
        ).json()
        assert (changed["effort"], changed["version"]) == ("high", 2)

        requester = get_user().id

        async def second(session: AsyncSession) -> None:
            locked = await discover.lock_idea(session, uuid.UUID(idea["id"]))
            step = await discover.check_can_start_turn(session, locked)
            message = await discover.add_message(
                session, locked, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body="Só admins"
            )
            turn = await discover.start_turn(
                session, locked, DiscoverTurnKind.CHAT, message, step, requested_by=requester
            )
            assert turn.agent_snapshot["effort"] == "high"
            await session.commit()
            await orchestrator.dispatch_discover_turn(session, locked, turn)

        run_in_app(client, second)
        dispatch = runner.receive_json()

    # Only the effort changed between the turns, so the session is still resumable.
    assert dispatch["session_id"] == "sess-1"
    assert dispatch["transcript"] == f"### Usuário\nExportar PDF\n\n### Agente\n{TEXT_REPLY['text']}"


def test_legacy_snapshot_without_harness_resumes_claude_session(client: TestClient) -> None:
    project = make_project(client)
    claude_model = make_model(with_profile=False, identifier="sonnet-shared")

    async def set_agent_model(session: AsyncSession) -> None:
        await session.execute(
            update(Agent).where(Agent.project_id == uuid.UUID(project["id"])).values(model_id=claude_model)
        )
        await session.commit()

    run_db(set_agent_model)
    idea = make_idea(client, project["id"], "Exportar PDF", dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, TEXT_REPLY, session_id="sess-legacy")

    async def strip_harness_from_previous_snapshot(session: AsyncSession) -> str | None:
        turn = await session.scalar(
            select(DiscoverTurn).where(DiscoverTurn.idea_id == uuid.UUID(idea["id"])).limit(1)
        )
        assert turn is not None
        legacy_snapshot = {k: v for k, v in turn.agent_snapshot.items() if k != "harness"}
        turn.agent_snapshot = legacy_snapshot
        await session.flush()

        stored = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        step = await discover.discover_step(session, stored.project_id, stored.kind)
        assert step is not None
        return await discover.resumed_session_id(session, stored, step.agent.snapshot())

    assert run_in_app(client, strip_harness_from_previous_snapshot) == "sess-legacy"


def test_switching_harness_with_same_model_invalidates_session(client: TestClient) -> None:
    project = make_project(client)

    async def create_same_identifier_models(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
        claude_entry = ModelCatalogEntry(
            title="Claude Shared",
            identifier="shared-sonnet",
            harness=ModelHarness.CLAUDE,
        )
        agy_entry = ModelCatalogEntry(
            title="Agy Shared",
            identifier="shared-sonnet",
            harness=ModelHarness.AGY,
        )
        session.add_all([claude_entry, agy_entry])
        await session.commit()
        return claude_entry.id, agy_entry.id

    claude_id, agy_id = run_db(create_same_identifier_models)

    async def assign(session: AsyncSession, model_id: uuid.UUID) -> None:
        await session.execute(
            update(Agent).where(Agent.project_id == uuid.UUID(project["id"])).values(model_id=model_id)
        )
        await session.commit()

    run_db(lambda s: assign(s, claude_id))
    idea = make_idea(client, project["id"], "Exportar PDF", dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, TEXT_REPLY, session_id="sess-claude")

    # Switching claude -> agy with the exact same model identifier must invalidate resume.
    run_db(lambda s: assign(s, agy_id))

    async def start_followup(session: AsyncSession, body: str) -> str | None:
        locked = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        message = await discover.add_message(
            session, locked, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body=body
        )
        turn = await discover.start_turn(session, locked, DiscoverTurnKind.CHAT, message)
        return turn.resumed_session_id

    assert run_in_app(client, lambda s: start_followup(s, "Agora em agy")) is None

    # Finish turn under agy with a new session, then verify agy -> agy resumes and agy -> claude invalidates.
    latest = get_idea(client, idea["id"])
    finish_discover_turn(client, latest, TEXT_REPLY, session_id="sess-agy")

    async def check_resume_for_model(session: AsyncSession, model_id: uuid.UUID) -> str | None:
        await session.execute(
            update(Agent).where(Agent.project_id == uuid.UUID(project["id"])).values(model_id=model_id)
        )
        await session.flush()
        locked = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        step = await discover.discover_step(session, locked.project_id, locked.kind)
        assert step is not None
        return await discover.resumed_session_id(session, locked, step.agent.snapshot())

    assert run_in_app(client, lambda s: check_resume_for_model(s, agy_id)) == "sess-agy"
    assert run_in_app(client, lambda s: check_resume_for_model(s, claude_id)) is None


def test_questions_reply_creates_a_pending_card(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    questions = {
        "type": "questions",
        "text": "Preciso decidir duas coisas:",
        "questions": [
            {
                "question": "Qual formato?",
                "header": "Formato",
                "multiSelect": False,
                "options": [{"label": "PDF", "description": "", "recommended": True}, {"label": "CSV", "description": ""}],
            }
        ],
    }
    finished = finish_discover_turn(client, idea, questions)
    card = finished["messages"][-1]
    assert (card["author"], card["kind"], card["body"]) == ("agent", "questions", "Preciso decidir duas coisas:")
    assert card["payload"]["answered"] is False
    assert [o["label"] for o in card["payload"]["questions"][0]["options"]] == ["PDF", "CSV"]


def test_invalid_envelope_falls_back_to_raw_text(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finished = finish_discover_turn(client, idea, "Resposta solta, sem envelope")
    reply = finished["messages"][-1]
    assert (reply["kind"], reply["body"]) == ("text", "Resposta solta, sem envelope")


def test_failed_turn_marks_the_message_and_adds_an_error(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finished = finish_discover_turn(client, idea, "", status="failed", error="claude: rate limited", session_id=None)
    origin, error = finished["messages"]
    assert (origin["author"], origin["state"]) == ("user", "failed")
    assert (error["author"], error["kind"]) == ("system", "error")
    assert "claude: rate limited" in error["body"]
    assert finished["active_turn"] is None
    assert stored_idea(idea["id"]).agent_session_id is None


def test_cancelled_finish_marks_the_message_interrupted(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finished = finish_discover_turn(client, idea, "", status="cancelled")
    assert [m["state"] for m in finished["messages"]] == ["interrupted"]
    assert finished["active_turn"] is None


def test_stale_finish_is_ignored(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        late = {
            "type": "DISCOVER_FINISHED",
            "job_id": dispatch["job_id"],
            "idea_id": idea["id"],
            "turn_id": dispatch["turn_id"],
            "status": "failed",
            "output": "",
            "error": "late",
        }
        runner.send_json(late)
        runner.send_json({**late, "job_id": str(uuid.uuid4()), "turn_id": str(uuid.uuid4())})  # unknown job
        sync_runner(runner)
    after = get_idea(client, idea["id"])
    assert [(m["author"], m["state"]) for m in after["messages"]] == [("user", "normal"), ("agent", "normal")]
    assert stored_turn(dispatch["turn_id"]).status == "succeeded"


def test_session_reset_is_recorded(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"])
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-new", session_reset=True)
    assert stored_turn(idea["active_turn"]["id"]).session_reset is True
    assert stored_idea(idea["id"]).agent_session_id == "sess-new"


def test_runner_loss_fails_active_turns(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"])
        runner.receive_json()
        assert manager.runners_for(uuid.UUID(project["id"]))[0].active_jobs != {}

    wait_for(lambda: get_idea(client, idea["id"])["active_turn"] is None)
    after = get_idea(client, idea["id"])
    origin, error = after["messages"]
    assert origin["state"] == "failed"
    assert (error["kind"], error["body"]) == ("error", "Runner desconectado")
    assert stored_turn(idea["active_turn"]["id"]).status == "failed"


def test_dispatch_without_runner_fails_the_turn(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"])
    assert idea["active_turn"] is None
    assert [(m["kind"], m["state"]) for m in idea["messages"]] == [("text", "failed"), ("error", "normal")]


def test_log_stream_with_idea_id_is_broadcast(client: TestClient) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        runner.send_json(
            {"type": "LOG_STREAM", "job_id": dispatch["job_id"], "idea_id": idea["id"], "stream": "stdout", "chunk": "Lendo src/"}
        )
        log = receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")
    assert log == {"type": "DISCOVER_LOG", "idea_id": idea["id"], "turn_id": dispatch["turn_id"], "chunk": "Lendo src/"}


def test_close_turn_stores_the_draft(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar PDF")
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        start_close_turn(client, idea["id"])
        dispatch = runner.receive_json()
        assert (dispatch["kind"], dispatch["message"]) == ("close", DISCOVER_CLOSE_INSTRUCTION)
        assert get_idea(client, idea["id"])["messages"][-1]["payload"] == {"status": "generating"}
        prd = {"type": "prd", "title": "Exportar PDF", "objective": "Permitir exportar.", "prd": "# Exportar PDF"}
        finished = finish_discover_turn(client, idea, prd, runner=runner)

    status = finished["messages"][-1]
    assert (status["kind"], status["payload"], status["body"]) == ("prd_status", {"status": "ready"}, "PRD gerado")
    draft = finished["draft"]
    assert (draft["title"], draft["objective"], draft["prd"]) == ("Exportar PDF", "Permitir exportar.", "# Exportar PDF")
    assert draft["drafted_at"] is not None


def test_invalid_close_reply_fails_the_close(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, TEXT_REPLY)
    with runner_online(client, project) as runner:
        start_close_turn(client, idea["id"])
        runner.receive_json()
        finished = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
    status = [m for m in finished["messages"] if m["kind"] == "prd_status"][-1]
    assert status["payload"] == {"status": "failed"}
    assert finished["messages"][-1]["body"] == "Resposta de fechamento inválida"
    assert finished["draft"] is None
    assert stored_turn(status["turn_id"]).status == "failed"


async def _start_chat(session: AsyncSession, idea_id: str) -> None:
    """Starts a chat turn for the idea's last message without dispatching it (no runner involved)."""
    idea = await discover.lock_idea(session, uuid.UUID(idea_id))
    message = (await discover.list_messages(session, idea.id))[-1]
    await discover.start_turn(session, idea, DiscoverTurnKind.CHAT, message)


def test_technical_turn_carries_the_epic_context(client: TestClient) -> None:
    """Feature 029: a technical turn runs the technical agent with the PRD and current decisions."""
    from tests.conftest import make_epic

    project = make_project(client)
    epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 Login")
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"
    decisions = {
        "type": "decisions",
        "summary": "Resumo",
        "decisions": [
            {"title": "OAuth", "description": "d", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}
        ],
    }
    with runner_online(client, project) as runner:
        client.post(f"{base}/technical/start")
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        idea = get_idea(client, first["idea_id"])
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(f"{base}/technical/close").status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, idea, decisions, runner=runner)

    default_link = project["repositories"][0]
    assert first["conversation_kind"] == "technical" and first["kind"] == "chat"
    assert first["context"] == {
        "prd": "# PRD\n- RF-01 Login",
        "technical_summary": None,
        "repositories": [
            {
                "label": default_link["label"],
                "slug": default_link["repo_slug"],
                "folder": default_link["repo_slug"].rsplit("/", 1)[-1],
                "base_branch": default_link["default_branch"],
            }
        ],
        "decisions": [],
        "round_kind": "initial",
        "objective": None,
    }
    assert first["step"]["name"] == "Arquiteto técnico"
    # No slot is taken: the turn is not in the project's slot queue.
    assert client.get(f"/api/v1/projects/{project['id']}/slot-queue").json()["items"] == []

    async def context(session: AsyncSession) -> dict[str, object]:
        from app.services import epic_technical

        found = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert found is not None
        return await epic_technical.turn_context(session, found)

    after = run_db(context)
    assert after["technical_summary"] == "Resumo"
    assert after["decisions"] == [
        {
            "key": "D1",
            "approved": False,
            "version": 1,
            "title": "OAuth",
            "description": "d",
            "requirement_refs": ["RF-01"],
            "repositories": [{"id": default_link["id"], "label": default_link["label"], "unlinked": False}],
            "cross_cutting": False,
            "tradeoffs": "t",
            "impacts": "i",
            "adr": None,
        }
    ]


# ---------- restart (recomeçar conversas, D2/D5) ----------

PRD = {"type": "prd", "title": "Exportar PDF", "objective": "Relatórios em PDF.", "prd": "# PRD"}


def six_message_idea(client: TestClient, project: dict, runner: Any) -> dict:
    """An idea with three exchanges (user 1, agent 2, user 3, agent 4, user 5, agent 6), the session `sess-3`."""
    idea = make_idea(client, project["id"], "Exportar PDF")
    sync_runner(runner)
    for i, text in enumerate(("Só admins", "Em lote"), start=1):
        finish_discover_turn(client, idea, {"type": "text", "text": f"Resposta {i}"}, runner=runner, session_id=f"sess-{i}")
        response = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": text})
        assert response.status_code == 202, response.text
        sync_runner(runner)
    finished = finish_discover_turn(client, idea, {"type": "text", "text": "Resposta 3"}, runner=runner, session_id="sess-3")
    assert [(m["seq"], m["author"]) for m in finished["messages"]] == [
        (1, "user"), (2, "agent"), (3, "user"), (4, "agent"), (5, "user"), (6, "agent")
    ]
    return finished


def preview(idea: dict, seq: int) -> RestartPreview:
    message = next(m for m in idea["messages"] if m["seq"] == seq)

    async def work(session: AsyncSession) -> RestartPreview:
        return await discover.restart_preview(session, uuid.UUID(idea["id"]), uuid.UUID(message["id"]))

    return run_db(work)


def test_restart_impact_counts_the_reply_and_everything_after_it(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)

    second, last = preview(idea, 4), preview(idea, 6)
    assert (second.messages_count, second.draft_discarded) == (3, False)
    assert (last.messages_count, last.draft_discarded) == (1, False)
    assert preview(idea, 2).messages_count == 5


def test_restart_impact_discards_only_a_draft_generated_after_the_cut(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        drafted = finish_discover_turn(client, idea, PRD, runner=runner)

    assert drafted["draft"] is not None
    # Every agent reply came before the close turn, so restarting from any of them discards the draft.
    assert preview(drafted, 6) == RestartPreview(
        message_id=uuid.UUID(drafted["messages"][5]["id"]), messages_count=2, draft_discarded=True
    )


def test_restart_impact_keeps_a_draft_generated_before_the_cut(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        finish_discover_turn(client, idea, PRD, runner=runner)
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais um detalhe"})
        later = finish_discover_turn(client, idea, {"type": "text", "text": "Anotado"}, runner=runner)

    assert later["draft"] is not None and later["messages"][-1]["seq"] == 9
    assert preview(later, 9) == RestartPreview(
        message_id=uuid.UUID(later["messages"][-1]["id"]), messages_count=1, draft_discarded=False
    )


def test_restart_impact_ignores_archived_messages(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)

    async def archive_last(session: AsyncSession) -> None:
        await session.execute(
            update(DiscoverMessage)
            .where(DiscoverMessage.idea_id == uuid.UUID(idea["id"]), DiscoverMessage.seq >= 5)
            .values(archived_at=utcnow())
        )

    run_db(archive_last)
    assert preview(idea, 4).messages_count == 1


def restart(client: TestClient, idea: dict, seq: int, actor_id: uuid.UUID | None = None) -> dict:
    """discover.restart_from on the app's loop (it dispatches), from the idea's message at `seq`."""
    message = next(m for m in idea["messages"] if m["seq"] == seq)

    async def work(session: AsyncSession) -> dict:
        read = await discover.restart_from(session, uuid.UUID(idea["id"]), uuid.UUID(message["id"]), actor_id)
        return read.model_dump(mode="json")

    return run_in_app(client, work)


def stored_messages(idea_id: str) -> list[DiscoverMessage]:
    async def work(session: AsyncSession) -> list[DiscoverMessage]:
        rows = await session.scalars(
            select(DiscoverMessage).where(DiscoverMessage.idea_id == uuid.UUID(idea_id)).order_by(DiscoverMessage.seq)
        )
        return list(rows.all())

    return run_db(work)


def restarts_of(idea_id: str) -> list[DiscoverRestart]:
    async def work(session: AsyncSession) -> list[DiscoverRestart]:
        return list((await session.scalars(select(DiscoverRestart).where(DiscoverRestart.idea_id == uuid.UUID(idea_id)))).all())

    return run_db(work)


def test_restart_from_the_second_reply_archives_it_and_everything_after(client: TestClient) -> None:
    project = make_project(client)
    # The restart runs on the actor's machines, so the actor is the user whose runner is online.
    actor = get_user()
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        restarted = restart(client, idea, 4, actor.id)
        dispatch = runner.receive_json()
        # Read while the runner is online: losing it would fail the new turn with an error message.
        stored = stored_messages(idea["id"])

    # CA-01: only what came before the reply is left, and a new turn answers the message before it.
    assert [m["seq"] for m in restarted["messages"]] == [1, 2, 3]
    assert restarted["active_turn"]["kind"] == "chat" and restarted["messages"][-1]["turn_id"] == restarted["active_turn"]["id"]
    # CA-05: a new session that carries only the active history.
    assert dispatch["type"] == "DISCOVER_DISPATCH" and dispatch["turn_id"] == restarted["active_turn"]["id"]
    assert (dispatch["session_id"], dispatch["message"]) == (None, "Só admins")
    assert dispatch["transcript"] == "### Usuário\nExportar PDF\n\n### Agente\nResposta 1"
    assert stored_turn(restarted["active_turn"]["id"]).resumed_session_id is None
    assert stored_idea(idea["id"]).agent_session_id is None

    # Archived, not deleted, and linked to the audited restart.
    (row,) = restarts_of(idea["id"])
    assert (row.message_id, row.actor_id, row.created_at is not None) == (uuid.UUID(idea["messages"][3]["id"]), actor.id, True)
    assert row.impact == {"messages_count": 3, "draft_discarded": False, "reopens_product": False, **NOTHING_REVERTED}
    assert [(m.seq, m.archived_at is not None, m.restart_id) for m in stored] == [
        (1, False, None), (2, False, None), (3, False, None), (4, True, row.id), (5, True, row.id), (6, True, row.id)
    ]


def test_restart_from_the_last_reply_archives_only_it(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        restarted = restart(client, idea, 6)
        dispatch = runner.receive_json()
        # The new reply lands after the archived one.
        finished = finish_discover_turn(client, idea, {"type": "text", "text": "Outra resposta"}, runner=runner)

    assert [m["seq"] for m in restarted["messages"]] == [1, 2, 3, 4, 5]
    assert dispatch["message"] == "Em lote" and dispatch["session_id"] is None
    assert [(m["seq"], m["body"]) for m in finished["messages"][-2:]] == [(5, "Em lote"), (7, "Outra resposta")]
    assert restarts_of(idea["id"])[0].impact == {"messages_count": 1, "draft_discarded": False, "reopens_product": False, **NOTHING_REVERTED}


def test_restart_answers_the_question_card_again(client: TestClient) -> None:
    project = make_project(client)
    questions = {
        "type": "questions",
        "questions": [{"question": "Formato?", "header": "Formato", "options": [{"label": "PDF"}, {"label": "CSV"}]}],
    }
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        asked = finish_discover_turn(client, idea, questions, runner=runner)
        restarted = restart(client, asked, 2)
        dispatch = runner.receive_json()

    # The pending card is archived with the cut: nothing is pending any more.
    assert [m["seq"] for m in restarted["messages"]] == [1]
    assert dispatch["message"] == "Exportar"


def test_restart_during_a_turn_is_refused_and_archives_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
        with pytest.raises(TurnInProgressError):
            restart(client, idea, 4)

    assert all(m.archived_at is None for m in stored_messages(idea["id"]))
    assert restarts_of(idea["id"]) == []


def test_restart_without_runner_is_refused_and_archives_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)

    with pytest.raises(NoRunnerError) as refused:
        restart(client, idea, 4)
    assert refused.value.detail == "Nenhum Local Runner online para este projeto"
    assert all(m.archived_at is None for m in stored_messages(idea["id"]))
    assert stored_idea(idea["id"]).agent_session_id == "sess-3"
    assert restarts_of(idea["id"]) == []


def test_restart_before_the_draft_clears_it(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        client.post(f"/api/v1/ideas/{idea['id']}/close")
        drafted = finish_discover_turn(client, idea, PRD, runner=runner)
        restarted = restart(client, drafted, 6)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

    # CA-06: the draft is gone and the idea cannot be confirmed until a new PRD is generated.
    assert restarted["draft"] is None
    stored = stored_idea(idea["id"])
    assert (stored.draft_title, stored.draft_objective, stored.draft_prd, stored.drafted_at) == (None, None, None, None)
    assert restarts_of(idea["id"])[0].impact == {"messages_count": 2, "draft_discarded": True, "reopens_product": False, **NOTHING_REVERTED}
    refused = client.post(f"/api/v1/ideas/{idea['id']}/confirm", json={"title": "T", "prd": "P"})
    assert refused.status_code == 409 and refused.json()["code"] == "no_draft"


def test_restart_keeps_the_turns_and_their_usage(client: TestClient) -> None:
    project = make_project(client)
    usage = {"state": "complete", "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 0,
             "cache_write_tokens": 0, "cost_usd": 0.5, "models": []}
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        replied = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, usage=usage)
        restart(client, replied, 2)
        runner.receive_json()

    async def totals(session: AsyncSession) -> tuple[int, float]:
        turns = select(DiscoverTurn.id).where(DiscoverTurn.idea_id == uuid.UUID(idea["id"]))
        count = await session.scalar(select(func.count()).select_from(DiscoverTurn).where(DiscoverTurn.id.in_(turns)))
        cost = await session.scalar(select(func.sum(UsageRecord.cost_usd)).where(UsageRecord.discover_turn_id.in_(turns)))
        return int(count or 0), float(cost or 0)

    # CA-14: the archived reply's turn and its cost still count for the idea.
    assert run_db(totals) == (2, 0.5)


def test_usage_of_a_turn_failed_by_the_backend_records_the_turn_status(client: TestClient) -> None:
    """Issue #467: the runner says success, but an empty reply fails the turn in finish_turn; the call is
    recorded with the turn's final status, so it counts as waste."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        turn_id = idea["active_turn"]["id"]
        finish_discover_turn(client, idea, "   ", runner=runner, status="success")

    async def recorded_status(session: AsyncSession) -> str | None:
        return await session.scalar(
            select(UsageRecord.run_status).where(UsageRecord.discover_turn_id == uuid.UUID(turn_id))
        )

    assert stored_turn(turn_id).status.value == "failed"
    assert run_db(recorded_status) == "failed"


def test_restart_rejects_what_is_not_an_active_agent_reply(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        other = make_idea(client, project["id"], "Outra")
        sync_runner(runner)
        restart(client, idea, 6)
        runner.receive_json()

    for seq in (1, 3, 6):  # user messages, and the already archived reply
        with pytest.raises(MessageNotRestartableError):
            restart(client, idea, seq)
    foreign = {**other, "messages": [{**idea["messages"][1], "seq": 99}]}
    with pytest.raises(MessageNotRestartableError):
        restart(client, foreign, 99)


# ---------- retry a failed turn (tentar novamente, D4) ----------


def retry_turn(client: TestClient, idea_id: str, turn_id: str) -> dict:
    """discover.retry_turn on the app's loop (it dispatches)."""

    async def work(session: AsyncSession) -> dict:
        read = await discover.retry_turn(session, uuid.UUID(idea_id), uuid.UUID(turn_id))
        return read.model_dump(mode="json")

    return run_in_app(client, work)


def failed_turn_id(idea: dict) -> str:
    """The turn of the idea's last (error) message."""
    error = idea["messages"][-1]
    assert error["kind"] == "error"
    return str(error["turn_id"])


def test_retry_after_a_restart_runs_the_same_trigger_and_keeps_the_archive(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = six_message_idea(client, project, runner)
        restart(client, idea, 4)
        runner.receive_json()
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom", session_id=None)
        turn_id = failed_turn_id(failed)
        retried = retry_turn(client, idea["id"], turn_id)
        dispatch = runner.receive_json()
        stored = stored_messages(idea["id"])

    # CA-07: the same trigger runs again in a new turn, without a new restart.
    trigger = next(m for m in failed["messages"] if m["seq"] == 3)
    assert stored_turn(retried["active_turn"]["id"]).trigger_message_id == uuid.UUID(trigger["id"])
    assert retried["active_turn"]["id"] != turn_id and retried["active_turn"]["kind"] == "chat"
    assert (dispatch["turn_id"], dispatch["message"]) == (retried["active_turn"]["id"], "Só admins")
    assert len(restarts_of(idea["id"])) == 1
    # The error is archived with no restart; the restart's archive is untouched.
    assert [m["seq"] for m in retried["messages"]] == [1, 2, 3]
    assert retried["messages"][-1]["state"] == "normal"
    (row,) = restarts_of(idea["id"])
    assert [(m.seq, m.archived_at is not None, m.restart_id) for m in stored] == [
        (1, False, None), (2, False, None), (3, False, None),
        (4, True, row.id), (5, True, row.id), (6, True, row.id), (7, True, None),
    ]


def test_retry_runs_a_system_trigger_again(client: TestClient) -> None:
    from tests.conftest import make_epic

    project = make_project(client)
    epic = make_epic(client, project["id"])
    with runner_online(client, project) as runner:
        client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/start")
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        idea = get_idea(client, first["idea_id"])
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        retried = retry_turn(client, idea["id"], failed_turn_id(failed))
        dispatch = runner.receive_json()

    assert failed["messages"][0]["author"] == "system"
    assert [(m["author"], m["kind"]) for m in retried["messages"]] == [("system", "text")]
    assert retried["messages"][0]["turn_id"] == retried["active_turn"]["id"]
    assert dispatch["message"] == first["message"] and dispatch["kind"] == "chat"


def test_retry_refuses_succeeded_close_turns_cancelled_and_older_turns(client: TestClient) -> None:
    prd_reply = {"type": "prd", "title": "Exportar", "objective": "Exportar dados", "prd": "# PRD\n\nTexto."}
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        older = failed_turn_id(failed)
        retry_turn(client, idea["id"], older)
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        start_close_turn(client, idea["id"])
        sync_runner(runner)
        closed = finish_discover_turn(client, idea, prd_reply, runner=runner)
        for turn_id in (closed["messages"][-1]["turn_id"], older):
            with pytest.raises(NotRetryableError):
                retry_turn(client, idea["id"], turn_id)
        with pytest.raises(NotFoundError):
            retry_turn(client, idea["id"], str(uuid.uuid4()))

    assert stored_turn(closed["messages"][-1]["turn_id"]).kind == "close"
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["messages"] == closed["messages"]

    # Cancelled and older turns remain non-retryable while refining.
    with runner_online(client, project) as runner:
        idea2 = make_idea(client, project["id"], "Cancelar")
        sync_runner(runner)
        active = get_idea(client, idea2["id"])["active_turn"]["id"]
        cancelled = client.post(f"/api/v1/ideas/{idea2['id']}/turns/{active}/cancel").json()
        assert cancelled["retry_turn_id"] is None
        with pytest.raises(NotRetryableError):
            retry_turn(client, idea2["id"], active)


def test_retry_close_preserves_kind_and_archives_failed_status(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        start_close_turn(client, idea["id"])
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom close")
        turn_id = failed_turn_id(failed)

        retried = retry_turn(client, idea["id"], turn_id)
        dispatch = runner.receive_json()

    assert retried["active_turn"]["kind"] == "close"
    assert retried["active_turn"]["id"] != turn_id
    assert dispatch["kind"] == "close" and dispatch["message"] == DISCOVER_CLOSE_INSTRUCTION
    assert [(m["kind"], m["payload"]) for m in retried["messages"] if m["kind"] in ("error", "prd_status")] == [
        ("prd_status", {"status": "generating"})
    ]


def test_retry_without_runner_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
    turn_id = failed_turn_id(failed)

    with pytest.raises(NoRunnerError):
        retry_turn(client, idea["id"], turn_id)
    assert client.get(f"/api/v1/ideas/{idea['id']}").json()["messages"] == failed["messages"]
    assert stored_idea(idea["id"]).active_turn_id is None


# ---------- structured envelope normalization (feature 034, T018) ----------


def _seed_structured_normalizer(
    *,
    set_global: bool = True,
    identifier: str = "gemini-2.5-flash",
) -> uuid.UUID:
    """Seeds ProviderProfile, ModelCatalogEntry, and optionally AppSettings.structured_output_model_id via ORM."""
    from decimal import Decimal

    from app.core.crypto import encrypt
    from app.models import AppSettings, InstructorMode, ModelHarness, ProviderKind, ProviderProfile
    from app.models.app_settings import SINGLETON_ID

    async def work(session: AsyncSession) -> uuid.UUID:
        profile = ProviderProfile(
            name=f"NormProfile-{uuid.uuid4().hex[:8]}",
            provider=ProviderKind.GEMINI,
            base_url=None,
            token_encrypted=encrypt("sk-test-normalizer-secret"),
        )
        session.add(profile)
        await session.flush()
        model = ModelCatalogEntry(
            title=f"Normalizer-{uuid.uuid4().hex[:8]}",
            identifier=identifier,
            harness=ModelHarness.LITELLM if set_global else ModelHarness.CLAUDE,
            instructor_mode=InstructorMode.JSON,
            provider_profile_id=profile.id,
            input_price_per_mtok=Decimal("0.10"),
            output_price_per_mtok=Decimal("0.40"),
        )
        if not set_global:
            profile.provider = ProviderKind.ANTHROPIC
        session.add(model)
        await session.flush()
        if set_global:
            settings_row = await session.get(AppSettings, SINGLETON_ID)
            if settings_row is None:
                session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=model.id))
            else:
                settings_row.structured_output_model_id = model.id
        return model.id

    return run_db(work)


def _mock_json_completion(payload: dict[str, Any], *, prompt_tokens: int = 120, completion_tokens: int = 45) -> Any:
    import json as _json
    from litellm.types.utils import Choices, Message, ModelResponse, Usage

    return ModelResponse(
        id="resp_norm",
        choices=[Choices(index=0, message=Message(role="assistant", content=_json.dumps({"content": payload})))],
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def _backend_usage_records(project_id: str) -> list[UsageRecord]:
    from app.models import UsageSource

    async def work(session: AsyncSession) -> list[UsageRecord]:
        rows = await session.scalars(
            select(UsageRecord)
            .where(UsageRecord.project_id == uuid.UUID(project_id), UsageRecord.source == UsageSource.BACKEND)
            .order_by(UsageRecord.occurred_at)
        )
        return list(rows.all())

    return run_db(work)


def test_close_and_tech_close_recover_malformed_envelopes_and_record_backend_usage(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T018(a): PrdEnvelope recovery in CLOSE and DecisionsEnvelope recovery in TECH_CLOSE."""
    from app.services import structured_output
    from tests.conftest import make_epic

    _seed_structured_normalizer(set_global=True)
    project = make_project(client)

    # 1. CLOSE recovers malformed PrdEnvelope
    async def normalize_prd(**_kwargs: Any) -> Any:
        return _mock_json_completion(
            {
                "outcome": "extracted",
                "data": {
                    "type": "prd",
                    "title": "Exportar Relatórios PDF",
                    "objective": "Permitir exportação filtrada em PDF.",
                    "prd": "# Exportar Relatórios PDF\n## Requisitos\n- RF-01 Exportar",
                },
            }
        )

    monkeypatch.setattr(structured_output, "acompletion", normalize_prd)

    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar PDF")
        runner.receive_json()
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        start_close_turn(client, idea["id"])
        close_dispatch = runner.receive_json()
        malformed_prd = (
            "Aqui está o PRD consolidado:\n"
            "Título: Exportar Relatórios PDF\n"
            "Objetivo: Permitir exportação filtrada em PDF.\n"
            "# Exportar Relatórios PDF\n## Requisitos\n- RF-01 Exportar"
        )
        finished_close = finish_discover_turn(client, idea, malformed_prd, runner=runner)

    close_turn = stored_turn(close_dispatch["turn_id"])
    assert close_turn.status == "succeeded"
    assert close_turn.envelope_normalized is True
    assert finished_close["draft"] is not None
    assert finished_close["draft"]["title"] == "Exportar Relatórios PDF"
    assert finished_close["draft"]["objective"] == "Permitir exportação filtrada em PDF."
    assert "RF-01 Exportar" in finished_close["draft"]["prd"]
    assert finished_close["messages"][-1]["payload"] == {"status": "ready"}

    # 2. TECH_CLOSE recovers malformed DecisionsEnvelope and links UsageRecord to epic_id
    epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 Exportar")
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"

    async def normalize_decisions(**_kwargs: Any) -> Any:
        return _mock_json_completion(
            {
                "outcome": "extracted",
                "data": {
                    "type": "decisions",
                    "summary": "## Resumo Arquitetural\nRenderização assíncrona.",
                    "decisions": [
                        {
                            "key": "D1",
                            "title": "Motor PDF",
                            "description": "Usar WeasyPrint isolado.",
                            "requirement_refs": ["RF-01"],
                            "cross_cutting": False,
                            "tradeoffs": "Dependência nativa vs fidelidade CSS",
                            "impacts": "services/pdf.py",
                        }
                    ],
                },
            }
        )

    monkeypatch.setattr(structured_output, "acompletion", normalize_decisions)

    with runner_online(client, project) as runner:
        assert client.post(f"{base}/technical/start").status_code == 202
        first_tech = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        tech_idea = get_idea(client, first_tech["idea_id"])
        finish_discover_turn(client, tech_idea, TEXT_REPLY, runner=runner)
        assert client.post(f"{base}/technical/close").status_code == 202
        tech_close_dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        malformed_decisions = (
            "```json\n"
            '{"type": "decisions", "summary": "## Resumo Arquitetural\\nRenderização assíncrona.", '
            '"decisions": [{"title": "Motor PDF", "description": "Usar WeasyPrint isolado." INVALID\n'
            "```"
        )
        finish_discover_turn(client, tech_idea, malformed_decisions, runner=runner)

    tech_turn = stored_turn(tech_close_dispatch["turn_id"])
    assert tech_turn.status == "succeeded"
    assert tech_turn.envelope_normalized is True
    epic_body = client.get(base).json()
    assert epic_body["technical_revision"] == 1
    assert epic_body["technical_summary"] == "## Resumo Arquitetural\nRenderização assíncrona."
    assert [d["key"] for d in epic_body["decisions"]] == ["D1"]

    backend_records = _backend_usage_records(project["id"])
    assert len(backend_records) == 2
    prd_usage, tech_usage = backend_records
    assert prd_usage.epic_id is None
    assert prd_usage.stage_kind == "structured_fallback"
    assert prd_usage.agent_name == "Normalização estruturada"
    assert prd_usage.run_status == "success"
    assert prd_usage.input_tokens == 120 and prd_usage.output_tokens == 45
    assert tech_usage.epic_id == uuid.UUID(epic["id"])
    assert tech_usage.stage_kind == "structured_fallback"


def test_tech_close_domain_rejection_after_valid_parse_never_calls_normalizer(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T018(b) / FR-006: Structurally valid DecisionsEnvelope rejected by apply_decisions makes 0 normalizer calls."""
    from app.services import structured_output
    from tests.conftest import make_epic

    _seed_structured_normalizer(set_global=True)
    calls = 0

    async def fail_if_called(**_kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        raise AssertionError("Normalizer must not be called when structural parsing already succeeded (FR-006)")

    monkeypatch.setattr(structured_output, "acompletion", fail_if_called)

    project = make_project(client)
    epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 Login")
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"

    valid_decision = {
        "key": "D1",
        "title": "OAuth",
        "description": "Fluxo OAuth2",
        "requirement_refs": ["RF-01"],
        "tradeoffs": "Complexidade",
        "impacts": "auth.py",
    }

    with runner_online(client, project) as runner:
        # 1. Initial round: structurally valid DecisionsEnvelope missing required `summary`.
        assert client.post(f"{base}/technical/start").status_code == 202
        first = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        tech_idea = get_idea(client, first["idea_id"])
        finish_discover_turn(client, tech_idea, TEXT_REPLY, runner=runner)

        assert client.post(f"{base}/technical/close").status_code == 202
        close_1 = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        missing_summary_env = {"type": "decisions", "summary": "", "decisions": [valid_decision]}
        after_1 = finish_discover_turn(client, tech_idea, missing_summary_env, runner=runner)

        turn_1 = stored_turn(close_1["turn_id"])
        assert calls == 0
        assert turn_1.status == "failed"
        assert turn_1.envelope_normalized is False
        assert "resumo" in after_1["messages"][-1]["body"]

        # Close initial round validly so we can also test review round domain rejection.
        assert client.post(f"{base}/technical/close").status_code == 202
        sync_runner(runner)
        finish_discover_turn(
            client,
            tech_idea,
            {"type": "decisions", "summary": "## Arquitetura", "decisions": [valid_decision]},
            runner=runner,
        )
        assert client.get(base).json()["technical_revision"] == 1

        # 2. Review round: structurally valid DecisionsEnvelope removing unknown decision outside existing keys.
        assert client.post(f"{base}/technical/review", json={"revision": 1, "items": [{"key": "D1"}]}).status_code == 202
        sync_runner(runner)
        finish_discover_turn(client, tech_idea, TEXT_REPLY, runner=runner)

        assert client.post(f"{base}/technical/close").status_code == 202
        close_2 = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        invalid_review_env = {"type": "decisions", "decisions": [], "removed": ["D99"]}
        after_2 = finish_discover_turn(client, tech_idea, invalid_review_env, runner=runner)

        turn_2 = stored_turn(close_2["turn_id"])
        assert calls == 0
        assert turn_2.status == "failed"
        assert turn_2.envelope_normalized is False
        assert "não existem" in after_2["messages"][-1]["body"]

    assert _backend_usage_records(project["id"]) == []


def test_chat_selective_normalization_and_unrecoverable_close_refusal(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T018(c): Plain Markdown in CHAT makes 0 calls; broken questions JSON is normalized; UnrecoverableOutput fails close."""
    import json as _json
    from app.services import structured_output
    from tests.conftest import make_epic

    _seed_structured_normalizer(set_global=True)
    calls = 0

    project = make_project(client)

    with runner_online(client, project) as runner:
        # 1. Plain conversational Markdown (with python fence) in CHAT -> 0 normalizer calls (SC-004).
        async def fail_on_plain_md(**_kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            raise AssertionError("Plain Markdown chat must not invoke normalizer")

        monkeypatch.setattr(structured_output, "acompletion", fail_on_plain_md)

        idea = make_idea(client, project["id"], "Quero exportar relatórios")
        chat_1 = runner.receive_json()
        plain_md = "Ótima ideia! Veja um exemplo:\n```python\ncfg = {'type': 'questions', 'questions': []}\n```"
        after_md = finish_discover_turn(client, idea, plain_md, runner=runner)

        turn_md = stored_turn(chat_1["turn_id"])
        assert calls == 0
        assert turn_md.status == "succeeded"
        assert turn_md.envelope_normalized is False
        assert after_md["messages"][-1]["kind"] == "text"
        assert after_md["messages"][-1]["body"] == plain_md

        # 2. Invalid `questions` JSON attempt (5 options) in CHAT -> normalized into valid QuestionsEnvelope.
        async def normalize_questions(**_kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return _mock_json_completion(
                {
                    "outcome": "extracted",
                    "data": {
                        "type": "questions",
                        "text": "Escolha o formato principal:",
                        "questions": [
                            {
                                "header": "Formato",
                                "question": "Qual formato de exportação?",
                                "multiSelect": False,
                                "options": [
                                    {"label": "PDF", "description": "Documento paginado", "recommended": True},
                                    {"label": "CSV", "description": "Planilha simples"},
                                    {"label": "XLSX", "description": "Excel formatado"},
                                    {"label": "JSON / XML", "description": "Formatos estruturados"},
                                ],
                            }
                        ],
                    },
                }
            )

        monkeypatch.setattr(structured_output, "acompletion", normalize_questions)

        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Quais formatos?"}).status_code == 202
        chat_2 = runner.receive_json()
        five_options_attempt = _json.dumps(
            {
                "type": "questions",
                "text": "Escolha o formato principal:",
                "questions": [
                    {
                        "header": "Formato",
                        "question": "Qual formato de exportação?",
                        "multiSelect": False,
                        "options": [
                            {"label": "PDF", "description": "Documento paginado"},
                            {"label": "CSV", "description": "Planilha simples"},
                            {"label": "XLSX", "description": "Excel"},
                            {"label": "JSON", "description": "API"},
                            {"label": "XML", "description": "Legado"},
                        ],
                    }
                ],
            }
        )
        after_q = finish_discover_turn(client, idea, five_options_attempt, runner=runner)

        turn_q = stored_turn(chat_2["turn_id"])
        assert calls == 1
        assert turn_q.status == "succeeded"
        assert turn_q.envelope_normalized is True
        q_msg = after_q["messages"][-1]
        assert q_msg["kind"] == "questions"
        assert q_msg["payload"]["answered"] is False
        assert len(q_msg["payload"]["questions"][0]["options"]) == 4

        # Answer the pending question so we can run CLOSE next.
        assert (
            client.post(
                f"/api/v1/ideas/{idea['id']}/answers",
                json={"question_message_id": q_msg["id"], "answers": [{"index": 0, "selected": ["PDF"]}]},
            ).status_code
            == 202
        )
        runner.receive_json()
        monkeypatch.setattr(structured_output, "acompletion", fail_on_plain_md)
        finish_discover_turn(client, idea, "Perfeito, anotado.", runner=runner)

        # 3. UnrecoverableOutput in CLOSE and TECH_CLOSE fails with INVALID_CLOSE_REPLY without inventing data (SC-002).
        async def return_unrecoverable(**_kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return _mock_json_completion(
                {"outcome": "unrecoverable", "reason": "A resposta é apenas uma recusa sem conteúdo substantivo."}
            )

        monkeypatch.setattr(structured_output, "acompletion", return_unrecoverable)

        start_close_turn(client, idea["id"])
        close_unrec_dispatch = runner.receive_json()
        failed_close = finish_discover_turn(
            client, idea, "Desculpe, ainda não tenho informações suficientes para redigir o PRD.", runner=runner
        )
        close_unrec_turn = stored_turn(close_unrec_dispatch["turn_id"])
        assert close_unrec_turn.status == "failed"
        assert close_unrec_turn.envelope_normalized is False
        assert failed_close["draft"] is None
        assert failed_close["messages"][-1]["body"] == "Resposta de fechamento inválida"

        epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 PDF")
        base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"
        assert client.post(f"{base}/technical/start").status_code == 202
        tech_start = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        tech_idea = get_idea(client, tech_start["idea_id"])
        monkeypatch.setattr(structured_output, "acompletion", fail_on_plain_md)
        finish_discover_turn(client, tech_idea, "Analisando...", runner=runner)

        monkeypatch.setattr(structured_output, "acompletion", return_unrecoverable)
        assert client.post(f"{base}/technical/close").status_code == 202
        tech_unrec_dispatch = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
        failed_tech = finish_discover_turn(
            client, tech_idea, "Não consegui concluir as decisões técnicas agora.", runner=runner
        )
        tech_unrec_turn = stored_turn(tech_unrec_dispatch["turn_id"])
        assert tech_unrec_turn.status == "failed"
        assert tech_unrec_turn.envelope_normalized is False
        assert failed_tech["messages"][-1]["body"] == "Resposta de fechamento inválida"
        epic_after = client.get(base).json()
        assert epic_after["decisions"] == [] and epic_after["open_round"] is not None

    assert calls == 3
    assert len(_backend_usage_records(project["id"])) == 3


def test_start_turn_archives_active_errors_and_failed_prd_status_and_preserves_ready(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar")
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)

        # 1. A succeeded close leaves an active prd_status(ready) that must be preserved.
        start_close_turn(client, idea["id"])
        sync_runner(runner)
        finish_discover_turn(client, idea, PRD, runner=runner)

        # 2. A failed close leaves prd_status(failed) + error.
        start_close_turn(client, idea["id"])
        sync_runner(runner)
        finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")

        # 3. A cancelled close leaves prd_status(failed, body="Interrompido").
        start_close_turn(client, idea["id"])
        sync_runner(runner)
        running = get_idea(client, idea["id"])
        assert client.post(f"/api/v1/ideas/{idea['id']}/turns/{running['active_turn']['id']}/cancel").status_code == 200

        # Starting any new turn archives every active error and failed prd_status, keeping ready.
        resp = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Continuar"})
        assert resp.status_code == 202, resp.text
        reread = get_idea(client, idea["id"])
        stored = stored_messages(idea["id"])

    assert [m for m in reread["messages"] if m["kind"] == "error"] == []
    prd_statuses = [m for m in reread["messages"] if m["kind"] == "prd_status"]
    assert [(m["payload"]["status"], m["body"]) for m in prd_statuses] == [("ready", "PRD gerado")]
    archived_errors = [
        (m.kind, m.body, (m.payload or {}).get("status"), m.archived_at is not None, m.restart_id)
        for m in stored
        if m.kind in ("error", "prd_status")
    ]
    assert archived_errors == [
        ("prd_status", "PRD gerado", "ready", False, None),
        ("prd_status", "Falha ao gerar o PRD", "failed", True, None),
        ("error", "boom", None, True, None),
        ("prd_status", "Interrompido", "failed", True, None),
    ]



# ---------- the idea's context reaches the agent in every turn (epic a3d8de89, D8) ----------

RULES_FILE = ("regras.md", "# Regras\n\nO relatório sai em PDF, só para administradores.")
GLOSSARY_FILE = ("glossario.md", "Relatório: documento mensal.")
REFERENCE_LINK = {"url": "https://exemplo.com/pesquisa", "title": "Pesquisa", "description": "Entrevistas de 2024"}
IDEA_TEXT = "Exportar relatórios mensais"
IDEA_QUESTIONS = {
    "type": "questions",
    "text": "Uma decisão:",
    "questions": [
        {
            "question": "Qual formato?",
            "header": "Formato",
            "multiSelect": False,
            "options": [{"label": "PDF", "description": "Documento"}, {"label": "CSV", "description": "Planilha"}],
        }
    ],
}


def awaiting_idea_with_context(client: TestClient, project: dict) -> dict:
    """An idea `awaiting` with two files and a link, read back with the revision the start must confirm."""
    created = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": IDEA_TEXT})
    assert created.status_code == 201, created.text
    idea_id = created.json()["id"]
    files = [{"name": name, "content": content} for name, content in (RULES_FILE, GLOSSARY_FILE)]
    assert client.post(f"/api/v1/ideas/{idea_id}/files", json={"files": files}).status_code == 200
    assert client.post(f"/api/v1/ideas/{idea_id}/links", json=REFERENCE_LINK).status_code == 201
    return get_idea(client, idea_id)


def start_refinement(client: TestClient, idea: dict) -> Any:
    return client.post(f"/api/v1/ideas/{idea['id']}/start", json={"expected_revision": idea["context_revision"]})


def dispatched(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH"]


def last_agent_reply_url(idea: dict, action: str = "restart") -> str:
    reply = next(m for m in reversed(idea["messages"]) if m["author"] == "agent")
    return f"/api/v1/ideas/{idea['id']}/messages/{reply['id']}/{action}"


def test_the_first_turn_carries_the_files_and_the_links_but_not_the_text_again(client: TestClient) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project) as runner:
        started = start_refinement(client, idea)
        (dispatch,) = dispatched(runner)

    assert started.status_code == 202, started.text
    context = dispatch["idea_context"]
    assert dispatch["message"] == IDEA_TEXT
    assert context.startswith("## Contexto da ideia")
    assert f"===== INÍCIO DO ARQUIVO 1 de 2: {RULES_FILE[0]} =====\n{RULES_FILE[1]}\n===== FIM DO ARQUIVO 1 de 2" in context
    assert f"===== INÍCIO DO ARQUIVO 2 de 2: {GLOSSARY_FILE[0]} =====\n{GLOSSARY_FILE[1]}\n" in context
    assert "Título: Pesquisa\nEndereço: https://exemplo.com/pesquisa\nDescrição: Entrevistas de 2024" in context
    assert "O produto não leu o conteúdo desses links" in context
    assert IDEA_TEXT not in context


def test_every_turn_of_the_conversation_carries_the_same_context(client: TestClient) -> None:
    """Chat, answers, retry and restart: the context is part of every turn, not only of the first (RF-23)."""
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project) as runner:
        assert start_refinement(client, idea).status_code == 202
        (first,) = dispatched(runner)

        asked = finish_discover_turn(client, idea, IDEA_QUESTIONS, runner=runner)
        card = asked["messages"][-1]
        answers = {"question_message_id": card["id"], "answers": [{"index": 0, "selected": ["PDF"]}]}
        assert client.post(f"/api/v1/ideas/{idea['id']}/answers", json=answers).status_code == 202
        (answering,) = dispatched(runner)

        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só os admins"}).status_code == 202
        (chat,) = dispatched(runner)

        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom")
        failed_message = next(m for m in failed["messages"] if m["state"] == "failed")
        retried = client.post(f"/api/v1/ideas/{idea['id']}/messages/{failed_message['id']}/retry")
        assert retried.status_code == 202, retried.text
        (retry,) = dispatched(runner)

        replied = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(last_agent_reply_url(replied)).status_code == 202
        (restart,) = dispatched(runner)

    sent = [first, answering, chat, retry, restart]
    assert [d["kind"] for d in sent] == ["chat"] * 5
    assert first["idea_context"].startswith("## Contexto da ideia")
    assert [d["idea_context"] for d in sent] == [first["idea_context"]] * 5
    assert [d["session_id"] for d in (first, answering, chat, retry, restart)] == [None, "sess-1", "sess-1", "sess-1", None]


def drafted_with_context(client: TestClient, project: dict, runner: Any) -> tuple[dict, dict]:
    idea = awaiting_idea_with_context(client, project)
    assert start_refinement(client, idea).status_code == 202
    sync_runner(runner)
    replied = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
    assert client.post(f"/api/v1/ideas/{idea['id']}/close").status_code == 202
    close = next(m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH")
    return finish_discover_turn(client, replied, PRD, runner=runner), close


PRD = {"type": "prd", "title": "Exportar PDF", "objective": "Relatórios em PDF.", "prd": "# PRD\n\n## Problema"}


def test_the_close_and_the_reopened_epic_carry_the_context(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        drafted, close = drafted_with_context(client, project, runner)
        confirm = {k: PRD[k] for k in ("title", "objective", "prd")}
        assert client.post(f"/api/v1/ideas/{drafted['id']}/confirm", json=confirm).status_code == 201
        confirmed = get_idea(client, drafted["id"])
        restarted = client.post(last_agent_reply_url(confirmed))
        (reopened,) = dispatched(runner)

    assert restarted.status_code == 202, restarted.text
    assert close["kind"] == "close" and close["message"] == DISCOVER_CLOSE_INSTRUCTION
    assert close["idea_context"].startswith("## Contexto da ideia")
    assert reopened["kind"] == "chat" and reopened["idea_context"] == close["idea_context"]


def test_an_idea_without_context_sends_no_idea_context(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], IDEA_TEXT)
        (dispatch,) = dispatched(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"}).status_code == 202
        (second,) = dispatched(runner)

    assert dispatch["idea_context"] is None and second["idea_context"] is None


def test_the_technical_conversation_never_carries_the_idea_context(client: TestClient) -> None:
    from tests.conftest import make_epic

    project = make_project(client)
    epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 Login")
    with runner_online(client, project) as runner:
        client.post(f"/api/v1/projects/{project['id']}/epics/{epic['id']}/technical/start")
        (dispatch,) = dispatched(runner)
        technical = get_idea(client, dispatch["idea_id"])

    async def attach_context_to_the_technical_idea(session: AsyncSession) -> str | None:
        idea = await session.get(DiscoverIdea, uuid.UUID(technical["id"]))
        assert idea is not None
        session.add(DiscoverIdeaFile(idea_id=idea.id, name="a.md", name_key="a.md", content="x", char_count=1, byte_size=1))
        session.add(DiscoverIdeaLink(idea_id=idea.id, url="https://a.com", url_key="https://a.com"))
        await session.flush()
        return await discover.idea_context_text(session, idea)

    assert dispatch["conversation_kind"] == "technical" and dispatch["idea_context"] is None
    assert run_db(attach_context_to_the_technical_idea) is None


def test_the_usage_of_a_turn_with_context_is_recorded_on_the_turn(client: TestClient) -> None:
    """The context makes the prompt bigger: what the runner reports as consumed lands in the turn's UsageRecord,
    the one the existing consumption panel reads."""
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    usage = {
        "state": "complete", "input_tokens": 48_000, "output_tokens": 300, "cache_read_tokens": 0,
        "cache_write_tokens": 0, "cost_usd": 0.31, "models": [],
    }
    with runner_online(client, project) as runner:
        assert start_refinement(client, idea).status_code == 202
        sync_runner(runner)
        finished = finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, usage=usage)

    async def recorded(session: AsyncSession) -> list[tuple[int, int, float]]:
        rows = await session.execute(
            select(UsageRecord.input_tokens, UsageRecord.output_tokens, UsageRecord.cost_usd).where(
                UsageRecord.discover_turn_id.in_(select(DiscoverTurn.id).where(DiscoverTurn.idea_id == uuid.UUID(idea["id"])))
            )
        )
        return [(i, o, float(c)) for i, o, c in rows]

    assert finished["active_turn"] is None
    assert run_db(recorded) == [(48_000, 300, 0.31)]


def test_the_content_of_the_context_stays_out_of_the_logs(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with caplog.at_level(logging.DEBUG), runner_online(client, project) as runner:
        assert start_refinement(client, idea).status_code == 202
        (dispatch,) = dispatched(runner)

    assert RULES_FILE[1] in dispatch["idea_context"]
    logged = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (RULES_FILE[1], GLOSSARY_FILE[1], REFERENCE_LINK["description"]):
        assert secret not in logged
    # The address is stored in the context line (D9), so the drivers' own DEBUG echo of the INSERT carries it.
    app_logged = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith(("sqlalchemy", "aiosqlite")))
    assert REFERENCE_LINK["url"] not in app_logged


# ---------- the discreet message of what was read of the context (epic a3d8de89, D9) ----------

CONTEXT_BODY = "Contexto lido: 2 arquivos e 1 link"


def started_with_context(client: TestClient, project: dict, runner: Any) -> dict:
    """An idea with the context started and answered once: user 1, context 2, agent 3."""
    idea = awaiting_idea_with_context(client, project)
    assert start_refinement(client, idea).status_code == 202
    sync_runner(runner)
    return finish_discover_turn(client, idea, TEXT_REPLY, runner=runner, session_id="sess-1")


def context_lines(idea: dict) -> list[dict]:
    return [m for m in idea["messages"] if m["kind"] == "context"]


def test_starting_with_context_records_one_discreet_message_right_after_the_first(client: TestClient) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project) as runner:
        started = start_refinement(client, idea)
        (dispatch,) = dispatched(runner)

    assert started.status_code == 202, started.text
    first, line = started.json()["messages"]
    assert (first["seq"], first["author"], first["kind"], first["body"]) == (1, "user", "text", IDEA_TEXT)
    assert (line["seq"], line["author"], line["kind"], line["state"], line["turn_id"]) == (2, "system", "context", "normal", None)
    assert line["body"] == CONTEXT_BODY
    stored_files = {f["id"]: f for f in idea["context"]["files"]}
    assert [f["id"] for f in line["payload"]["files"]] == [f["id"] for f in idea["context"]["files"]]
    assert line["payload"] == {
        "files": [{"id": f["id"], "name": f["name"], "char_count": f["char_count"]} for f in stored_files.values()],
        "links": [{"id": idea["context"]["links"][0]["id"], "url": REFERENCE_LINK["url"], "title": REFERENCE_LINK["title"]}],
    }
    # The trigger of the turn is still the first message, and the line never reaches the agent.
    assert dispatch["message"] == IDEA_TEXT
    assert started.json()["active_turn"]["id"] == first["turn_id"]


def test_the_context_message_never_carries_the_content_of_the_files(client: TestClient) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project):
        started = start_refinement(client, idea)

    (line,) = context_lines(started.json())
    shown = f"{line['body']} {line['payload']}"
    for content in (RULES_FILE[1], GLOSSARY_FILE[1], REFERENCE_LINK["description"]):
        assert content not in shown
    assert {f["name"] for f in line["payload"]["files"]} == {RULES_FILE[0], GLOSSARY_FILE[0]}
    stored = next(m for m in stored_messages(idea["id"]) if m.kind == DiscoverMessageKind.CONTEXT)
    assert RULES_FILE[1] not in str(stored.payload) and GLOSSARY_FILE[1] not in str(stored.payload)


def test_the_body_counts_a_single_file_or_a_single_link_in_the_singular(client: TestClient) -> None:
    project = make_project(client)
    only_link = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": IDEA_TEXT}).json()
    assert client.post(f"/api/v1/ideas/{only_link['id']}/links", json=REFERENCE_LINK).status_code == 201
    only_file = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": IDEA_TEXT}).json()
    files = {"files": [{"name": RULES_FILE[0], "content": RULES_FILE[1]}]}
    assert client.post(f"/api/v1/ideas/{only_file['id']}/files", json=files).status_code == 200
    with runner_online(client, project):
        started = [start_refinement(client, get_idea(client, i["id"])).json() for i in (only_link, only_file)]

    assert [context_lines(idea)[0]["body"] for idea in started] == ["Contexto lido: 1 link", "Contexto lido: 1 arquivo"]
    assert [(len(context_lines(i)[0]["payload"]["files"]), len(context_lines(i)[0]["payload"]["links"])) for i in started] == [(0, 1), (1, 0)]


def test_an_idea_without_context_records_no_context_message(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": IDEA_TEXT}).json()
    with runner_online(client, project) as runner:
        started = start_refinement(client, get_idea(client, created["id"]))
        sync_runner(runner)
        finished = finish_discover_turn(client, created, TEXT_REPLY, runner=runner)

    assert started.status_code == 202, started.text
    assert [(m["seq"], m["kind"]) for m in started.json()["messages"]] == [(1, "text")]
    assert [(m["seq"], m["kind"]) for m in finished["messages"]] == [(1, "text"), (2, "text")]
    assert [m.kind for m in stored_messages(created["id"])] == [DiscoverMessageKind.TEXT, DiscoverMessageKind.TEXT]


def test_a_refused_start_records_no_context_message(client: TestClient) -> None:
    """No runner online: the start is refused before any write, so the line is not left behind."""
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)

    refused = start_refinement(client, idea)

    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "runner_offline"
    assert stored_messages(idea["id"]) == []


def test_restart_from_a_reply_keeps_the_first_two_messages(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = started_with_context(client, project, runner)
        assert client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só os admins"}).status_code == 202
        sync_runner(runner)
        replied = finish_discover_turn(client, idea, {"type": "text", "text": "Certo."}, runner=runner)
        assert [m["seq"] for m in replied["messages"]] == [1, 2, 3, 4, 5]
        restarted = client.post(last_agent_reply_url(replied))
        (dispatch,) = dispatched(runner)
        stored = stored_messages(idea["id"])

    assert restarted.status_code == 202, restarted.text
    assert [(m["seq"], m["kind"]) for m in restarted.json()["messages"]] == [(1, "text"), (2, "context"), (3, "text"), (4, "text")]
    # The agent's transcript has the conversation, never the line about the context (it has `idea_context`).
    assert dispatch["transcript"] == f"### Usuário\n{IDEA_TEXT}\n\n### Agente\n{TEXT_REPLY['text']}"
    assert [(m.seq, m.archived_at is not None) for m in stored] == [(1, False), (2, False), (3, False), (4, False), (5, True)]
    assert context_lines(restarted.json())[0]["body"] == CONTEXT_BODY


def test_restart_from_the_first_reply_keeps_the_context_message(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = started_with_context(client, project, runner)
        restarted = client.post(last_agent_reply_url(idea))
        (dispatch,) = dispatched(runner)

    assert restarted.status_code == 202, restarted.text
    assert [(m["seq"], m["kind"]) for m in restarted.json()["messages"]] == [(1, "text"), (2, "context")]
    assert dispatch["message"] == IDEA_TEXT and dispatch["idea_context"].startswith("## Contexto da ideia")


def test_reopening_the_epic_keeps_the_context_message(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        drafted, _ = drafted_with_context(client, project, runner)
        confirm = {k: PRD[k] for k in ("title", "objective", "prd")}
        assert client.post(f"/api/v1/ideas/{drafted['id']}/confirm", json=confirm).status_code == 201
        confirmed = get_idea(client, drafted["id"])
        reopened = client.post(last_agent_reply_url(confirmed))
        stored = stored_messages(drafted["id"])

    assert reopened.status_code == 202, reopened.text
    assert [m["kind"] for m in reopened.json()["messages"]] == ["text", "context"]
    assert [(m.seq, m.archived_at is not None) for m in stored if m.kind == DiscoverMessageKind.CONTEXT] == [(2, False)]


def test_a_failed_turn_and_its_retry_keep_the_context_message(client: TestClient) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project) as runner:
        assert start_refinement(client, idea).status_code == 202
        sync_runner(runner)
        failed = finish_discover_turn(client, idea, "", runner=runner, status="failed", error="boom", session_id=None)
        assert [(m["seq"], m["kind"]) for m in failed["messages"]] == [(1, "text"), (2, "context"), (3, "error")]
        retried = retry_turn(client, idea["id"], failed_turn_id(failed))
        sync_runner(runner)
        stored = stored_messages(idea["id"])

    assert [(m["seq"], m["kind"]) for m in retried["messages"]] == [(1, "text"), (2, "context")]
    assert [(m.seq, m.archived_at is not None) for m in stored] == [(1, False), (2, False), (3, True)]
    assert context_lines(retried)[0]["body"] == CONTEXT_BODY


# ---------- the runner that receives the context (protocol v18, D8, D16-D19) ----------

CONTEXT_OUTDATED = "Atualize o Local Runner para usar o contexto da ideia"


@contextlib.contextmanager
def runner_speaking(
    client: TestClient, project: dict, version: int, name: str = "old-laptop", token: str | None = None
) -> Iterator[Any]:
    """A fake runner of the project that registers with protocol `version` (with its own `token` for a second
    machine of the same user)."""
    token = token or project["runner_token"]
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": token,
                "runner_name": name,
                "repos": RUNNER_REPOS.get(token, []),
                "protocol_version": max(version, MIN_RUNNER_PROTOCOL_VERSION),
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        if version < MIN_RUNNER_PROTOCOL_VERSION:
            simulate_protocol(reply["runner_id"], version)  # an older runner is refused at the socket
        sync_runner(ws)
        yield ws


def assert_awaiting_untouched(client: TestClient, idea: dict) -> None:
    current = get_idea(client, idea["id"])
    assert current["status"] == "awaiting" and current["messages"] == [] and current["active_turn"] is None
    assert current["context_revision"] == idea["context_revision"]


@pytest.mark.parametrize(
    ("multi_repo", "with_context", "expected"),
    [(False, False, None), (True, False, 16), (False, True, 18), (True, True, 18)],
)
def test_the_minimum_protocol_of_a_turn_is_the_largest_one_it_needs(
    multi_repo: bool, with_context: bool, expected: int | None
) -> None:
    assert discover.discover_min_protocol(multi_repo, with_context) == expected


def test_a_runner_below_18_refuses_the_start_of_an_idea_with_context_and_the_idea_keeps_waiting(
    client: TestClient,
) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_speaking(client, project, 17) as old:
        refused = start_refinement(client, idea)
        sent = dispatched(old)
    assert_awaiting_untouched(client, idea)
    with runner_online(client, project) as current:
        started = start_refinement(client, idea)
        (dispatch,) = dispatched(current)

    assert refused.status_code == 409 and refused.json()["code"] == "runner_outdated"
    assert CONTEXT_OUTDATED in refused.json()["detail"]
    assert sent == []
    assert started.status_code == 202, started.text
    assert dispatch["idea_context"] is not None


def test_a_runner_below_18_still_runs_an_idea_without_context(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": IDEA_TEXT}).json()
    with runner_speaking(client, project, 14) as old:
        started = start_refinement(client, created)
        (dispatch,) = dispatched(old)

    assert started.status_code == 202, started.text
    assert dispatch["idea_context"] is None


def test_the_context_message_wins_over_the_multi_repository_one(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[{"repo_url": "https://github.com/acme/api"}, {"repo_url": "https://github.com/acme/web"}],
    )
    idea = awaiting_idea_with_context(client, project)
    with runner_speaking(client, project, 17):
        refused = start_refinement(client, idea)

    assert refused.status_code == 409 and refused.json()["code"] == "runner_outdated"
    assert CONTEXT_OUTDATED in refused.json()["detail"]
    assert_awaiting_untouched(client, idea)


@pytest.mark.parametrize("action", ["message", "restart"])
def test_a_runner_below_18_also_refuses_a_later_turn_of_an_idea_with_context(client: TestClient, action: str) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    with runner_online(client, project) as current:
        assert start_refinement(client, idea).status_code == 202
        sync_runner(current)
        replied = finish_discover_turn(client, idea, TEXT_REPLY, runner=current)
    with runner_speaking(client, project, 17) as old:
        refused = (
            client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
            if action == "message"
            else client.post(last_agent_reply_url(replied))
        )
        sent = dispatched(old)

    assert refused.status_code == 409 and refused.json()["code"] == "runner_outdated"
    assert sent == []
    after = get_idea(client, idea["id"])
    assert after["active_turn"] is None and len(after["messages"]) == len(replied["messages"])


def test_the_context_turn_goes_to_the_machine_that_speaks_18(client: TestClient) -> None:
    project = make_project(client)
    idea = awaiting_idea_with_context(client, project)
    old_token = machine_token(client, project, "old-laptop")
    new_token = machine_token(client, project, "new-laptop")
    with (
        runner_speaking(client, project, 17, "old-laptop", old_token) as old,
        machine_online(client, new_token, "new-laptop") as new,
    ):
        sync_runner(new)
        started = start_refinement(client, idea)
        on_old, on_new = dispatched(old), dispatched(new)

    assert started.status_code == 202, started.text
    assert on_old == [] and len(on_new) == 1


def test_a_turn_dispatched_to_a_runner_below_18_fails_with_the_same_message(client: TestClient) -> None:
    """D19: the turn already exists when the runner is found outdated (e.g. it was replaced meanwhile), so it
    fails as a finished turn would instead of waiting in a queue."""
    project = make_project(client)
    requester = get_user().id
    with runner_speaking(client, project, 17) as old:
        idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=False)

        async def add_context(session: AsyncSession) -> None:
            session.add(
                DiscoverIdeaFile(
                    idea_id=uuid.UUID(idea["id"]), name="a.md", name_key="a.md", content="x", char_count=1, byte_size=1
                )
            )

        run_db(add_context)

        async def dispatch(session: AsyncSession) -> None:
            found = await discover.lock_idea(session, uuid.UUID(idea["id"]))
            turn = await discover.start_turn(
                session, found, DiscoverTurnKind.CHAT, (await discover.list_messages(session, found.id))[0],
                requested_by=requester,
            )
            await session.commit()
            await orchestrator.dispatch_discover_turn(session, found, turn)

        run_in_app(client, dispatch)
        sent = dispatched(old)

    failed = get_idea(client, idea["id"])
    assert sent == [] and failed["active_turn"] is None
    assert [(m["kind"], m["body"]) for m in failed["messages"] if m["kind"] == "error"] == [("error", CONTEXT_OUTDATED)]


# ---------- discover fallback orchestration (epic 3d2a411e, D2/D5) ----------


def _seed_discover_fallback(turn_id: str | None = None, *, idea_id: str | None = None, fallback: dict[str, Any]) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        if turn_id is not None:
            turn = await session.get(DiscoverTurn, uuid.UUID(turn_id))
        else:
            assert idea_id is not None
            turn = await session.scalar(
                select(DiscoverTurn).where(DiscoverTurn.idea_id == uuid.UUID(idea_id)).order_by(DiscoverTurn.started_at.desc())
            )
        assert turn is not None
        turn.agent_snapshot = {**(turn.agent_snapshot or {}), "fallback": fallback}
        await session.commit()
        return turn.id

    return run_db(work)


def test_discover_fallback_finished_persists_info_logs_and_two_usage_records(client: TestClient) -> None:
    from sqlalchemy.orm import undefer

    from app.models.enums import DiscoverTurnStatus
    from app.models.usage import UsageRecord

    project = make_project(client)
    secret = "sk-ant-api03-test-secret-value-123456789012"
    fallback_spec = {
        "model": "backup-model",
        "title": "Backup Model",
        "harness": "agy",
        "effort": "high",
    }
    with runner_speaking(client, project, 21) as ws:
        idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=True)
        [msg] = dispatched(ws)
        turn_id = _seed_discover_fallback(turn_id=msg["turn_id"], fallback=fallback_spec)
        oversized = ("x" * (270 * 1024)) + f" Bearer {secret}\n"
        ws.send_json(
            {
                "type": "DISCOVER_FINISHED",
                "job_id": msg["job_id"],
                "idea_id": idea["id"],
                "turn_id": msg["turn_id"],
                "status": "success",
                "output": "Fallback reply",
                "session_id": "sess-fallback",
                "usage": {"state": "complete", "input_tokens": 200, "output_tokens": 40, "cost_usd": 0.4},
                "fallback": {
                    "status": "success",
                    "model": "backup-model",
                    "title": "Backup Model",
                    "harness": "agy",
                    "effort": "high",
                },
                "primary_attempt": {
                    "model": "primary-model",
                    "harness": "claude",
                    "error": "429 rate limit exceeded",
                    "reason_code": "quota_or_rate_limit",
                    "reason_summary": "Limite de uso ou cota esgotada no provedor.",
                    "usage": {"state": "partial", "input_tokens": 100, "output_tokens": 5},
                    "logs": oversized,
                    "logs_truncated": False,
                },
            }
        )
        sync_runner(ws)

    async def inspect(session: AsyncSession) -> tuple[DiscoverTurn, list[UsageRecord]]:
        t = await session.scalar(
            select(DiscoverTurn).options(undefer(DiscoverTurn.fallback_primary_logs)).where(DiscoverTurn.id == turn_id)
        )
        assert t is not None
        rows = list(
            await session.scalars(
                select(UsageRecord)
                .where(UsageRecord.discover_turn_id == turn_id)
                .order_by(UsageRecord.attempt_index)
            )
        )
        return t, rows

    turn, rows = run_db(inspect)
    assert turn.status == DiscoverTurnStatus.SUCCEEDED
    assert turn.fallback_info is not None
    assert turn.fallback_info["status"] == "success"
    assert turn.fallback_info["primary_logs_available"] is True
    assert turn.fallback_info["primary_logs_truncated"] is True
    assert turn.fallback_primary_logs is not None
    assert len(turn.fallback_primary_logs.encode("utf-8")) <= 256 * 1024
    assert secret not in turn.fallback_primary_logs
    assert [(r.attempt_index, r.run_status, r.input_tokens) for r in rows] == [
        (1, "failed", 100),
        (2, "success", 200),
    ]
    assert turn.fallback_info["primary_usage_record_id"] == str(rows[0].id)


def test_discover_runner_below_21_reports_outdated_runner_on_eligible_failure(client: TestClient) -> None:
    from app.models.enums import DiscoverTurnStatus

    project = make_project(client)
    fallback_spec = {
        "model": "backup-model",
        "title": "Backup Model",
        "harness": "claude",
    }
    with runner_speaking(client, project, 20) as ws:
        idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=True)
        [msg] = dispatched(ws)
        turn_id = _seed_discover_fallback(turn_id=msg["turn_id"], fallback=fallback_spec)
        ws.send_json(
            {
                "type": "DISCOVER_FINISHED",
                "job_id": msg["job_id"],
                "idea_id": idea["id"],
                "turn_id": msg["turn_id"],
                "status": "failed",
                "error": "API Error: 429 rate_limit_error",
                "output": "",
            }
        )
        sync_runner(ws)

    async def inspect(session: AsyncSession) -> DiscoverTurn:
        t = await session.get(DiscoverTurn, turn_id)
        assert t is not None
        return t

    turn = run_db(inspect)
    assert turn.status == DiscoverTurnStatus.FAILED
    assert turn.fallback_info is not None
    assert turn.fallback_info["status"] == "outdated_runner"
    assert turn.error is not None
    assert "429" in turn.error
    assert "Backup Model" in turn.error


def test_discover_codex_fallback_on_a_runner_below_23_is_not_executed_with_an_update_runner_reason(
    client: TestClient,
) -> None:
    from app.models.enums import DiscoverTurnStatus

    project = make_project(client)
    fallback_spec = {"model": "gpt-5.4", "title": "GPT Codex", "harness": "codex"}
    reason = "não executado: o Runner desta máquina não reconhece o Codex. Atualize o Runner."
    with runner_speaking(client, project, 22) as ws:
        idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=True)
        [msg] = dispatched(ws)
        turn_id = _seed_discover_fallback(turn_id=msg["turn_id"], fallback=fallback_spec)
        ws.send_json(
            {
                "type": "DISCOVER_FINISHED",
                "job_id": msg["job_id"],
                "idea_id": idea["id"],
                "turn_id": msg["turn_id"],
                "status": "failed",
                "error": "Modelo principal: Agent 'D' exited with code 1\nModelo de fallback (GPT Codex): não executado: Unknown harness: 'codex'",
                "output": "",
                "fallback": {**fallback_spec, "status": "unavailable_harness", "error": "não executado: Unknown harness: 'codex'"},
                "primary_attempt": {
                    "model": "primary",
                    "harness": "claude",
                    "error": "Agent 'D' exited with code 1",
                    "reason_code": "quota_or_rate_limit",
                },
            }
        )
        sync_runner(ws)

    async def inspect(session: AsyncSession) -> DiscoverTurn:
        t = await session.get(DiscoverTurn, turn_id)
        assert t is not None
        return t

    turn = run_db(inspect)
    assert turn.status == DiscoverTurnStatus.FAILED
    assert turn.fallback_info is not None
    assert turn.fallback_info["status"] == "unavailable_harness"
    assert turn.fallback_info["error"] == reason
    assert turn.fallback_info["primary_error"] == "Agent 'D' exited with code 1"
    assert turn.error == f"Modelo principal: Agent 'D' exited with code 1\nModelo de fallback (GPT Codex): {reason}"


def test_discover_session_is_cleared_after_fallback_and_not_resumed_next_turn(client: TestClient) -> None:
    """Epic 3d2a411e (D3/RF-05): fallback clears idea.agent_session_id and resumed_session_id returns None."""
    from app.models.enums import DiscoverTurnStatus

    project = make_project(client)
    idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=False)

    async def work(session: AsyncSession) -> tuple[str | None, str | None]:
        found = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        found.agent_session_id = "sess-primary-before"
        msgs = await discover.list_messages(session, found.id)
        turn = await discover.start_turn(session, found, DiscoverTurnKind.CHAT, msgs[0])
        turn.fallback_info = {
            "status": "success",
            "model": "backup-model",
            "title": "Backup Model",
            "harness": "agy",
            "primary_error": "429 rate limit",
        }
        await discover.finish_turn(
            session, found, turn, DiscoverTurnStatus.SUCCEEDED, output="Resposta do fallback", session_id="sess-fb"
        )
        await session.commit()
        resumed = await discover.resumed_session_id(session, found, turn.agent_snapshot)
        return found.agent_session_id, resumed

    stored_session, next_resumed = run_db(work)
    assert stored_session is None
    assert next_resumed is None


def test_discover_fallback_invalid_chat_json_fails_with_composed_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Epic 3d2a411e (D3/RF-10): malformed JSON from fallback normalizes once with fallback model, then fails."""
    from app.models.enums import DiscoverTurnStatus
    from app.services import discover_envelope

    seen_models: list[str | None] = []

    async def fake_normalize(session: Any, output: str, kind: Any, **kwargs: Any) -> Any:
        seen_models.append(kwargs.get("agent_model_identifier"))
        return None

    monkeypatch.setattr(discover_envelope, "normalize_discover_envelope", fake_normalize)

    project = make_project(client)
    idea = make_idea(client, project["id"], IDEA_TEXT, dispatch=False)

    async def work(session: AsyncSession) -> DiscoverTurn:
        found = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        msgs = await discover.list_messages(session, found.id)
        turn = await discover.start_turn(session, found, DiscoverTurnKind.CHAT, msgs[0])
        turn.fallback_info = {
            "status": "success",
            "model": "backup-model",
            "title": "Backup Model",
            "harness": "claude",
            "primary_error": "API Error: 429 rate_limit_error",
        }
        await discover.finish_turn(
            session, found, turn, DiscoverTurnStatus.SUCCEEDED, output='{"type": "questions", broken'
        )
        await session.commit()
        return turn

    turn = run_db(work)
    assert seen_models == ["backup-model"]
    assert turn.status == DiscoverTurnStatus.FAILED
    assert turn.fallback_info is not None
    assert turn.fallback_info["status"] == "failed"
    assert turn.fallback_info["error"] == "Resposta inválida do agente"
    assert turn.error is not None
    assert "429" in turn.error
    assert "Backup Model" in turn.error
    assert "Resposta inválida do agente" in turn.error
    assert "fechamento" not in turn.error.lower()


