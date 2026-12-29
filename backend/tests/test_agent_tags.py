"""Global agent tag catalog: /api/v1/agent-tags (epic b88e5fc2, D1-D3)."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentTag, User, agent_tag_links
from app.models.agent import EXECUTION_FIELDS
from app.models.enums import TokenScope
from app.schemas.agent_tags import TAG_COLORS, normalize_tag_name
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens
from tests.conftest import make_agent, make_project, run_db

URL = "/api/v1/agent-tags"


def make_tag(client: TestClient, name: str, **fields: Any) -> dict[str, Any]:
    response = client.post(URL, json={"name": name, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def link(agent_id: str, tag_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        await session.execute(insert(agent_tag_links).values(agent_id=uuid.UUID(agent_id), tag_id=uuid.UUID(tag_id)))

    run_db(work)


def make_global_agent(client: TestClient, name: str) -> dict[str, Any]:
    project = make_project(client, name=f"anchor-{name}")
    response = client.post(
        f"/api/v1/projects/{project['id']}/agents", json={"name": name, "prompt": "p", "is_global": True}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_normalize_ignores_edges_case_and_accents() -> None:
    assert normalize_tag_name("  Revisão ") == normalize_tag_name("revisao") == "revisao"
    assert normalize_tag_name("Straße") == "strasse"


def test_create_list_alphabetical_and_empty_counts(client: TestClient) -> None:
    assert client.get(URL).json() == []
    make_tag(client, "zeta", color="teal")
    created = make_tag(client, "  Árvore ", color="lime")
    assert created["name"] == "Árvore"
    assert (created["agent_count"], created["global_agent_count"], created["project_count"]) == (0, 0, 0)
    make_tag(client, "beta", color="pink")
    assert [t["name"] for t in client.get(URL).json()] == ["Árvore", "beta", "zeta"]


@pytest.mark.parametrize("name", ["Revisão", " revisao ", "REVISÃO"])
def test_equivalent_names_conflict(client: TestClient, name: str) -> None:
    make_tag(client, "revisao")
    response = client.post(URL, json={"name": name})
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "tag_name_conflict"
    assert len(client.get(URL).json()) == 1


def test_create_without_color_picks_least_used_in_palette_order(client: TestClient) -> None:
    colors = [make_tag(client, f"tag-{i}")["color"] for i in range(len(TAG_COLORS) + 1)]
    assert colors[: len(TAG_COLORS)] == list(TAG_COLORS)
    assert colors[-1] == TAG_COLORS[0]
    # A color freed by a recolor becomes the least used one.
    tags = {t["name"]: t for t in client.get(URL).json()}
    client.patch(f"{URL}/{tags['tag-3']['id']}", json={"color": "slate"})
    assert make_tag(client, "next")["color"] == TAG_COLORS[3]


@pytest.mark.parametrize("payload", [{"name": ""}, {"name": "   "}, {"name": "\n\t "}, {"name": "x" * 41},
                                     {"name": "ok", "color": "red"}, {"name": "ok", "color": ""}, {}])
def test_create_rejects_invalid_payload(client: TestClient, payload: dict[str, Any]) -> None:
    assert client.post(URL, json=payload).status_code == 422
    assert client.get(URL).json() == []


def test_name_of_40_characters_is_accepted(client: TestClient) -> None:
    assert make_tag(client, "x" * 40)["name"] == "x" * 40
    # Casefold expands "ß" to "ss": the normalized key would not fit the column.
    assert client.post(URL, json={"name": "ß" * 21}).status_code == 422


def test_update_name_and_color(client: TestClient) -> None:
    tag = make_tag(client, "backend", color="slate")
    other = make_tag(client, "frontend", color="teal")
    renamed = client.patch(f"{URL}/{tag['id']}", json={"name": " Back-end "})
    assert renamed.status_code == 200, renamed.text
    assert (renamed.json()["name"], renamed.json()["color"]) == ("Back-end", "slate")
    # Same normalized name as itself is allowed (only capitalization changes).
    assert client.patch(f"{URL}/{tag['id']}", json={"name": "BACK-END", "color": "coral"}).json()["color"] == "coral"
    conflict = client.patch(f"{URL}/{tag['id']}", json={"name": "FRONTEND"})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "tag_name_conflict"
    assert client.patch(f"{URL}/{other['id']}", json={"color": "red"}).status_code == 422
    assert client.patch(f"{URL}/{other['id']}", json={"name": "  "}).status_code == 422
    assert client.patch(f"{URL}/{other['id']}", json={"name": None}).status_code == 422
    assert client.patch(f"{URL}/{uuid.uuid4()}", json={"name": "x"}).status_code == 404


def test_counts_for_local_and_global_agents(client: TestClient) -> None:
    p1, p2, p3 = (make_project(client, name=f"proj-{i}") for i in range(3))
    a1 = make_agent(client, p1["id"], name="a1")
    a2 = make_agent(client, p1["id"], name="a2")
    b1 = make_agent(client, p2["id"], name="b1")
    local = make_tag(client, "local")
    shared = make_tag(client, "shared")
    for agent in (a1, a2, b1):
        link(agent["id"], local["id"])
    glob = make_global_agent(client, "global-reviewer")
    link(glob["id"], shared["id"])
    link(a1["id"], shared["id"])

    counts = {t["name"]: (t["agent_count"], t["global_agent_count"], t["project_count"]) for t in client.get(URL).json()}
    total_projects = len(client.get("/api/v1/projects").json())
    assert total_projects >= 4  # p1..p3 and the anchor project of the global agent
    assert counts["local"] == (3, 0, 2)
    assert counts["shared"] == (2, 1, total_projects)
    assert p3["id"]


def test_delete_unused_tag_is_direct(client: TestClient) -> None:
    tag = make_tag(client, "temp")
    assert client.delete(f"{URL}/{tag['id']}").status_code == 204
    assert client.get(URL).json() == []
    assert client.delete(f"{URL}/{tag['id']}").status_code == 404


def test_delete_in_use_requires_confirmation_and_unlinks(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="worker")
    tag = make_tag(client, "busy")
    link(agent["id"], tag["id"])

    refused = client.delete(f"{URL}/{tag['id']}")
    assert refused.status_code == 409
    body = refused.json()
    assert body["code"] == "tag_in_use"
    assert (body["agent_count"], body["global_agent_count"], body["project_count"]) == (1, 0, 1)
    assert client.delete(f"{URL}/{tag['id']}", params={"confirm": "false"}).status_code == 409
    assert len(client.get(URL).json()) == 1

    assert client.delete(f"{URL}/{tag['id']}", params={"confirm": "true"}).status_code == 204

    async def remaining(session: AsyncSession) -> tuple[int, int, bool]:
        links = (await session.execute(select(func.count()).select_from(agent_tag_links))).scalar_one()
        tags = (await session.execute(select(func.count()).select_from(AgentTag))).scalar_one()
        return links, tags, await session.get(Agent, uuid.UUID(agent["id"])) is not None

    assert run_db(remaining) == (0, 0, True)


def test_tag_operations_do_not_change_agent_execution_or_version(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="stable")
    tag = make_tag(client, "label")
    link(agent["id"], tag["id"])
    before = client.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").json()
    client.patch(f"{URL}/{tag['id']}", json={"name": "renamed", "color": "lime"})
    client.delete(f"{URL}/{tag['id']}", params={"confirm": "true"})
    after = client.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").json()
    assert after["version"] == before["version"] == 1
    assert {f: after[f] for f in EXECUTION_FIELDS if f in after} == {f: before[f] for f in EXECUTION_FIELDS if f in before}
    assert [t["name"] for t in before["tags"]] == ["label"]
    assert after["tags"] == []


def test_agents_and_presets_are_born_without_tags(client: TestClient) -> None:
    make_agent(client, make_project(client)["id"], name="fresh")

    async def links(session: AsyncSession) -> int:
        return (await session.execute(select(func.count()).select_from(agent_tag_links))).scalar_one()

    assert run_db(links) == 0


def test_access_members_read_and_write_anonymous_refused(
    client: TestClient, anonymous_client: TestClient, login_as: Callable[..., tuple[TestClient, User]]
) -> None:
    assert anonymous_client.get(URL).status_code == 401
    member, user = login_as(role="member")
    created = member.post(URL, json={"name": "by-member"})
    assert created.status_code == 201, created.text
    assert client.get(URL).json()[0]["name"] == "by-member"

    async def tokens(session: AsyncSession) -> tuple[str, str]:
        read = await personal_tokens.issue(session, user.id, PersonalTokenCreate(name="r", scope=TokenScope.READ))
        write = await personal_tokens.issue(session, user.id, PersonalTokenCreate(name="w", scope=TokenScope.WRITE))
        return read.token, write.token

    read_tok, write_tok = run_db(tokens)
    assert anonymous_client.get(URL, headers={"Authorization": f"Bearer {read_tok}"}).status_code == 200
    denied = anonymous_client.post(URL, json={"name": "x"}, headers={"Authorization": f"Bearer {read_tok}"})
    assert (denied.status_code, denied.json()["code"]) == (403, "token_read_only")
    allowed = anonymous_client.post(URL, json={"name": "y"}, headers={"Authorization": f"Bearer {write_tok}"})
    assert allowed.status_code == 201


def test_tag_mutations_broadcast_agent_tags_changed_to_all_projects(client: TestClient) -> None:
    proj_a = make_project(client, name="WS A")
    proj_b = make_project(client, name="WS B")
    with (
        client.websocket_connect(f"/ws/clients?project_id={proj_a['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={proj_b['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS

        # Create emits AGENT_TAGS_CHANGED to all connected projects (no AGENTS_CHANGED).
        tag = make_tag(client, "backend", color="slate")
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Rename emits AGENT_TAGS_CHANGED.
        assert client.patch(f"{URL}/{tag['id']}", json={"name": "Back-end"}).status_code == 200
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Recolor emits AGENT_TAGS_CHANGED.
        assert client.patch(f"{URL}/{tag['id']}", json={"color": "teal"}).status_code == 200
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Delete emits AGENT_TAGS_CHANGED.
        assert client.delete(f"{URL}/{tag['id']}").status_code == 204
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}
