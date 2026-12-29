import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent
from tests.conftest import make_agent, make_project, run_db

DEFAULT_FIELDS = ["summary", "decisions", "pending", "risks", "refs"]


def _custom() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "read": {"card": False, "epic": True, "scope": True, "default_fields": ["summary"], "extras": ["plan"]},
        "produce": {
            "default_fields": ["summary", "risks"],
            "extras": [{"key": "plan", "description": "Full plan", "max_chars": 4000}],
        },
    }


def _stored(agent_id: str) -> Agent:
    async def work(session: AsyncSession) -> Agent:
        stored = await session.get(Agent, uuid.UUID(agent_id))
        assert stored is not None
        return stored

    return run_db(work)


def test_new_agent_reads_card_epic_and_every_default_field_without_produce(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev")
    manifest = agent["context_manifest"]
    assert (manifest["read"]["card"], manifest["read"]["epic"], manifest["read"]["scope"]) == (True, True, False)
    assert manifest["read"]["source"] == "all_producers"
    assert manifest["read"]["default_fields"] == DEFAULT_FIELDS
    assert manifest["produce"] is None
    assert _stored(agent["id"]).snapshot()["context_manifest"] == manifest


def test_create_with_manifest_and_saving_it_bumps_the_version_and_the_snapshot(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev")
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"
    edited = client.patch(url, json={"context_manifest": _custom()})
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["version"] == 2
    assert body["context_manifest"]["produce"]["extras"][0] == {"key": "plan", "description": "Full plan", "max_chars": 4000}
    snapshot = _stored(agent["id"]).snapshot()
    assert snapshot["version"] == 2 and snapshot["context_manifest"] == body["context_manifest"]
    # The same manifest again (even with defaults left out) does not bump the version.
    again = client.patch(url, json={"context_manifest": _custom()}).json()
    assert again["version"] == 2
    default = client.patch(url, json={"context_manifest": {}}).json()
    assert default["version"] == 3 and default["context_manifest"]["produce"] is None


def test_create_accepts_a_manifest(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Planner", context_manifest=_custom())
    assert agent["context_manifest"]["produce"]["default_fields"] == ["summary", "risks"]


def test_invalid_manifests_are_rejected_on_create_and_update(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev")
    create_url = f"/api/v1/projects/{project['id']}/agents"
    patch_url = f"{create_url}/{agent['id']}"

    def produce(extras: list[dict[str, Any]]) -> dict[str, Any]:
        return {"produce": {"extras": extras}}

    bad = [
        produce([{"key": "Bad"}]),
        produce([{"key": "a"}]),
        produce([{"key": "plan"}, {"key": "plan"}]),
        produce([{"key": f"key{i}", "max_chars": 100} for i in range(9)]),
        produce([{"key": "plan", "max_chars": 0}]),
        produce([{"key": "plan", "max_chars": 6001}]),
        {"schema_version": 2},
    ]
    for manifest in bad:
        assert client.patch(patch_url, json={"context_manifest": manifest}).status_code == 422, manifest
        created = client.post(create_url, json={"name": "X", "prompt": "p", "context_manifest": manifest})
        assert created.status_code == 422, manifest
    assert client.patch(patch_url, json={"context_manifest": None}).status_code == 422
    assert client.get(patch_url).json()["version"] == 1


def test_legacy_agent_without_manifest_is_read_as_null_and_untouched_by_other_edits(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Legacy")

    async def clear(session: AsyncSession) -> None:
        stored = await session.get(Agent, uuid.UUID(agent["id"]))
        assert stored is not None
        stored.context_manifest = None
        await session.commit()

    run_db(clear)
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"
    assert client.get(url).json()["context_manifest"] is None
    renamed = client.patch(url, json={"description": "still legacy"}).json()
    assert renamed["version"] == 1 and renamed["context_manifest"] is None


def test_stored_manifest_above_current_limits_is_still_readable(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Old limits")
    oversized = {
        "schema_version": 1,
        "read": {"card": True, "epic": True, "scope": False, "source": "all_producers", "default_fields": [], "extras": []},
        "produce": {"default_fields": [], "extras": [{"key": f"extra_{i}", "description": "", "max_chars": 10**9} for i in range(99)]},
    }

    async def store(session: AsyncSession) -> None:
        stored = await session.get(Agent, uuid.UUID(agent["id"]))
        assert stored is not None
        stored.context_manifest = oversized
        await session.commit()

    run_db(store)
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"
    assert client.get(url).json()["context_manifest"] == oversized
    assert [a["context_manifest"] for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["id"] == agent["id"]] == [oversized]
