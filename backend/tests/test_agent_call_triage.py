"""Triage of a call group: the current decision, replaced on save, kept after a new agent version (D9)."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, UsageRecord, UsageTriage
from tests.conftest import make_agent, make_project, run_db
from tests.test_agent_call_groups import AT, STAGE, add_call

BODY = {"stage_kind": STAGE[0], "stage_key": STAGE[1], "agent_name": "Implementer", "decision": "script"}


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


def url(project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/agent-call-groups"


def put(client: TestClient, project: dict[str, Any], **fields: Any) -> Any:
    return client.put(f"{url(project)}/triage", json={**BODY, **fields})


def group(client: TestClient, project: dict[str, Any], name: str = "Implementer") -> dict[str, Any]:
    response = client.get(url(project))
    assert response.status_code == 200, response.text
    return next(g for g in response.json()["items"] if g["agent_name"] == name)


def triages() -> list[UsageTriage]:
    async def work(session: AsyncSession) -> list[UsageTriage]:
        return list((await session.scalars(select(UsageTriage))).all())

    return run_db(work)


def test_group_without_triage_has_none_and_no_warning(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    found = group(client, project)
    assert found["triage"] is None
    assert found["agent_changed"] is False


def test_saving_shows_the_decision_with_author_and_date(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], agent_version=1)
    response = put(client, project, note="  vira script  ")
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["decision"] == "script" and saved["note"] == "vira script" and saved["agent_version"] == 1
    assert saved["decided_by"]["id"] and saved["decided_at"]
    shown = group(client, project)["triage"]
    assert {k: v for k, v in shown.items() if k != "decided_at"} == {k: v for k, v in saved.items() if k != "decided_at"}


def test_saving_again_replaces_the_previous_decision(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    put(client, project, note="first")
    response = put(client, project, decision="cache", note=None)
    assert response.json()["decision"] == "cache" and response.json()["note"] is None
    rows = triages()
    assert len(rows) == 1 and rows[0].decision == "cache" and rows[0].note is None
    assert group(client, project)["triage"]["decision"] == "cache"


def test_none_removes_the_triage(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    put(client, project)
    response = put(client, project, decision="none")
    assert response.status_code == 200 and response.json() is None
    assert triages() == []
    assert group(client, project)["triage"] is None
    assert put(client, project, decision="none").status_code == 200  # nothing to remove is fine


def test_decision_is_kept_after_a_new_agent_version_with_a_warning(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], agent_version=1)
    put(client, project)
    assert group(client, project)["agent_changed"] is False
    add_call(project["id"], agent_version=2, occurred_at=AT + timedelta(days=1))
    found = group(client, project)
    assert found["triage"]["decision"] == "script" and found["triage"]["agent_version"] == 1
    assert found["agent_changed"] is True
    # Deciding again acknowledges the new version.
    put(client, project, decision="keep")
    assert group(client, project)["agent_changed"] is False


def test_warning_ignores_the_period_and_unknown_versions(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], agent_version=1)
    put(client, project)
    add_call(project["id"], agent_version=2, occurred_at=AT + timedelta(days=30))
    response = client.get(url(project), params={"from": "2026-10-09", "to": "2026-10-11"})
    assert response.json()["items"][0]["agent_changed"] is True

    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    add_call(other["id"], agent_version=None)
    put(client, other)
    add_call(other["id"], agent_version=3, occurred_at=AT + timedelta(days=1))
    assert group(client, other)["agent_changed"] is False


def _roll_out(agent_id: str, version: int, *, summary_version: int | None = None) -> None:
    """What migration 0063 leaves on an agent: a new version and the summary carrying it."""

    async def work(session: AsyncSession) -> None:
        agent = await session.get(Agent, uuid.UUID(agent_id))
        assert agent is not None
        agent.version = version
        agent.rollout_summary = {"rollout": "0063", "version": summary_version or version}

    run_db(work)


def test_rollout_version_warns_triages_made_before_it_without_a_new_call(client: TestClient, project: dict[str, Any]) -> None:
    agent = make_agent(client, project["id"], name="Implementer")
    add_call(project["id"], agent_id=uuid.UUID(agent["id"]), agent_version=1)
    put(client, project, agent_id=agent["id"])
    assert group(client, project)["agent_changed"] is False

    _roll_out(agent["id"], 2)  # no call ran on version 2 yet: the call history still says 1
    found = group(client, project)
    assert found["triage"]["agent_version"] == 1 and found["agent_changed"] is True

    # Deciding again acknowledges the rollout version, even before any call ran on it.
    put(client, project, agent_id=agent["id"], decision="keep")
    found = group(client, project)
    assert found["triage"]["agent_version"] == 2 and found["agent_changed"] is False

    add_call(project["id"], agent_id=uuid.UUID(agent["id"]), agent_version=2, occurred_at=AT + timedelta(days=1))
    assert group(client, project)["agent_changed"] is False


def test_a_summary_of_another_version_is_not_a_rollout_version(client: TestClient, project: dict[str, Any]) -> None:
    agent = make_agent(client, project["id"], name="Implementer")
    add_call(project["id"], agent_id=uuid.UUID(agent["id"]), agent_version=1)
    put(client, project, agent_id=agent["id"])

    _roll_out(agent["id"], 3, summary_version=2)  # edited after the rollout: the version is no longer the rollout's
    assert group(client, project)["agent_changed"] is False


def test_triage_of_a_deleted_agent_is_found_by_its_name(client: TestClient, project: dict[str, Any]) -> None:
    agent = make_agent(client, project["id"], name="Implementer")
    add_call(project["id"], agent_id=uuid.UUID(agent["id"]), agent_version=1)
    put(client, project, agent_id=agent["id"])
    assert group(client, project)["triage"]["decision"] == "script"

    async def delete_agent(session: AsyncSession) -> None:
        # What the database does through `ON DELETE SET NULL` (SQLite does not enforce it in the tests).
        agent_id = uuid.UUID(agent["id"])
        await session.execute(update(UsageRecord).where(UsageRecord.agent_id == agent_id).values(agent_id=None))
        await session.execute(update(UsageTriage).where(UsageTriage.agent_id == agent_id).values(agent_id=None))
        await session.execute(delete(Agent).where(Agent.id == agent_id))

    run_db(delete_agent)
    found = group(client, project)
    assert found["deleted"] is True and found["triage"]["decision"] == "script"
    assert put(client, project, decision="cache").status_code == 200  # by name now
    rows = triages()
    assert len(rows) == 1 and rows[0].agent_id is None and rows[0].decision == "cache"


def test_groups_of_the_same_name_in_another_stage_or_agent_are_apart(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    add_call(project["id"], stage_key="review")
    add_call(project["id"], agent_name="Reviewer")
    put(client, project)
    items = client.get(url(project)).json()["items"]
    assert sorted(g["triage"] is not None for g in items) == [False, False, True]


def test_invalid_input_is_rejected(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    assert put(client, project, decision="delete").status_code == 422
    assert put(client, project, note="x" * 281).status_code == 422
    assert put(client, project, note="x" * 280).status_code == 200
    assert put(client, project, stage_key="").status_code == 422


def test_unknown_group_or_project_is_not_found(client: TestClient, project: dict[str, Any]) -> None:
    assert put(client, project).status_code == 404  # no calls
    add_call(project["id"])
    assert put(client, project, agent_name="Ghost").status_code == 404
    assert put(client, project, agent_id=str(uuid.uuid4())).status_code == 404
    missing = client.put(f"/api/v1/projects/{uuid.uuid4()}/agent-call-groups/triage", json=BODY)
    assert missing.status_code == 404


def test_any_signed_in_user_can_save_and_requires_authentication(
    client: TestClient,
    anonymous_client: TestClient,
    login_as: Callable[..., tuple[TestClient, Any]],
    project: dict[str, Any],
) -> None:
    add_call(project["id"])
    member, user = login_as(role="member")
    response = put(member, project)
    assert response.status_code == 200 and response.json()["decided_by"]["id"] == str(user.id)
    assert put(anonymous_client, project).status_code == 401
