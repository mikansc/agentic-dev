"""Optional project ADR writing (`projects.write_adrs`), epic approval freeze and ADR preview contracts
(epic 3d2480e6, D1, D2, D8)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AdrCommentStatus,
    Epic,
    EpicRepository,
    EpicStatus,
    Project,
    TechRound,
    TokenScope,
)
from app.schemas.repo_template import TemplateDefinition, TemplateProjectDefaults
from app.services import epic_technical
from tests.conftest import (
    get_user,
    issue_token,
    make_epic,
    make_project,
    run_db,
    runner_online,
)
from tests.test_epic_repositories import API, DOCS, WEB, decision, ids, refined, three_repo_project
from tests.test_epic_technical import approve, close_with, conversation, epic_url, review, start
from tests.test_project_templates import (
    API as GH_API,
    FROM_TEMPLATE,
    access_route,
    authorize_app,
    create_route,
    git_routes,
    store_pat,
)


def _db_epic_write_adrs(epic_id: str) -> bool | None:
    async def work(session: AsyncSession) -> bool | None:
        return await session.scalar(select(Epic.write_adrs).where(Epic.id == uuid.UUID(epic_id)))

    return run_db(work)


def _set_epic_status(epic_id: str, status: EpicStatus) -> None:
    async def work(session: AsyncSession) -> None:
        epic_obj = await session.get(Epic, uuid.UUID(epic_id))
        assert epic_obj is not None
        epic_obj.status = status
        await session.commit()

    run_db(work)


def _events(caplog: pytest.LogCaptureFixture, event_name: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if getattr(record, "event", None) == event_name]


# ---------- project creation & update contracts ----------


def test_project_write_adrs_defaults_true_and_preserves_adr_dir(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="app.services.projects"):
        response = client.post(
            "/api/v1/projects",
            json={
                "name": "Default ADRs",
                "repositories": [{"repo_url": "https://github.com/acme/default-adrs", "adr_dir": "docs/decisions"}],
            },
        )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["write_adrs"] is True
    assert body["repositories"][0]["adr_dir"] == "docs/decisions"

    logs = _events(caplog, "project_created")
    assert len(logs) == 1
    assert logs[0].__dict__["project_id"] == body["id"]
    assert logs[0].__dict__["write_adrs"] is True
    assert logs[0].__dict__["from_template"] is False


def test_project_create_accepts_write_adrs_false(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="app.services.projects"):
        response = client.post(
            "/api/v1/projects",
            json={
                "name": "No ADRs",
                "write_adrs": False,
                "repositories": [{"repo_url": "https://github.com/acme/no-adrs"}],
            },
        )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["write_adrs"] is False
    assert body["repositories"][0]["adr_dir"] == "docs/adr"

    logs = _events(caplog, "project_created")
    assert len(logs) == 1
    assert logs[0].__dict__["write_adrs"] is False
    assert logs[0].__dict__["from_template"] is False


def test_patch_project_write_adrs_rejects_null_and_emits_ws_and_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client, repositories=[{"repo_url": "https://github.com/acme/demo", "adr_dir": "arch/adr"}])
    project_id = project["id"]
    write_token = issue_token(client, scope=TokenScope.WRITE.value)["token"]

    # Explicit null is rejected with 422.
    refused = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"write_adrs": None},
        headers={"Authorization": f"Bearer {write_token}"},
    )
    assert refused.status_code == 422
    assert client.get(f"/api/v1/projects/{project_id}").json()["write_adrs"] is True

    # Updating another field or keeping the same value does not emit project_write_adrs_changed.
    with caplog.at_level(logging.INFO, logger="app.services.projects"):
        same = client.patch(
            f"/api/v1/projects/{project_id}",
            json={"name": "Renamed", "write_adrs": True},
            headers={"Authorization": f"Bearer {write_token}"},
        )
    assert same.status_code == 200
    assert _events(caplog, "project_write_adrs_changed") == []

    # Toggling emits PROJECT_UPDATED over WebSocket and structured log, leaving adr_dir intact.
    caplog.clear()
    with (
        caplog.at_level(logging.INFO, logger="app.services.projects"),
        client.websocket_connect(f"/ws/clients?project_id={project_id}") as ws,
    ):
        updated = client.patch(
            f"/api/v1/projects/{project_id}",
            json={"write_adrs": False},
            headers={"Authorization": f"Bearer {write_token}"},
        )
        assert updated.status_code == 200, updated.text
        body = updated.json()
        assert body["write_adrs"] is False
        assert body["repositories"][0]["adr_dir"] == "arch/adr"
        event = ws.receive_json()
        while event.get("type") != "PROJECT_UPDATED":
            event = ws.receive_json()
        assert event == {"type": "PROJECT_UPDATED", "project_id": project_id}

    logs = _events(caplog, "project_write_adrs_changed")
    assert len(logs) == 1
    assert logs[0].__dict__["project_id"] == project_id
    assert logs[0].__dict__["write_adrs"] is False


# ---------- template & repository contracts ----------


@pytest.mark.real_github
@pytest.mark.parametrize("payload_extra,expected", [({}, True), ({"write_adrs": False}, False)])
def test_project_from_template_accepts_write_adrs(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    payload_extra: dict[str, Any],
    expected: bool,
) -> None:
    store_pat()
    authorize_app()
    login = get_user().github_login
    repo_name = f"tpl-adrs-{'default' if expected else 'off'}"
    full_name = f"{login}/{repo_name}"

    with (
        respx.mock(assert_all_called=False) as github,
        caplog.at_level(logging.INFO, logger="app.services.projects"),
    ):
        create_route(github, "/user/repos", full_name)
        access_route(github, full_name)
        git_routes(github, full_name)
        github.get(f"{GH_API}/user").mock(return_value=httpx.Response(200, json={"login": login}))

        response = client.post(
            FROM_TEMPLATE,
            json={"repo_name": repo_name, **payload_extra},
        )

    assert response.status_code == 201, response.text
    project = response.json()["project"]
    assert project["write_adrs"] is expected
    assert project["repositories"][0]["adr_dir"] == "docs/adr"

    logs = _events(caplog, "project_created")
    assert len(logs) == 1
    assert logs[0].__dict__["project_id"] == project["id"]
    assert logs[0].__dict__["write_adrs"] is expected
    assert logs[0].__dict__["from_template"] is True


def test_repository_and_template_schemas_reject_write_adrs(client: TestClient) -> None:
    project = make_project(client)
    project_id = project["id"]
    repo_id = project["repositories"][0]["id"]

    assert (
        client.post(
            f"/api/v1/projects/{project_id}/repositories",
            json={"repo_url": "https://github.com/acme/extra", "write_adrs": False},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/projects/{project_id}/repositories/{repo_id}",
            json={"write_adrs": False},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/repositories/from-template",
            json={"repo_name": "extra-from-tpl", "write_adrs": False},
        ).status_code
        == 422
    )

    with pytest.raises(ValueError):
        TemplateProjectDefaults.model_validate({"write_adrs": False})
    with pytest.raises(ValueError):
        TemplateDefinition.model_validate({"write_adrs": False})


# ---------- epic approval freeze & preservation ----------


def test_unapproved_epic_follows_project_and_first_approval_freezes(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = three_repo_project(client)
    epic = make_epic(client, project["id"])

    # Never approved: DB stays NULL, EpicRead reflects project.write_adrs dynamically.
    assert _db_epic_write_adrs(epic["id"]) is None
    assert client.get(epic_url(epic)).json()["write_adrs"] is True

    client.patch(f"/api/v1/projects/{project['id']}", json={"write_adrs": False})
    assert _db_epic_write_adrs(epic["id"]) is None
    assert client.get(epic_url(epic)).json()["write_adrs"] is False

    with (
        runner_online(client, project) as runner,
        caplog.at_level(logging.INFO, logger="app.services.epics"),
    ):
        refined_epic, idea = refined(client, project, runner)
        assert refined_epic["write_adrs"] is False
        assert _db_epic_write_adrs(refined_epic["id"]) is None

        # First approval freezes write_adrs=False.
        first = approve(client, refined_epic)
        assert first.status_code == 200, first.text
        assert _db_epic_write_adrs(refined_epic["id"]) is False
        assert client.get(epic_url(refined_epic)).json()["write_adrs"] is False

        first_logs = _events(caplog, "epic_approved")
        assert len(first_logs) == 1
        assert first_logs[0].__dict__["epic_id"] == refined_epic["id"]
        assert first_logs[0].__dict__["project_id"] == project["id"]
        assert first_logs[0].__dict__["write_adrs"] is False
        assert first_logs[0].__dict__["first_approval"] is True

        # Changing the project back to True does NOT alter the frozen epic.
        client.patch(f"/api/v1/projects/{project['id']}", json={"write_adrs": True})
        assert client.get(epic_url(refined_epic)).json()["write_adrs"] is False

        # Reopening review (submit_review) clears approved_at, but keeps epics.write_adrs frozen.
        _set_epic_status(refined_epic["id"], EpicStatus.EXECUTING)
        current = client.get(epic_url(refined_epic)).json()
        reviewed = review(client, current, [{"key": "D1", "comment": "Ajustar"}])
        assert reviewed.status_code == 202, reviewed.text
        assert _db_epic_write_adrs(refined_epic["id"]) is False
        assert client.get(epic_url(refined_epic)).json()["write_adrs"] is False

        # Closing the review round and reapproving logs first_approval=False and keeps write_adrs=False.
        caplog.clear()
        re_closed = close_with(
            client,
            current,
            idea,
            runner,
            {
                "type": "decisions",
                "summary": "## Arq v2",
                "decisions": [
                    decision("Sessões no Redis", [API], "# ADR: sessões v2"),
                    decision("Tela de login", [WEB], "# ADR: login"),
                    decision("Glossário", [], "# ADR: glossário"),
                ],
            },
        )
        second = approve(client, re_closed, revision=re_closed["technical_revision"])
        assert second.status_code == 200, second.text
        assert _db_epic_write_adrs(refined_epic["id"]) is False
        assert client.get(epic_url(refined_epic)).json()["write_adrs"] is False

        second_logs = _events(caplog, "epic_approved")
        assert len(second_logs) == 1
        assert second_logs[0].__dict__["write_adrs"] is False
        assert second_logs[0].__dict__["first_approval"] is False


def test_revert_to_round_and_archive_technical_preserve_write_adrs(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        refined_epic, idea = refined(client, project, runner)
        first = approve(client, refined_epic)
        assert first.status_code == 200, first.text
        assert _db_epic_write_adrs(refined_epic["id"]) is True

        client.patch(f"/api/v1/projects/{project['id']}", json={"write_adrs": False})

        # submit_review -> revert_to_round keeps epics.write_adrs = True.
        _set_epic_status(refined_epic["id"], EpicStatus.EXECUTING)
        current = client.get(epic_url(refined_epic)).json()
        reviewed = review(client, current, [{"key": "D1", "comment": "Rever"}])
        assert reviewed.status_code == 202, reviewed.text
        reverted = client.get(epic_url(refined_epic)).json()
        open_round_id = uuid.UUID(reverted["open_round"]["id"])

        async def do_revert(session: AsyncSession) -> None:
            epic_obj = await session.get(Epic, uuid.UUID(refined_epic["id"]))
            round_obj = await session.get(TechRound, open_round_id)
            assert epic_obj is not None and round_obj is not None
            await epic_technical.revert_to_round(session, epic_obj, round_obj, None)
            await session.commit()

        run_db(do_revert)
        assert _db_epic_write_adrs(refined_epic["id"]) is True

        # archive_technical also preserves epics.write_adrs = True.
        async def do_archive(session: AsyncSession) -> None:
            epic_obj = await session.get(Epic, uuid.UUID(refined_epic["id"]))
            assert epic_obj is not None
            conv = await epic_technical.conversation(session, epic_obj.id)
            if conv is not None:
                conv.active_turn_id = None
            await epic_technical.archive_technical(session, epic_obj)
            await session.commit()

        run_db(do_archive)
        assert _db_epic_write_adrs(refined_epic["id"]) is True
        assert client.get(epic_url(refined_epic)).json()["write_adrs"] is True


# ---------- EpicRepositoryRead adr_count & adr_comment_* ----------


def test_epic_repository_read_exposes_adr_count_and_comment_fields(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    decisions = [
        decision("D1 api com ADR", [API], "# ADR: api"),
        decision("D2 api ADR em branco", [API], "   "),
        decision("D3 api sem ADR", [API], None),
        decision("D4 web com ADR", [WEB], "# ADR: web"),
        decision("D5 global com ADR", [], "# ADR: global"),
    ]
    with runner_online(client, project) as runner:
        refined_epic, _ = refined(client, project, runner, decisions=decisions)

    # Planning preview: api has D1 + D5 (2), web has D4 + D5 (2).
    preview = {r["repository_id"]: r for r in refined_epic["repositories"]}
    assert preview[api]["adr_count"] == 2
    assert preview[web]["adr_count"] == 2
    assert preview[api]["adr_comment_status"] is None
    assert preview[api]["adr_comment_error"] is None
    assert preview[api]["adr_comment_url"] is None

    # After approval, persisted adr_comment_* fields are exposed on EpicRepositoryRead.
    approved = approve(client, refined_epic)
    assert approved.status_code == 200, approved.text

    async def set_comment_state(session: AsyncSession) -> None:
        row = await session.scalar(
            select(EpicRepository).where(
                EpicRepository.epic_id == uuid.UUID(refined_epic["id"]),
                EpicRepository.repository_id == uuid.UUID(api),
            )
        )
        assert row is not None
        row.adr_comment_status = AdrCommentStatus.FAILED
        row.adr_comment_error = "GitHub 502"
        row.adr_comment_id = 987654321
        row.adr_comment_url = "https://github.com/acme/api/pull/1#issuecomment-987654321"
        await session.commit()

    run_db(set_comment_state)

    repos = {r["repository_id"]: r for r in client.get(epic_url(refined_epic)).json()["repositories"]}
    assert repos[api]["adr_count"] == 2
    assert repos[api]["adr_comment_status"] == "failed"
    assert repos[api]["adr_comment_error"] == "GitHub 502"
    assert repos[api]["adr_comment_url"] == "https://github.com/acme/api/pull/1#issuecomment-987654321"
    assert repos[web]["adr_count"] == 2
    assert repos[web]["adr_comment_status"] is None
