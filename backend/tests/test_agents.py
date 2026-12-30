import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent
from tests.conftest import default_board, make_agent, make_project, run_db
from tests.test_models_api import make_model


def test_create_and_list_agents(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/agents"
    created = client.post(
        url, json={"name": "  Reviewer ", "prompt": "Review the diff", "skills": ["review"], "description": "PR review"}
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    assert agent["name"] == "Reviewer"
    assert (agent["can_write"], agent["version"], agent["usages"], agent["command"]) == (False, 1, [], None)

    make_agent(client, project["id"], name="Analyst")
    listed = client.get(url).json()
    # The stage defaults are seeded with every project (features 019 and 030).
    assert [a["name"] for a in listed] == ["Analyst", "Arquiteto técnico", "Discover", "Gerador de cards", "Reviewer"]
    assert [a["usage_count"] for a in listed] == [0, 1, 1, 1, 0]


def test_name_must_be_unique_per_project(client: TestClient) -> None:
    project = make_project(client)
    make_agent(client, project["id"], name="Reviewer")
    duplicate = client.post(f"/api/v1/projects/{project['id']}/agents", json={"name": "Reviewer", "prompt": "x"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Agent name already in use"
    # Another project can reuse the name, and does not see the first project's agents.
    other = make_project(client, name="Other")
    make_agent(client, other["id"], name="Reviewer")
    assert [a["name"] for a in client.get(f"/api/v1/projects/{other['id']}/agents").json()] == [
        "Arquiteto técnico",
        "Discover",
        "Gerador de cards",
        "Reviewer",
    ]


def test_validation_errors(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/agents"
    assert client.post(url, json={"name": " ", "prompt": "x"}).status_code == 422
    assert client.post(url, json={"name": "A", "prompt": ""}).status_code == 422
    assert client.post(url, json={"name": "A", "prompt": "x", "skills": ["a", "a"]}).status_code == 422
    assert client.post(url, json={"name": "A", "prompt": "x", "bogus": 1}).status_code == 422


def test_update_bumps_version_only_for_execution_fields(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"

    renamed = client.patch(url, json={"name": "Dev", "description": "Writes code"}).json()
    assert (renamed["name"], renamed["description"], renamed["version"]) == ("Dev", "Writes code", 1)
    edited = client.patch(url, json={"prompt": "Implement it well", "can_write": True}).json()
    assert (edited["prompt"], edited["can_write"], edited["version"]) == ("Implement it well", True, 2)
    same = client.patch(url, json={"prompt": "Implement it well"}).json()
    assert same["version"] == 2
    cleared = client.patch(url, json={"model_id": None}).json()
    assert (cleared["model_id"], cleared["model"], cleared["version"]) == (None, None, 2)

    make_agent(client, project["id"], name="Other")
    assert client.patch(url, json={"name": "Other"}).status_code == 409


def test_agents_are_scoped_to_their_project(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Other")
    agent = make_agent(client, project["id"])
    assert client.get(f"/api/v1/projects/{other['id']}/agents/{agent['id']}").status_code == 404
    assert client.patch(f"/api/v1/projects/{other['id']}/agents/{agent['id']}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/api/v1/projects/{other['id']}/agents/{agent['id']}").status_code == 404


def test_agent_in_use_cannot_be_deleted(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    pid = project["id"]
    client.put(
        f"/api/v1/projects/{pid}/pipeline",
        json={"card_generation": [{"agent_id": agent["id"]}]},
    )
    board = default_board(client, pid)
    client.put(f"/api/v1/boards/{board['id']}/pipeline", json={"columns": {"doing": [{"agent_id": agent["id"]}]}})
    detail = client.get(f"/api/v1/projects/{pid}/agents/{agent['id']}").json()
    project_level = {
        "project_id": pid,
        "project_name": project["name"],
        "board_id": None,
        "board_prefix": None,
        "board_name": None,
    }
    expected = [
        {"scope": "card_generation", "target": "card_generation", "target_name": "Geração de cards", "position": 0,
         **project_level},
        {
            "project_id": pid,
            "project_name": project["name"],
            "scope": "column",
            "target": "doing",
            "target_name": "Doing",
            "position": 0,
            "board_id": board["id"],
            "board_prefix": board["prefix"],
            "board_name": board["name"],
        },
    ]
    assert (detail["usage_count"], detail["usages"]) == (2, expected)

    blocked = client.delete(f"/api/v1/projects/{pid}/agents/{agent['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["usages"] == expected

    client.put(f"/api/v1/projects/{pid}/pipeline", json={"card_generation": []})
    client.put(f"/api/v1/boards/{board['id']}/pipeline", json={"columns": {"doing": []}})
    assert client.delete(f"/api/v1/projects/{pid}/agents/{agent['id']}").status_code == 204
    assert [a["name"] for a in client.get(f"/api/v1/projects/{pid}/agents").json()] == [
        "Arquiteto técnico",
        "Discover",
        "Gerador de cards",
    ]


def test_agent_changes_are_broadcast(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        browser.receive_json()  # RUNNER_STATUS
        make_agent(client, project["id"])
        assert browser.receive_json() == {"type": "AGENTS_CHANGED", "project_id": project["id"]}


def test_unknown_model_id_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/agents"
    missing = "00000000-0000-0000-0000-000000000001"
    created = client.post(url, json={"name": "A", "prompt": "x", "model_id": missing})
    assert created.status_code == 422 and created.json()["errors"][0]["loc"] == ["body", "model_id"]
    agent = make_agent(client, project["id"])
    updated = client.patch(f"{url}/{agent['id']}", json={"model_id": missing})
    assert updated.status_code == 422
    assert client.post(url, json={"name": "B", "prompt": "x", "model": "sonnet"}).status_code == 422
    unchanged = client.get(f"{url}/{agent['id']}").json()
    assert (unchanged["model_id"], unchanged["model"], unchanged["version"]) == (None, None, 1)


def test_litellm_harness_model_is_rejected_for_cli_agents(client: TestClient) -> None:
    project = make_project(client)
    profile = client.post(
        "/api/v1/provider-profiles",
        json={"name": "Gemini Cloud", "provider": "gemini", "token": "sk-gemini"},
    ).json()
    litellm_model = client.post(
        "/api/v1/models",
        json={
            "title": "Gemini Flash",
            "identifier": "gemini-2.5-flash",
            "harness": "litellm",
            "provider_profile_id": profile["id"],
        },
    ).json()

    url = f"/api/v1/projects/{project['id']}/agents"
    bad_create = client.post(url, json={"name": "Bot", "prompt": "x", "model_id": litellm_model["id"]})
    assert bad_create.status_code == 422
    assert bad_create.json()["errors"] == [
        {"loc": ["body", "model_id"], "msg": "model harness is not compatible with CLI agents"}
    ]

    agent = make_agent(client, project["id"])
    bad_update = client.patch(f"{url}/{agent['id']}", json={"model_id": litellm_model["id"]})
    assert bad_update.status_code == 422
    assert bad_update.json()["errors"] == [
        {"loc": ["body", "model_id"], "msg": "model harness is not compatible with CLI agents"}
    ]


# ---------- effort (epic f075e931, D2/D6/D10/D13/D14) ----------


def test_create_validates_the_effort_against_the_model(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    plain = make_model(client, "Plain", "plain-effort")
    url = f"/api/v1/projects/{project['id']}/agents"

    created = client.post(url, json={"name": "A", "prompt": "x", "model_id": model["id"], "effort": "high"})
    assert created.status_code == 201, created.text
    agent = created.json()
    assert (agent["effort"], agent["version"]) == ("high", 1)
    assert client.get(f"{url}/{agent['id']}").json()["effort"] == "high"
    assert next(a for a in client.get(url).json() if a["id"] == agent["id"])["effort"] == "high"

    no_model = client.post(url, json={"name": "B", "prompt": "x", "effort": "high"})
    assert no_model.status_code == 422
    assert no_model.json()["errors"] == [
        {"loc": ["body", "effort"], "msg": "effort requires a model"}
    ]

    invalid = client.post(url, json={"name": "C", "prompt": "x", "model_id": model["id"], "effort": "max"})
    assert invalid.status_code == 422
    assert invalid.json()["errors"][0]["loc"] == ["body", "effort"]

    no_levels = client.post(url, json={"name": "D", "prompt": "x", "model_id": plain["id"], "effort": "low"})
    assert no_levels.status_code == 422
    assert no_levels.json()["errors"][0]["loc"] == ["body", "effort"]

    # Null is accepted and stored as None, even with a model that offers levels.
    cleared = client.post(url, json={"name": "E", "prompt": "x", "model_id": model["id"], "effort": None})
    assert cleared.status_code == 201, cleared.text
    assert cleared.json()["effort"] is None


def test_update_validates_the_effort_and_bumps_the_version_once(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    agent = make_agent(client, project["id"], name="Dev", model_id=model["id"])
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"

    low = client.patch(url, json={"effort": "low"}).json()
    assert (low["effort"], low["version"]) == ("low", 2)
    assert client.patch(url, json={"effort": "low"}).json()["version"] == 2

    rejected = client.patch(url, json={"effort": "max"})
    assert rejected.status_code == 422
    assert rejected.json()["errors"] == [
        {"loc": ["body", "effort"], "msg": "unsupported effort level: max"}
    ]
    unchanged = client.get(url).json()
    assert (unchanged["effort"], unchanged["version"]) == ("low", 2)

    cleared = client.patch(url, json={"effort": None}).json()
    assert (cleared["effort"], cleared["version"]) == (None, 3)

    unlinked = client.patch(url, json={"model_id": None}).json()
    assert (unlinked["model_id"], unlinked["effort"], unlinked["version"]) == (None, None, 4)
    without_model = client.patch(url, json={"effort": "low"})
    assert without_model.status_code == 422
    assert without_model.json()["errors"][0]["loc"] == ["body", "effort"]


def test_switching_models_clears_only_the_effort_the_new_list_lacks(client: TestClient) -> None:
    project = make_project(client)
    first = make_model(client, "First", "first-effort", available_efforts=["low", "high"])
    second = make_model(client, "Second", "second-effort", available_efforts=["high"])
    plain = make_model(client, "Plain", "plain-effort")
    pid = project["id"]
    low_agent = make_agent(client, pid, name="Low", model_id=first["id"], effort="low")
    high_agent = make_agent(client, pid, name="High", model_id=first["id"], effort="high")
    low_url = f"/api/v1/projects/{pid}/agents/{low_agent['id']}"
    high_url = f"/api/v1/projects/{pid}/agents/{high_agent['id']}"

    # A level the new model does not offer is dropped, and the model change bumps the version once.
    switched = client.patch(low_url, json={"model_id": second["id"]}).json()
    assert (switched["model"]["identifier"], switched["effort"], switched["version"]) == ("second-effort", None, 2)
    # A level the new model still offers is kept.
    kept = client.patch(high_url, json={"model_id": second["id"]}).json()
    assert (kept["model"]["identifier"], kept["effort"], kept["version"]) == ("second-effort", "high", 2)

    # An explicit effort for the new model is validated, never silently cleared (D12).
    rejected = client.patch(high_url, json={"model_id": plain["id"], "effort": "high"})
    assert rejected.status_code == 422
    assert rejected.json()["errors"][0]["loc"] == ["body", "effort"]
    still = client.get(high_url).json()
    assert (still["model"]["identifier"], still["effort"], still["version"]) == ("second-effort", "high", 2)

    # Changing model and effort together bumps the version once.
    moved = client.patch(high_url, json={"model_id": first["id"], "effort": "low"}).json()
    assert (moved["model"]["identifier"], moved["effort"], moved["version"]) == ("first-effort", "low", 3)

    # Clearing the model clears the effort that belonged to it.
    unlinked = client.patch(high_url, json={"model_id": None}).json()
    assert (unlinked["model_id"], unlinked["effort"], unlinked["version"]) == (None, None, 4)


def test_snapshot_carries_the_effort(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    agent = make_agent(client, project["id"], name="Dev", model_id=model["id"], effort="high")

    async def snapshot(session: AsyncSession) -> dict[str, Any]:
        row = (await session.scalars(select(Agent).where(Agent.id == uuid.UUID(agent["id"])))).one()
        return row.snapshot()

    assert run_db(snapshot)["effort"] == "high"
    client.patch(f"/api/v1/projects/{project['id']}/agents/{agent['id']}", json={"effort": None})
    assert run_db(snapshot)["effort"] is None


# ---------- global agents (epic 49b8092f, D1, D2, D5) ----------


def test_create_global_agent_visible_across_projects_and_unique_globally(client: TestClient) -> None:
    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")

    created = client.post(
        f"/api/v1/projects/{proj_a['id']}/agents",
        json={"name": "Shared Reviewer", "prompt": "Review everything", "is_global": True},
    )
    assert created.status_code == 201, created.text
    global_agent = created.json()
    assert global_agent["project_id"] is None
    assert global_agent["is_global"] is True

    # Visible in another project's listing and detail endpoint.
    listed_b = client.get(f"/api/v1/projects/{proj_b['id']}/agents").json()
    match_b = [a for a in listed_b if a["id"] == global_agent["id"]]
    assert len(match_b) == 1
    assert match_b[0]["project_id"] is None and match_b[0]["is_global"] is True
    detail_b = client.get(f"/api/v1/projects/{proj_b['id']}/agents/{global_agent['id']}")
    assert detail_b.status_code == 200
    assert detail_b.json()["is_global"] is True

    # Two global agents cannot share a name, even when created from different projects.
    dup_global = client.post(
        f"/api/v1/projects/{proj_b['id']}/agents",
        json={"name": "Shared Reviewer", "prompt": "x", "is_global": True},
    )
    assert dup_global.status_code == 409
    assert dup_global.json()["detail"] == "Agent name already in use"

    # A local agent may share a name with a global agent; listing orders global first on exact tie.
    local_same = client.post(
        f"/api/v1/projects/{proj_b['id']}/agents",
        json={"name": "Shared Reviewer", "prompt": "Local override", "is_global": False},
    )
    assert local_same.status_code == 201
    assert local_same.json()["project_id"] == proj_b["id"]
    assert local_same.json()["is_global"] is False

    listed_b_after = client.get(f"/api/v1/projects/{proj_b['id']}/agents").json()
    ties = [a for a in listed_b_after if a["name"] == "Shared Reviewer"]
    assert [a["is_global"] for a in ties] == [True, False]


def test_unified_listing_order_and_project_scoped_usage_count(client: TestClient) -> None:
    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")

    global_alpha = client.post(
        f"/api/v1/projects/{proj_a['id']}/agents",
        json={"name": "alpha", "prompt": "p", "is_global": True},
    ).json()
    local_beta = make_agent(client, proj_a["id"], name="Beta")
    # Put local_beta into a pipeline in proj_a and check usage_count is 1 in proj_a, 0 in proj_b.
    client.put(
        f"/api/v1/projects/{proj_a['id']}/pipeline",
        json={"card_generation": [{"agent_id": local_beta["id"]}]},
    )

    listed_a = client.get(f"/api/v1/projects/{proj_a['id']}/agents").json()
    names_a = [a["name"] for a in listed_a]
    assert names_a == sorted(names_a, key=lambda n: (n.lower(), n))
    counts_a = {a["id"]: a["usage_count"] for a in listed_a}
    assert counts_a[local_beta["id"]] == 1
    assert counts_a[global_alpha["id"]] == 0

    listed_b = client.get(f"/api/v1/projects/{proj_b['id']}/agents").json()
    assert global_alpha["id"] in {a["id"] for a in listed_b}
    assert local_beta["id"] not in {a["id"] for a in listed_b}


def test_promote_local_agent_to_global_and_reject_demotion(client: TestClient) -> None:
    from datetime import UTC, datetime

    from sqlalchemy.orm import selectinload

    from app.models import AgentRun, PipelineScope, Project, TaskCard, UsageRecord
    from app.models.enums import UsageSource, UsageState

    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")
    local_agent = make_agent(client, proj_a["id"], name="Promotable")

    # Seed an AgentRun and UsageRecord referencing this agent to verify both survive promotion intact.
    async def seed_history(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
        board_row = default_board(client, proj_a["id"])
        card = TaskCard(
            project_id=uuid.UUID(proj_a["id"]),
            board_id=uuid.UUID(board_row["id"]),
            repository_id=uuid.UUID(proj_a["repositories"][0]["id"]),
            number=1,
            column="doing",
            position=0,
            title="T",
        )
        session.add(card)
        await session.flush()
        agent_row = await session.get(Agent, uuid.UUID(local_agent["id"]))
        assert agent_row is not None
        run = AgentRun(
            project_id=uuid.UUID(proj_a["id"]),
            job_id=uuid.uuid4(),
            card_id=card.id,
            board_id=uuid.UUID(board_row["id"]),
            scope=PipelineScope.COLUMN,
            target="doing",
            step_index=0,
            agent_id=agent_row.id,
            agent_snapshot=agent_row.snapshot(),
        )
        usage = UsageRecord(
            project_id=uuid.UUID(proj_a["id"]),
            source=UsageSource.CARD,
            agent_id=agent_row.id,
            agent_name=agent_row.name,
            agent_version=agent_row.version,
            run_status="success",
            occurred_at=datetime.now(UTC),
            state=UsageState.COMPLETE,
        )
        session.add_all([run, usage])
        await session.commit()
        return run.id, usage.id

    run_id, usage_id = run_db(seed_history)

    # Also verify promoting while Project.agents is loaded does not trigger delete-orphan (D12).
    async def promote_with_project_loaded(session: AsyncSession) -> None:
        project_row = (
            await session.scalars(
                select(Project).where(Project.id == uuid.UUID(proj_a["id"])).options(selectinload(Project.agents))
            )
        ).one()
        assert any(a.id == uuid.UUID(local_agent["id"]) for a in project_row.agents)

    run_db(promote_with_project_loaded)

    promoted = client.patch(
        f"/api/v1/projects/{proj_a['id']}/agents/{local_agent['id']}",
        json={"is_global": True},
    )
    assert promoted.status_code == 200, promoted.text
    body = promoted.json()
    assert body["project_id"] is None
    assert body["is_global"] is True
    assert body["version"] == 1  # Promotion alone must not bump version.

    # Demotion back to local is rejected with 422 on body.is_global.
    demote = client.patch(
        f"/api/v1/projects/{proj_b['id']}/agents/{local_agent['id']}",
        json={"is_global": False},
    )
    assert demote.status_code == 422
    assert demote.json()["errors"][0]["loc"] == ["body", "is_global"]

    # Agent, snapshot, AgentRun, and UsageRecord remain intact.
    async def verify_intact(session: AsyncSession) -> tuple[uuid.UUID | None, uuid.UUID | None, dict[str, Any]]:
        agent_row = await session.get(Agent, uuid.UUID(local_agent["id"]))
        run_row = await session.get(AgentRun, run_id)
        usage_row = await session.get(UsageRecord, usage_id)
        assert agent_row is not None and run_row is not None and usage_row is not None
        return run_row.agent_id, usage_row.agent_id, agent_row.snapshot()

    r_agent_id, u_agent_id, snap = run_db(verify_intact)
    assert r_agent_id == uuid.UUID(local_agent["id"])
    assert u_agent_id == uuid.UUID(local_agent["id"])
    assert snap["name"] == "Promotable" and snap["version"] == 1


def test_promote_conflict_with_existing_global_name(client: TestClient) -> None:
    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")
    client.post(
        f"/api/v1/projects/{proj_a['id']}/agents",
        json={"name": "Collision", "prompt": "global", "is_global": True},
    )
    local = make_agent(client, proj_b["id"], name="Collision")

    conflict = client.patch(
        f"/api/v1/projects/{proj_b['id']}/agents/{local['id']}",
        json={"is_global": True},
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"] == "Agent name already in use"


def test_deleting_project_removes_local_agents_and_preserves_globals(client: TestClient) -> None:
    from app.models import Project

    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")
    local_a = make_agent(client, proj_a["id"], name="LocalOnly")
    global_a = client.post(
        f"/api/v1/projects/{proj_a['id']}/agents",
        json={"name": "GlobalFromA", "prompt": "p", "is_global": True},
    ).json()
    promoted_a = make_agent(client, proj_a["id"], name="PromotedFromA")
    client.patch(f"/api/v1/projects/{proj_a['id']}/agents/{promoted_a['id']}", json={"is_global": True})

    async def delete_proj_a(session: AsyncSession) -> None:
        proj_row = await session.get(Project, uuid.UUID(proj_a["id"]))
        assert proj_row is not None
        await session.delete(proj_row)
        await session.commit()

    run_db(delete_proj_a)

    listed_b = client.get(f"/api/v1/projects/{proj_b['id']}/agents").json()
    ids_b = {a["id"] for a in listed_b}
    assert global_a["id"] in ids_b
    assert promoted_a["id"] in ids_b
    assert local_a["id"] not in ids_b


def test_agent_endpoints_require_existing_project(client: TestClient) -> None:
    proj = make_project(client, name="Real")
    global_agent = client.post(
        f"/api/v1/projects/{proj['id']}/agents",
        json={"name": "Global", "prompt": "p", "is_global": True},
    ).json()
    missing_proj = str(uuid.uuid4())

    assert client.get(f"/api/v1/projects/{missing_proj}/agents/{global_agent['id']}").status_code == 404
    assert (
        client.patch(f"/api/v1/projects/{missing_proj}/agents/{global_agent['id']}", json={"name": "X"}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/projects/{missing_proj}/agents/{global_agent['id']}").status_code == 404


def test_global_agent_changes_broadcast_to_all_connected_projects(client: TestClient) -> None:
    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")
    with (
        client.websocket_connect(f"/ws/clients?project_id={proj_a['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={proj_b['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS

        # Creating a global agent in A notifies both A and B.
        created = client.post(
            f"/api/v1/projects/{proj_a['id']}/agents",
            json={"name": "GlobalWS", "prompt": "p", "is_global": True},
        ).json()
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}

        # Editing the global agent notifies both A and B.
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}",
            json={"description": "updated"},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}

        # Deleting the global agent notifies both A and B.
        client.delete(f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}")
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}

        # Promoting a local agent from A notifies both A and B.
        local = make_agent(client, proj_a["id"], name="LocalToPromote")
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{local['id']}",
            json={"is_global": True},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}


def test_agent_tag_link_changes_broadcast_agent_tags_changed(client: TestClient) -> None:
    proj_a = make_project(client, name="Tags WS A")
    proj_b = make_project(client, name="Tags WS B")
    tag_1 = client.post("/api/v1/agent-tags", json={"name": "api"}).json()
    tag_2 = client.post("/api/v1/agent-tags", json={"name": "ui"}).json()

    with (
        client.websocket_connect(f"/ws/clients?project_id={proj_a['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={proj_b['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS

        # Creating a local agent with tags emits AGENTS_CHANGED (A) + AGENT_TAGS_CHANGED (A and B).
        created = client.post(
            f"/api/v1/projects/{proj_a['id']}/agents",
            json={"name": "Tagged", "prompt": "p", "tag_ids": [tag_1["id"]]},
        ).json()
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Updating only description does NOT emit AGENT_TAGS_CHANGED (just AGENTS_CHANGED on A).
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}",
            json={"description": "no tag change"},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}

        # Sending the exact same tag_ids does NOT emit AGENT_TAGS_CHANGED.
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}",
            json={"tag_ids": [tag_1["id"]]},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}

        # Changing tag_ids emits AGENTS_CHANGED (A) + AGENT_TAGS_CHANGED (A and B).
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}",
            json={"tag_ids": [tag_2["id"]]},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Promoting a local agent with tags to global emits AGENTS_CHANGED + AGENT_TAGS_CHANGED to A and B.
        client.patch(
            f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}",
            json={"is_global": True},
        )
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}

        # Deleting a global agent with tags emits AGENTS_CHANGED + AGENT_TAGS_CHANGED to A and B.
        client.delete(f"/api/v1/projects/{proj_a['id']}/agents/{created['id']}")
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}
        assert ws_a.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENT_TAGS_CHANGED", "project_id": proj_b["id"]}


def test_global_agent_multi_project_usages_and_scoped_usage_count(client: TestClient) -> None:
    from app.models import PipelineScope, PipelineStep

    proj_z = make_project(client, name="Zeta")
    proj_a = make_project(client, name="Alpha")
    proj_m = make_project(client, name="Middle")
    board_z = default_board(client, proj_z["id"])
    board_a = default_board(client, proj_a["id"])
    board_m = default_board(client, proj_m["id"])

    agent = client.post(
        f"/api/v1/projects/{proj_z['id']}/agents",
        json={"name": "GlobalMulti", "prompt": "p", "is_global": True},
    ).json()
    aid = uuid.UUID(agent["id"])

    # Insert cross-project steps directly so this test does not depend on PUT /pipeline supporting global agents yet.
    async def seed_steps(session: AsyncSession) -> None:
        session.add_all(
            [
                PipelineStep(
                    project_id=uuid.UUID(proj_z["id"]),
                    board_id=uuid.UUID(board_z["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    position=0,
                    agent_id=aid,
                ),
                PipelineStep(
                    project_id=uuid.UUID(proj_z["id"]),
                    scope=PipelineScope.CARD_GENERATION,
                    target="card_generation",
                    position=1,
                    agent_id=aid,
                ),
                PipelineStep(
                    project_id=uuid.UUID(proj_m["id"]),
                    board_id=uuid.UUID(board_m["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    position=0,
                    agent_id=aid,
                ),
                PipelineStep(
                    project_id=uuid.UUID(proj_a["id"]),
                    scope=PipelineScope.DISCOVER,
                    target="discover",
                    position=1,
                    agent_id=aid,
                ),
                PipelineStep(
                    project_id=uuid.UUID(proj_a["id"]),
                    board_id=uuid.UUID(board_a["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    position=0,
                    agent_id=aid,
                ),
            ]
        )
        await session.commit()

    run_db(seed_steps)

    # From Zeta: usage_count is 2 (< 5 total), Zeta usages come first, then Alpha, then Middle.
    detail_z = client.get(f"/api/v1/projects/{proj_z['id']}/agents/{agent['id']}").json()
    assert detail_z["usage_count"] == 2
    assert [(u["project_name"], u["scope"], u["target"]) for u in detail_z["usages"]] == [
        ("Zeta", "card_generation", "card_generation"),
        ("Zeta", "column", "doing"),
        ("Alpha", "discover", "discover"),
        ("Alpha", "column", "doing"),
        ("Middle", "column", "doing"),
    ]
    assert detail_z["usages"][0]["project_id"] == proj_z["id"]
    assert detail_z["usages"][3]["board_name"] == board_a["name"]

    # From Middle: usage_count is 1, Middle usages come first, then Alpha, then Zeta.
    detail_m = client.get(f"/api/v1/projects/{proj_m['id']}/agents/{agent['id']}").json()
    assert detail_m["usage_count"] == 1
    assert [(u["project_name"], u["scope"], u["target"]) for u in detail_m["usages"]] == [
        ("Middle", "column", "doing"),
        ("Alpha", "discover", "discover"),
        ("Alpha", "column", "doing"),
        ("Zeta", "card_generation", "card_generation"),
        ("Zeta", "column", "doing"),
    ]

    # Deleting from Middle returns 409 with all usages ordered alphabetically by project_name.
    blocked = client.delete(f"/api/v1/projects/{proj_m['id']}/agents/{agent['id']}")
    assert blocked.status_code == 409
    assert [(u["project_name"], u["scope"], u["target"]) for u in blocked.json()["usages"]] == [
        ("Alpha", "discover", "discover"),
        ("Alpha", "column", "doing"),
        ("Middle", "column", "doing"),
        ("Zeta", "card_generation", "card_generation"),
        ("Zeta", "column", "doing"),
    ]


def test_global_agent_used_only_in_other_project_cannot_be_deleted_and_unused_can(client: TestClient) -> None:
    from sqlalchemy import delete

    from app.models import PipelineScope, PipelineStep

    proj_a = make_project(client, name="Alpha")
    proj_b = make_project(client, name="Beta")
    board_b = default_board(client, proj_b["id"])

    agent = client.post(
        f"/api/v1/projects/{proj_a['id']}/agents",
        json={"name": "GlobalOtherOnly", "prompt": "p", "is_global": True},
    ).json()
    aid = uuid.UUID(agent["id"])

    async def link_in_b(session: AsyncSession) -> None:
        session.add(
            PipelineStep(
                project_id=uuid.UUID(proj_b["id"]),
                board_id=uuid.UUID(board_b["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                position=0,
                agent_id=aid,
            )
        )
        await session.commit()

    run_db(link_in_b)

    # Viewed from Alpha: usage_count is 0, but usages lists Beta's step.
    detail_a = client.get(f"/api/v1/projects/{proj_a['id']}/agents/{agent['id']}").json()
    assert detail_a["usage_count"] == 0
    assert len(detail_a["usages"]) == 1
    assert detail_a["usages"][0]["project_id"] == proj_b["id"]
    assert detail_a["usages"][0]["project_name"] == "Beta"

    # Deleting from Alpha is blocked with 409 and returns Beta's project and board info.
    blocked = client.delete(f"/api/v1/projects/{proj_a['id']}/agents/{agent['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["usages"] == [
        {
            "project_id": proj_b["id"],
            "project_name": "Beta",
            "scope": "column",
            "target": "doing",
            "target_name": "Doing",
            "position": 0,
            "board_id": board_b["id"],
            "board_prefix": board_b["prefix"],
            "board_name": board_b["name"],
        }
    ]

    # Once unused everywhere, deletion succeeds with 204.
    async def unlink_in_b(session: AsyncSession) -> None:
        await session.execute(delete(PipelineStep).where(PipelineStep.agent_id == aid))
        await session.commit()

    run_db(unlink_in_b)
    assert client.delete(f"/api/v1/projects/{proj_a['id']}/agents/{agent['id']}").status_code == 204


# ---------- fallback model (epic f80aaa16, D1) ----------


def test_create_and_update_agent_with_fallback_model_and_effort(client: TestClient) -> None:
    project = make_project(client)
    primary = make_model(client, "Sonnet", "claude-sonnet-4", harness="claude", available_efforts=["low", "high"])
    fallback_agy = make_model(client, "Gemini CLI", "gemini-2.5-pro", harness="agy", available_efforts=["medium", "high"])
    url = f"/api/v1/projects/{project['id']}/agents"

    created = client.post(
        url,
        json={
            "name": "CrossHarness",
            "prompt": "p",
            "model_id": primary["id"],
            "effort": "high",
            "fallback_model_id": fallback_agy["id"],
            "fallback_effort": "medium",
        },
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    assert agent["fallback_model_id"] == fallback_agy["id"]
    assert agent["fallback_model"]["identifier"] == "gemini-2.5-pro"
    assert agent["fallback_model"]["harness"] == "agy"
    assert agent["fallback_effort"] == "medium"
    assert agent["version"] == 1

    # Also works when primary model_id is None (tool default).
    default_primary = client.post(
        url,
        json={
            "name": "DefaultPrimary",
            "prompt": "p",
            "fallback_model_id": fallback_agy["id"],
            "fallback_effort": "high",
        },
    )
    assert default_primary.status_code == 201, default_primary.text
    assert default_primary.json()["model_id"] is None
    assert default_primary.json()["fallback_model_id"] == fallback_agy["id"]
    assert default_primary.json()["fallback_effort"] == "high"

    # Both GET detail and GET list expose the fallback fields.
    detail = client.get(f"{url}/{agent['id']}").json()
    assert detail["fallback_model_id"] == fallback_agy["id"]
    assert detail["fallback_effort"] == "medium"
    listed = next(a for a in client.get(url).json() if a["id"] == agent["id"])
    assert listed["fallback_model_id"] == fallback_agy["id"]
    assert listed["fallback_effort"] == "medium"

    # Editing fallback_effort directly bumps version; sending the same value does not.
    updated_effort = client.patch(f"{url}/{agent['id']}", json={"fallback_effort": "high"}).json()
    assert (updated_effort["fallback_effort"], updated_effort["version"]) == ("high", 2)
    assert client.patch(f"{url}/{agent['id']}", json={"fallback_effort": "high"}).json()["version"] == 2

    # Clearing fallback_effort and fallback_model_id bumps version and clears relation.
    cleared_effort = client.patch(f"{url}/{agent['id']}", json={"fallback_effort": None}).json()
    assert (cleared_effort["fallback_effort"], cleared_effort["version"]) == (None, 3)
    cleared_model = client.patch(f"{url}/{agent['id']}", json={"fallback_model_id": None}).json()
    assert (cleared_model["fallback_model_id"], cleared_model["fallback_model"], cleared_model["version"]) == (
        None,
        None,
        4,
    )


def test_fallback_model_rejects_unknown_and_non_cli_harness(client: TestClient) -> None:
    project = make_project(client)
    profile = client.post(
        "/api/v1/provider-profiles",
        json={"name": "Gemini Cloud FB", "provider": "gemini", "token": "sk-gemini"},
    ).json()
    litellm_model = client.post(
        "/api/v1/models",
        json={
            "title": "Gemini Flash FB",
            "identifier": "gemini-2.5-flash-fb",
            "harness": "litellm",
            "provider_profile_id": profile["id"],
        },
    ).json()
    url = f"/api/v1/projects/{project['id']}/agents"
    missing = "00000000-0000-0000-0000-000000000001"

    bad_unknown = client.post(url, json={"name": "A", "prompt": "p", "fallback_model_id": missing})
    assert bad_unknown.status_code == 422
    assert bad_unknown.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]

    bad_cli = client.post(url, json={"name": "B", "prompt": "p", "fallback_model_id": litellm_model["id"]})
    assert bad_cli.status_code == 422
    assert bad_cli.json()["errors"] == [
        {"loc": ["body", "fallback_model_id"], "msg": "model harness is not compatible with CLI agents"}
    ]

    agent = make_agent(client, project["id"])
    bad_update = client.patch(f"{url}/{agent['id']}", json={"fallback_model_id": litellm_model["id"]})
    assert bad_update.status_code == 422
    assert bad_update.json()["errors"] == [
        {"loc": ["body", "fallback_model_id"], "msg": "model harness is not compatible with CLI agents"}
    ]


def test_fallback_effort_validation_and_auto_clear_on_model_switch(client: TestClient) -> None:
    project = make_project(client)
    fb_full = make_model(client, "FB Full", "fb-full", available_efforts=["low", "medium", "high"])
    fb_partial = make_model(client, "FB Partial", "fb-partial", available_efforts=["low", "medium"])
    fb_limited = make_model(client, "FB Limited", "fb-limited", available_efforts=["low"])
    url = f"/api/v1/projects/{project['id']}/agents"

    no_model = client.post(url, json={"name": "NoFB", "prompt": "p", "fallback_effort": "low"})
    assert no_model.status_code == 422
    assert no_model.json()["errors"] == [
        {"loc": ["body", "fallback_effort"], "msg": "effort requires a model"}
    ]

    unsupported = client.post(
        url, json={"name": "BadEffort", "prompt": "p", "fallback_model_id": fb_partial["id"], "fallback_effort": "max"}
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["errors"][0]["loc"] == ["body", "fallback_effort"]

    agent = client.post(
        url,
        json={"name": "SwitchFB", "prompt": "p", "fallback_model_id": fb_full["id"], "fallback_effort": "medium"},
    ).json()
    agent_url = f"{url}/{agent['id']}"

    # Compatible effort is preserved when switching fallback_model_id.
    kept = client.patch(agent_url, json={"fallback_model_id": fb_partial["id"]}).json()
    assert (kept["fallback_model_id"], kept["fallback_effort"], kept["version"]) == (fb_partial["id"], "medium", 2)

    # Incompatible effort is automatically cleared when switching fallback_model_id.
    dropped = client.patch(agent_url, json={"fallback_model_id": fb_limited["id"]}).json()
    assert (dropped["fallback_model_id"], dropped["fallback_effort"], dropped["version"]) == (fb_limited["id"], None, 3)

    # Clearing fallback_model_id also clears fallback_effort.
    client.patch(agent_url, json={"fallback_effort": "low"})
    cleared = client.patch(agent_url, json={"fallback_model_id": None}).json()
    assert (cleared["fallback_model_id"], cleared["fallback_effort"]) == (None, None)


def test_fallback_and_custom_command_rules(client: TestClient) -> None:
    project = make_project(client)
    fb = make_model(client, "FB", "fb-cmd", available_efforts=["low"])
    url = f"/api/v1/projects/{project['id']}/agents"

    bad_create_model = client.post(
        url, json={"name": "CmdFB", "prompt": "p", "command": "echo hi", "fallback_model_id": fb["id"]}
    )
    assert bad_create_model.status_code == 422
    assert bad_create_model.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]

    bad_create_effort = client.post(
        url, json={"name": "CmdEffort", "prompt": "p", "command": "echo hi", "fallback_effort": "low"}
    )
    assert bad_create_effort.status_code == 422
    assert bad_create_effort.json()["errors"][0]["loc"] == ["body", "fallback_effort"]

    # Blank command is normalized to None, so fallback is allowed.
    blank_cmd = client.post(
        url, json={"name": "BlankCmd", "prompt": "p", "command": "   ", "fallback_model_id": fb["id"], "fallback_effort": "low"}
    )
    assert blank_cmd.status_code == 201, blank_cmd.text
    agent = blank_cmd.json()
    assert (agent["command"], agent["fallback_model_id"], agent["fallback_effort"]) == (None, fb["id"], "low")

    # Activating command on update clears existing fallback and effort and bumps version.
    agent_url = f"{url}/{agent['id']}"
    activated = client.patch(agent_url, json={"command": "my-cli --run"}).json()
    assert activated["command"] == "my-cli --run"
    assert activated["fallback_model_id"] is None
    assert activated["fallback_model"] is None
    assert activated["fallback_effort"] is None
    assert activated["version"] == 2

    # Trying to set fallback while command is active fails with 422.
    rejected = client.patch(agent_url, json={"fallback_model_id": fb["id"]})
    assert rejected.status_code == 422
    assert rejected.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]


def test_fallback_same_as_explicit_primary_model_rejected(client: TestClient) -> None:
    project = make_project(client)
    model_a = make_model(client, "Model A", "model-a")
    model_b = make_model(client, "Model B", "model-b")
    url = f"/api/v1/projects/{project['id']}/agents"

    same_create = client.post(
        url, json={"name": "Same", "prompt": "p", "model_id": model_a["id"], "fallback_model_id": model_a["id"]}
    )
    assert same_create.status_code == 422
    assert same_create.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]

    agent = client.post(
        url, json={"name": "Distinct", "prompt": "p", "model_id": model_a["id"], "fallback_model_id": model_b["id"]}
    ).json()
    agent_url = f"{url}/{agent['id']}"

    same_via_fb = client.patch(agent_url, json={"fallback_model_id": model_a["id"]})
    assert same_via_fb.status_code == 422
    assert same_via_fb.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]

    same_via_primary = client.patch(agent_url, json={"model_id": model_b["id"]})
    assert same_via_primary.status_code == 422
    assert same_via_primary.json()["errors"][0]["loc"] == ["body", "fallback_model_id"]

    # Nothing was silently cleared and version did not change.
    unchanged = client.get(agent_url).json()
    assert (unchanged["model_id"], unchanged["fallback_model_id"], unchanged["version"]) == (
        model_a["id"],
        model_b["id"],
        1,
    )


def test_agent_snapshot_includes_fallback_fields(client: TestClient) -> None:
    project = make_project(client)
    primary = make_model(client, "Primary Title", "claude-sonnet-4")
    fallback = make_model(client, "Fallback Title", "gemini-2.5-pro", harness="agy", available_efforts=["medium"])
    secret_token = "sk-ant-fallback-secret-token"
    profile_resp = client.post(
        "/api/v1/provider-profiles",
        json={
            "name": "Anthropic FB Profile",
            "provider": "anthropic",
            "base_url": "https://proxy.example.com",
            "token": secret_token,
        },
    )
    assert profile_resp.status_code == 201, profile_resp.text
    profile = profile_resp.json()
    fallback_with_profile = make_model(
        client,
        "Fallback CLI With Profile",
        "claude-opus-4",
        harness="claude",
        provider_profile_id=profile["id"],
        available_efforts=["high"],
    )

    without_fb = make_agent(client, project["id"], name="NoFallback", model_id=primary["id"])
    with_fb = client.post(
        f"/api/v1/projects/{project['id']}/agents",
        json={
            "name": "WithFallback",
            "prompt": "p",
            "model_id": primary["id"],
            "fallback_model_id": fallback["id"],
            "fallback_effort": "medium",
        },
    ).json()
    with_fb_profile = client.post(
        f"/api/v1/projects/{project['id']}/agents",
        json={
            "name": "WithFallbackProfile",
            "prompt": "p",
            "model_id": primary["id"],
            "fallback_model_id": fallback_with_profile["id"],
            "fallback_effort": "high",
        },
    ).json()

    async def load_snapshots(
        session: AsyncSession,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        a1 = await session.get(Agent, uuid.UUID(without_fb["id"]))
        a2 = await session.get(Agent, uuid.UUID(with_fb["id"]))
        a3 = await session.get(Agent, uuid.UUID(with_fb_profile["id"]))
        assert a1 is not None and a2 is not None and a3 is not None
        return a1.snapshot(), a2.snapshot(), a3.snapshot()

    snap_without, snap_with, snap_with_profile = run_db(load_snapshots)
    assert snap_without["model_title"] == "Primary Title"
    assert snap_without["fallback_model"] is None
    assert snap_without["fallback_model_title"] is None
    assert snap_without["fallback_harness"] is None
    assert snap_without["fallback_effort"] is None
    assert snap_without["fallback_provider_profile_id"] is None

    assert snap_with["model_title"] == "Primary Title"
    assert snap_with["fallback_model"] == "gemini-2.5-pro"
    assert snap_with["fallback_model_title"] == "Fallback Title"
    assert snap_with["fallback_harness"] == "agy"
    assert snap_with["fallback_effort"] == "medium"
    assert snap_with["fallback_provider_profile_id"] is None

    assert snap_with_profile["model_title"] == "Primary Title"
    assert snap_with_profile["fallback_model"] == "claude-opus-4"
    assert snap_with_profile["fallback_model_title"] == "Fallback CLI With Profile"
    assert snap_with_profile["fallback_harness"] == "claude"
    assert snap_with_profile["fallback_effort"] == "high"
    assert snap_with_profile["fallback_provider_profile_id"] == profile["id"]
    assert secret_token not in repr(snap_with_profile)
    assert all("token" not in key.lower() for key in snap_with_profile)


def test_duplicate_and_promote_preserve_fallback(client: TestClient) -> None:
    project = make_project(client)
    primary = make_model(client, "Primary", "claude-sonnet-4")
    fallback = make_model(client, "Fallback", "gemini-2.5-pro", harness="agy", available_efforts=["high"])
    url = f"/api/v1/projects/{project['id']}/agents"

    original = client.post(
        url,
        json={
            "name": "Original",
            "prompt": "Do work",
            "model_id": primary["id"],
            "fallback_model_id": fallback["id"],
            "fallback_effort": "high",
        },
    ).json()

    # Duplicate via existing REST contract (GET + POST).
    fetched = client.get(f"{url}/{original['id']}").json()
    duplicated = client.post(
        url,
        json={
            "name": f"{fetched['name']} (copy)",
            "description": fetched["description"],
            "model_id": fetched["model_id"],
            "prompt": fetched["prompt"],
            "skills": fetched["skills"],
            "command": fetched["command"],
            "can_write": fetched["can_write"],
            "effort": fetched["effort"],
            "fallback_model_id": fetched["fallback_model_id"],
            "fallback_effort": fetched["fallback_effort"],
        },
    ).json()
    assert duplicated["fallback_model_id"] == fallback["id"]
    assert duplicated["fallback_model"]["identifier"] == "gemini-2.5-pro"
    assert duplicated["fallback_effort"] == "high"

    # Promote to global preserves fallback model and effort.
    promoted = client.patch(f"{url}/{original['id']}", json={"is_global": True}).json()
    assert promoted["is_global"] is True
    assert promoted["project_id"] is None
    assert promoted["fallback_model_id"] == fallback["id"]
    assert promoted["fallback_model"]["identifier"] == "gemini-2.5-pro"
    assert promoted["fallback_effort"] == "high"



# ---------- seleção de ações (epic 1cc2aba3, D4/D9/D10/D12/D13) ----------


def _actions_url(project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/agents"


def test_new_agent_starts_with_no_actions_and_no_skills(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(_actions_url(project), json={"name": "Blank", "prompt": "Go"}).json()
    assert (created["actions"], created["skills"], created["rollout_summary"]) == ([], [], None)
    assert all("actions" in a for a in client.get(_actions_url(project)).json())


def test_actions_are_stored_sorted_without_repeats(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(
        _actions_url(project),
        json={"name": "Sel", "prompt": "Go", "actions": ["list_projects", "get_card", "get_card"]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["actions"] == ["get_card", "list_projects"]


def test_unknown_or_blocked_action_is_rejected_with_loc_in_actions(client: TestClient) -> None:
    project = make_project(client)
    url = _actions_url(project)
    created = client.post(url, json={"name": "Bad", "prompt": "Go", "actions": ["get_card", "nope", "delete_card"]})
    assert created.status_code == 422
    errors = created.json()["errors"]
    # Sorted before validation: delete_card < get_card < nope.
    assert sorted((tuple(e["loc"]), e["msg"]) for e in errors) == [
        (("body", "actions", 0), "blocked action: delete_card"),
        (("body", "actions", 2), "unknown action: nope"),
    ]
    agent = make_agent(client, project["id"], name="Ok")
    patched = client.patch(f"{url}/{agent['id']}", json={"actions": ["delete_agent"]})
    assert patched.status_code == 422
    assert patched.json()["errors"][0]["loc"] == ["body", "actions", 0]
    assert client.get(f"{url}/{agent['id']}").json()["actions"] == []


def test_changing_actions_or_skills_creates_a_new_version(client: TestClient) -> None:
    project = make_project(client)
    url = _actions_url(project)
    agent = make_agent(client, project["id"], name="Versioned")
    base = f"{url}/{agent['id']}"
    first = client.patch(base, json={"actions": ["get_card"]}).json()
    assert (first["actions"], first["version"]) == (["get_card"], agent["version"] + 1)
    same = client.patch(base, json={"actions": ["get_card"]}).json()
    assert same["version"] == first["version"]
    skills = client.patch(base, json={"skills": ["review"]}).json()
    assert skills["version"] == first["version"] + 1
    cleared = client.patch(base, json={"actions": []}).json()
    assert (cleared["actions"], cleared["version"]) == ([], skills["version"] + 1)


def test_snapshot_carries_the_actions(client: TestClient) -> None:
    project = make_project(client)
    agent = client.post(_actions_url(project), json={"name": "Snap", "prompt": "Go", "actions": ["get_card"]}).json()

    async def snap(session: AsyncSession) -> dict[str, Any]:
        row = await session.get(Agent, uuid.UUID(agent["id"]))
        assert row is not None
        return row.snapshot()

    snapshot = run_db(snap)
    assert snapshot["actions"] == ["get_card"]
    assert "rollout_summary" not in snapshot


def test_rollout_summary_is_read_only(client: TestClient) -> None:
    project = make_project(client)
    url = _actions_url(project)
    created = client.post(url, json={"name": "RO", "prompt": "Go", "rollout_summary": {"total": 1}})
    assert created.status_code == 422
    assert created.json()["detail"][0]["type"] == "extra_forbidden"
    assert created.json()["detail"][0]["loc"] == ["body", "rollout_summary"]
    agent = make_agent(client, project["id"], name="RO")
    patched = client.patch(f"{url}/{agent['id']}", json={"rollout_summary": {"total": 1}})
    assert patched.status_code == 422
    assert patched.json()["detail"][0]["type"] == "extra_forbidden"
    assert patched.json()["detail"][0]["loc"] == ["body", "rollout_summary"]


def test_global_selection_is_editable_from_another_project_and_promotion_keeps_it(client: TestClient) -> None:
    proj_a = make_project(client, name="Proj A")
    proj_b = make_project(client, name="Proj B")
    local = client.post(
        _actions_url(proj_a), json={"name": "Promo", "prompt": "Go", "skills": ["s"], "actions": ["get_card"]}
    ).json()
    promoted = client.patch(f"{_actions_url(proj_a)}/{local['id']}", json={"is_global": True}).json()
    assert (promoted["is_global"], promoted["actions"], promoted["skills"]) == (True, ["get_card"], ["s"])
    edited = client.patch(f"{_actions_url(proj_b)}/{local['id']}", json={"actions": ["list_projects"]})
    assert edited.status_code == 200, edited.text
    seen = {a["name"]: a for a in client.get(_actions_url(proj_a)).json()}
    assert seen["Promo"]["actions"] == ["list_projects"]


def test_duplicating_a_global_agent_with_the_read_contract_keeps_actions_skills_and_scope(client: TestClient) -> None:
    project = make_project(client)
    url = _actions_url(project)
    original = client.post(
        url, json={"name": "Glob", "prompt": "Go", "skills": ["s"], "actions": ["get_card"], "is_global": True}
    ).json()
    fetched = client.get(f"{url}/{original['id']}").json()
    duplicate = client.post(
        url,
        json={
            "name": "Glob (copy)",
            "prompt": fetched["prompt"],
            "skills": fetched["skills"],
            "actions": fetched["actions"],
            "is_global": fetched["is_global"],
        },
    ).json()
    assert (duplicate["is_global"], duplicate["actions"], duplicate["skills"]) == (True, ["get_card"], ["s"])


# ---------- skills_not_found (epic 1cc2aba3, D11) ----------


def _run_with_warnings(
    card: dict[str, Any], agent_id: str, version: int, names: list[str], minute: int
) -> None:
    """A finished run of the agent at `version`, minute `minute` of an hour, warning of each name."""
    from datetime import UTC, datetime

    from app.models import AgentRun, AgentRunStatus, PipelineScope

    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(card["project_id"]),
                job_id=uuid.uuid4(),
                card_id=uuid.UUID(card["id"]),
                scope=PipelineScope.COLUMN,
                target="doing",
                step_index=0,
                agent_id=uuid.UUID(agent_id),
                agent_snapshot={"name": "agent", "version": version},
                warnings=[{"code": "skill_not_found", "detail": n} for n in names],
                status=AgentRunStatus.SUCCESS,
                created_at=datetime(2026, 1, 1, 10, minute, tzinfo=UTC),
            )
        )

    run_db(work)


def test_agent_detail_reports_the_skills_not_found_of_the_current_version(client: TestClient) -> None:
    from tests.conftest import chain_card

    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev", skills=["ghost", "review"])
    card = chain_card(client, project["id"])
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"
    assert client.get(url).json()["skills_not_found"] == []

    _run_with_warnings(card, agent["id"], 1, ["ghost"], minute=1)
    assert client.get(url).json()["skills_not_found"] == ["ghost"]

    # A newer run of the same version without the warning clears it.
    _run_with_warnings(card, agent["id"], 1, [], minute=2)
    assert client.get(url).json()["skills_not_found"] == []


def test_skills_not_found_only_holds_for_the_current_version(client: TestClient) -> None:
    from tests.conftest import chain_card

    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev", skills=["ghost"])
    card = chain_card(client, project["id"])
    _run_with_warnings(card, agent["id"], 1, ["ghost"], minute=1)
    url = f"/api/v1/projects/{project['id']}/agents/{agent['id']}"

    response = client.patch(url, json={"skills": ["review"]})
    assert response.json()["version"] == 2
    assert response.json()["skills_not_found"] == []
    assert client.get(url).json()["skills_not_found"] == []


def test_skills_not_found_ignores_runs_of_other_projects(client: TestClient) -> None:
    from tests.conftest import chain_card

    project = make_project(client)
    other = make_project(client, name="Other")
    agent = make_agent(client, project["id"], name="Shared", skills=["ghost"], is_global=True)
    other_card = chain_card(client, other["id"])
    _run_with_warnings(other_card, agent["id"], 1, ["ghost"], minute=1)

    assert client.get(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").json()["skills_not_found"] == []
    assert client.get(f"/api/v1/projects/{other['id']}/agents/{agent['id']}").json()["skills_not_found"] == ["ghost"]


# ---------- tags (epic b88e5fc2, D4) ----------


def _tag(client: TestClient, name: str, color: str = "teal") -> dict[str, Any]:
    response = client.post("/api/v1/agent-tags", json={"name": name, "color": color})
    assert response.status_code == 201, response.text
    return response.json()


def _agents_url(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/agents"


def test_agent_tags_are_listed_alphabetically_in_read_and_detail(client: TestClient) -> None:
    project = make_project(client)
    zeta, alpha, accent = _tag(client, "zeta"), _tag(client, "beta"), _tag(client, "Álamo")
    response = client.post(
        _agents_url(project["id"]),
        json={"name": "A", "prompt": "p", "tag_ids": [zeta["id"], alpha["id"], accent["id"]]},
    )
    assert response.status_code == 201, response.text
    expected = [
        {"id": accent["id"], "name": "Álamo", "color": "teal"},
        {"id": alpha["id"], "name": "beta", "color": "teal"},
        {"id": zeta["id"], "name": "zeta", "color": "teal"},
    ]
    assert response.json()["tags"] == expected
    agent_id = response.json()["id"]
    assert client.get(f"{_agents_url(project['id'])}/{agent_id}").json()["tags"] == expected
    assert client.get(_agents_url(project["id"])).json()[0]["tags"] == expected


def test_agent_without_tag_ids_has_no_tags(client: TestClient) -> None:
    project = make_project(client)
    assert make_agent(client, project["id"])["tags"] == []


def test_tag_ids_are_rejected_when_unknown_repeated_or_too_many(client: TestClient) -> None:
    project = make_project(client)
    url = _agents_url(project["id"])
    tag = _tag(client, "x")
    unknown = str(uuid.uuid4())
    base = {"name": "A", "prompt": "p"}
    assert client.post(url, json={**base, "tag_ids": [unknown]}).status_code == 422
    assert client.post(url, json={**base, "tag_ids": [tag["id"], tag["id"]]}).status_code == 422
    assert client.post(url, json={**base, "tag_ids": [str(uuid.uuid4()) for _ in range(21)]}).status_code == 422
    agent = make_agent(client, project["id"], name="B")
    target = f"{url}/{agent['id']}"
    assert client.patch(target, json={"tag_ids": [unknown]}).status_code == 422
    assert client.patch(target, json={"tag_ids": [tag["id"], tag["id"]]}).status_code == 422
    assert client.patch(target, json={"tag_ids": [str(uuid.uuid4()) for _ in range(21)]}).status_code == 422
    assert client.patch(target, json={"tag_ids": None}).status_code == 422
    assert client.get(target).json()["tags"] == []


def test_twenty_tag_ids_are_accepted(client: TestClient) -> None:
    project = make_project(client)
    ids = [_tag(client, f"t{i:02d}")["id"] for i in range(20)]
    response = client.post(_agents_url(project["id"]), json={"name": "A", "prompt": "p", "tag_ids": ids})
    assert response.status_code == 201, response.text
    assert len(response.json()["tags"]) == 20


def test_patch_tag_ids_omit_preserves_replace_and_clear_without_version_bump(client: TestClient) -> None:
    project = make_project(client)
    url = _agents_url(project["id"])
    one, two = _tag(client, "one"), _tag(client, "two")
    agent = client.post(url, json={"name": "A", "prompt": "p", "tag_ids": [one["id"]]}).json()
    target = f"{url}/{agent['id']}"

    renamed = client.patch(target, json={"description": "d"}).json()
    assert [t["id"] for t in renamed["tags"]] == [one["id"]]

    replaced = client.patch(target, json={"tag_ids": [two["id"]]}).json()
    assert [t["id"] for t in replaced["tags"]] == [two["id"]]
    assert replaced["version"] == agent["version"]

    cleared = client.patch(target, json={"tag_ids": []}).json()
    assert cleared["tags"] == []
    assert cleared["version"] == agent["version"]
    assert client.get(target).json()["tags"] == []

    both = client.patch(target, json={"tag_ids": [one["id"]], "prompt": "new"}).json()
    assert [t["id"] for t in both["tags"]] == [one["id"]]
    assert both["version"] == agent["version"] + 1


def test_promoting_a_local_agent_keeps_its_tags(client: TestClient) -> None:
    project = make_project(client)
    url = _agents_url(project["id"])
    tag = _tag(client, "keep")
    agent = client.post(url, json={"name": "A", "prompt": "p", "tag_ids": [tag["id"]]}).json()
    promoted = client.patch(f"{url}/{agent['id']}", json={"is_global": True}).json()
    assert promoted["is_global"] is True
    assert [t["id"] for t in promoted["tags"]] == [tag["id"]]
    other = make_project(client, name="Other")
    listed = {a["id"]: a for a in client.get(_agents_url(other["id"])).json()}
    assert [t["id"] for t in listed[agent["id"]]["tags"]] == [tag["id"]]


def test_list_agents_filters_by_scope_query_and_tags(client: TestClient) -> None:
    project = make_project(client)
    url = _agents_url(project["id"])
    fast = make_model(client, title="Sonnet Rápido", identifier="claude-sonnet-5-5")
    t_backend = _tag(client, "backend")
    t_review = _tag(client, "revisão")
    t_sec = _tag(client, "segurança")

    def create(name: str, **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name, "prompt": "segredo-prompt", "command": "cmd-xyz", **overrides}
        res = client.post(url, json=payload)
        assert res.status_code == 201, res.text
        return res.json()

    create("Local AB", description="Revisão de API", model_id=fast["id"], skills=["fastapi"], tag_ids=[t_backend["id"], t_review["id"]])
    create("Local B", description="Código", skills=["pytest"], tag_ids=[t_review["id"]])
    create("Global AB", is_global=True, description="Global backend", tag_ids=[t_backend["id"], t_review["id"]])
    create("Global Untag", is_global=True, description="Sem tag", tag_ids=[])
    create("Local Untag", description="Livre", tag_ids=[])

    # Without params, keeps the full list (including the seeded stage defaults).
    all_names = [a["name"] for a in client.get(url).json()]
    assert {"Local AB", "Local B", "Global AB", "Global Untag", "Local Untag"}.issubset(all_names)
    assert "Arquiteto técnico" in all_names

    # Scope filtering
    assert {a["name"] for a in client.get(url, params={"scope": "global"}).json()} == {"Global AB", "Global Untag"}
    assert "Global AB" not in {a["name"] for a in client.get(url, params={"scope": "project"}).json()}
    assert "Local AB" in {a["name"] for a in client.get(url, params={"scope": "project"}).json()}

    # Text search (case- and accent-insensitive) across name, description, model label and skills
    assert [a["name"] for a in client.get(url, params={"q": "REVISAO"}).json()] == ["Local AB"]
    assert [a["name"] for a in client.get(url, params={"q": "rapido"}).json()] == ["Local AB"]
    assert client.get(url, params={"q": "claude-sonnet"}).json() == []
    default_model_names = {a["name"] for a in client.get(url, params={"q": "padrao"}).json()}
    assert {"Local B", "Global AB", "Global Untag", "Local Untag"}.issubset(default_model_names)
    assert "Local AB" not in default_model_names
    assert [a["name"] for a in client.get(url, params={"q": "fastapi"}).json()] == ["Local AB"]
    # Blank q returns the full list
    assert len(client.get(url, params={"q": "   "}).json()) == len(all_names)
    # Does NOT search tag names, prompt or command
    assert client.get(url, params={"q": "segurança"}).json() == []
    assert [a["name"] for a in client.get(url, params={"q": "backend"}).json()] == ["Global AB"]  # matches description, not tag
    assert client.get(url, params={"q": "segredo-prompt"}).json() == []
    assert client.get(url, params={"q": "cmd-xyz"}).json() == []
    # Does NOT match across field boundaries ("Local AB" + "Revisão de API")
    assert client.get(url, params={"q": "ABRevisao"}).json() == []

    # Tags: default mode is AND
    assert [a["name"] for a in client.get(url, params={"tag_ids": [t_backend["id"], t_review["id"]]}).json()] == [
        "Global AB",
        "Local AB",
    ]
    # Duplicate tag_ids in AND mode are deduplicated
    assert [a["name"] for a in client.get(url, params={"tag_ids": [t_backend["id"], t_backend["id"]]}).json()] == [
        "Global AB",
        "Local AB",
    ]
    # Tag mode OR
    assert [
        a["name"]
        for a in client.get(url, params={"tag_ids": [t_backend["id"], t_review["id"]], "tag_mode": "or"}).json()
    ] == ["Global AB", "Local AB", "Local B"]
    # Unused tag returns []
    assert client.get(url, params={"tag_ids": [t_sec["id"]]}).json() == []
    # Unknown valid UUID returns []
    assert client.get(url, params={"tag_ids": [str(uuid.uuid4())]}).json() == []

    # Untagged filter
    untagged_names = {a["name"] for a in client.get(url, params={"untagged": "true"}).json()}
    assert {"Global Untag", "Local Untag"}.issubset(untagged_names)
    assert untagged_names.isdisjoint({"Local AB", "Local B", "Global AB"})

    # Combined AND: scope + q + tags
    assert [
        a["name"]
        for a in client.get(
            url,
            params={"scope": "project", "q": "api", "tag_ids": [t_backend["id"], t_review["id"]], "tag_mode": "and"},
        ).json()
    ] == ["Local AB"]
    assert [
        a["name"] for a in client.get(url, params={"scope": "global", "untagged": "true"}).json()
    ] == ["Global Untag"]
    assert (
        client.get(
            url,
            params={"scope": "global", "q": "revisao", "tag_ids": [t_backend["id"]]},
        ).json()
        == []
    )


def test_list_agents_rejects_untagged_with_tag_ids_and_invalid_params(client: TestClient) -> None:
    project = make_project(client)
    url = _agents_url(project["id"])
    tag = _tag(client, "backend")

    conflict = client.get(url, params={"untagged": "true", "tag_ids": [tag["id"]]})
    assert conflict.status_code == 422
    assert conflict.json()["code"] == "validation_error"

    assert client.get(url, params={"scope": "invalid"}).status_code == 422
    assert client.get(url, params={"tag_mode": "xor"}).status_code == 422
    assert client.get(url, params={"tag_ids": ["not-a-uuid"]}).status_code == 422


# ---------- ações desligadas (epic 94ba4cc2, D1/D3) ----------


def test_declined_actions_are_normalized_silently(client: TestClient) -> None:
    project = make_project(client)
    url = _actions_url(project)
    created = client.post(
        url,
        json={
            "name": "Decl",
            "prompt": "Go",
            "actions": ["get_card"],
            "declined_actions": ["list_projects", "list_projects", "get_card", "nope", "delete_card"],
        },
    )
    assert created.status_code == 201
    assert created.json()["declined_actions"] == ["list_projects"]
    base = f"{url}/{created.json()['id']}"
    # A new selection that now holds a declined action drops it from the declined list.
    patched = client.patch(base, json={"actions": ["get_card", "list_projects"]}).json()
    assert patched["declined_actions"] == []
    # A declined list sent alone is cleaned against the stored actions.
    only = client.patch(base, json={"declined_actions": ["get_card", "get_project", "bogus"]}).json()
    assert only["declined_actions"] == ["get_project"]


def test_new_agent_has_no_declined_actions(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(_actions_url(project), json={"name": "Blank2", "prompt": "Go"}).json()
    assert created["declined_actions"] == []


def test_reordering_or_declining_does_not_bump_version_but_swapping_does(client: TestClient) -> None:
    project = make_project(client)
    base = f"{_actions_url(project)}/"
    agent = make_agent(client, project["id"], name="SetCmp")
    base += agent["id"]
    first = client.patch(base, json={"actions": ["get_card", "list_projects"]}).json()
    reordered = client.patch(base, json={"actions": ["list_projects", "get_card"]}).json()
    assert reordered["version"] == first["version"]
    declined = client.patch(base, json={"declined_actions": ["get_project"]}).json()
    assert (declined["declined_actions"], declined["version"]) == (["get_project"], first["version"])
    swapped = client.patch(base, json={"actions": ["get_card", "get_project"]}).json()
    assert swapped["version"] == first["version"] + 1
    assert swapped["declined_actions"] == []


def test_execution_field_changed_compares_actions_as_a_set() -> None:
    # The schema validator already sorts `actions`, so this exercises the service comparison directly.
    from app.services.agents import _execution_field_changed

    agent = Agent(actions=["get_card", "list_projects"])
    assert not _execution_field_changed(agent, "actions", ["list_projects", "get_card"])
    assert _execution_field_changed(agent, "actions", ["get_card", "get_project"])
