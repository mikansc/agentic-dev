from fastapi.testclient import TestClient

from typing import Any

import pytest

from tests.conftest import AGENT, default_board, make_agent, make_project


def test_create_project_does_not_expose_a_project_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/projects",
        json={"name": "Demo", "repositories": [{"repo_url": "https://github.com/acme/demo"}]},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    for removed in (
        "runner_token", "runner_token_prefix", "runner_online", "runners", "max_parallel",
        "repo_url", "default_branch", "worktree_setup_command", "adr_dir",
    ):
        assert removed not in body


def test_rejects_non_github_repo(client: TestClient) -> None:
    response = client.post(
        "/api/v1/projects",
        json={"name": "x", "repositories": [{"repo_url": "https://gitlab.com/a/b"}]},
    )
    assert response.status_code == 422


def test_accepts_ssh_github_url(client: TestClient) -> None:
    project = make_project(client, repo_url="git@github.com:acme/demo.git")
    assert project["repositories"][0]["repo_url"] == "https://github.com/acme/demo"
    assert project["repositories"][0]["repo_slug"] == "acme/demo"


def test_list_get_and_update_project(client: TestClient) -> None:
    project = make_project(client)
    listed = client.get("/api/v1/projects").json()
    assert [p["id"] for p in listed] == [project["id"]]
    assert "runner_token" not in listed[0]

    response = client.patch(f"/api/v1/projects/{project['id']}", json={"name": "Renamed"})
    assert response.status_code == 200
    fetched = client.get(f"/api/v1/projects/{project['id']}").json()
    assert fetched["name"] == "Renamed"
    assert fetched["repositories"][0]["default_branch"] == "main"
    # The repository fields moved to the link: PATCH /projects no longer accepts them.
    refused = client.patch(f"/api/v1/projects/{project['id']}", json={"default_branch": "develop"})
    assert refused.status_code == 422


def test_update_trims_project_name(client: TestClient) -> None:
    project = make_project(client)
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"name": "  Novo nome  "})
    assert response.status_code == 200
    assert response.json()["name"] == "Novo nome"


@pytest.mark.parametrize("name", ["   ", None, "x" * 201])
def test_update_rejects_invalid_name(client: TestClient, name: str | None) -> None:
    project = make_project(client)
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"name": name})
    assert response.status_code == 422
    assert client.get(f"/api/v1/projects/{project['id']}").json()["name"] == "Demo"


@pytest.mark.parametrize("description", ["", "   "])
def test_update_stores_blank_description_as_null(client: TestClient, description: str) -> None:
    project = make_project(client, description="Old")
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"description": description})
    assert response.status_code == 200
    assert response.json()["description"] is None


def test_update_keeps_multiline_description(client: TestClient) -> None:
    project = make_project(client)
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"description": "linha 1\nlinha 2"})
    assert response.json()["description"] == "linha 1\nlinha 2"


def test_updating_name_and_description_keeps_repositories(client: TestClient) -> None:
    project = make_project(client, repo_url="git@github.com:acme/demo.git", default_branch="develop")
    updated = client.patch(f"/api/v1/projects/{project['id']}", json={"name": "A", "description": "B"}).json()
    for key in ("id", "repo_url", "repo_slug", "default_branch"):
        assert updated["repositories"][0][key] == project["repositories"][0][key]


def test_create_normalizes_name_and_description(client: TestClient) -> None:
    blank_name = client.post(
        "/api/v1/projects",
        json={"name": "   ", "repositories": [{"repo_url": "https://github.com/a/b"}]},
    )
    assert blank_name.status_code == 422
    assert make_project(client, name=" Demo ", description="  ")["description"] is None
    assert make_project(client, name=" Demo ")["name"] == "Demo"


def test_get_unknown_project_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/projects/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_project_token_rotation_route_is_gone(client: TestClient) -> None:
    project = make_project(client)
    assert client.post(f"/api/v1/projects/{project['id']}/runner-token").status_code == 404


def test_default_pipeline_has_the_project_level_scopes(client: TestClient) -> None:
    project = make_project(client)
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    # Column agents live on each board (feature 026); the phase pipelines are gone (feature 029).
    assert set(pipeline) == {"discover", "technical", "card_generation"}
    # Each stage starts with its default agent (feature 030).
    assert {scope: [s["agent"]["name"] for s in steps] for scope, steps in pipeline.items()} == {
        "discover": ["Discover"],
        "technical": ["Arquiteto técnico"],
        "card_generation": ["Gerador de cards"],
    }
    assert all("chain_previous" not in steps[0] for steps in pipeline.values())
    board = default_board(client, project["id"])
    columns = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()["columns"]
    assert list(columns) == ["backlog", "todo", "doing", "review", "staging", "production"]
    assert all(steps == [] for steps in columns.values())


def test_new_project_has_the_default_epic_agents(client: TestClient) -> None:
    project = make_project(client)
    agents = {a["name"]: a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()}
    for name in ("Discover", "Arquiteto técnico", "Gerador de cards"):
        agent = agents[name]
        assert (agent["can_write"], agent["command"]) == (False, None)
        assert agent["description"] and agent["prompt"]
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    linked = {scope: steps[0]["agent_id"] for scope, steps in pipeline.items()}
    assert linked == {
        "discover": agents["Discover"]["id"],
        "technical": agents["Arquiteto técnico"]["id"],
        "card_generation": agents["Gerador de cards"]["id"],
    }


def test_project_pipeline_no_longer_takes_columns(client: TestClient) -> None:
    project = make_project(client)
    body: dict[str, Any] = {"columns": {"doing": {"steps": []}}}
    assert client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body).status_code == 422
    url = f"/api/v1/projects/{project['id']}/columns/review/auto-advance"
    assert client.put(url, json={"auto_advance": True}).status_code in (404, 405)


def _names(steps: list[dict[str, Any]]) -> list[str]:
    return [step["agent"]["name"] for step in steps]


def test_pipeline_order_is_persisted(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/pipeline"
    board_url = f"/api/v1/boards/{default_board(client, project['id'])['id']}/pipeline"
    dev = make_agent(client, project["id"], can_write=True)
    tester = make_agent(client, project["id"], name="Test Writer")
    analyst = make_agent(client, project["id"], name="Analyst", prompt="Gather requirements", skills=[])
    response = client.put(url, json={"card_generation": [{"agent_id": analyst["id"]}]})
    assert response.status_code == 200, response.text
    body = {"columns": {"doing": [{"agent_id": tester["id"]}, {"agent_id": dev["id"]}]}}
    assert client.put(board_url, json=body).status_code == 200

    columns = client.get(board_url).json()["columns"]
    assert _names(columns["doing"]) == ["Test Writer", "Backend Senior Developer"]
    assert columns["doing"][1]["agent"] == {
        "name": "Backend Senior Developer",
        "model": None,
        "skills": ["git"],
        "actions": [],
        "can_write": True,
        "is_global": False,
        "context_manifest": {
            "schema_version": 1,
            "read": {
                "card": True,
                "epic": True,
                "scope": False,
                "source": "all_producers",
                "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                "extras": [],
            },
            "produce": None,
        },
    }
    assert _names(client.get(url).json()["card_generation"]) == ["Analyst"]
    # Partial update leaves other entries untouched.
    assert columns["review"] == []

    # Reorder, sending back what was read (the embedded agent is ignored).
    assert client.put(board_url, json={"columns": {"doing": columns["doing"][::-1]}}).status_code == 200
    assert _names(client.get(board_url).json()["columns"]["doing"]) == ["Backend Senior Developer", "Test Writer"]
    assert _names(client.get(url).json()["card_generation"]) == ["Analyst"]


def test_project_level_pipelines_take_a_single_agent(client: TestClient) -> None:
    project = make_project(client)
    reviewer = make_agent(client, project["id"], name="Reviewer")
    url = f"/api/v1/projects/{project['id']}/pipeline"
    steps = [{"agent_id": reviewer["id"]}, {"agent_id": reviewer["id"]}]
    for scope in ("technical", "card_generation"):
        response = client.put(url, json={scope: steps})
        assert response.status_code == 422 and response.json()["code"] == "discover_too_many_steps", scope
    # Legacy chain_previous is rejected by extra="forbid".
    rejected = client.put(url, json={"card_generation": [{"agent_id": reviewer["id"], "chain_previous": True}]})
    assert rejected.status_code == 422


def test_technical_agent_reads_only_like_the_discover_one(client: TestClient) -> None:
    project = make_project(client)
    writer = make_agent(client, project["id"], name="Writer", can_write=True)
    url = f"/api/v1/projects/{project['id']}/pipeline"
    refused = client.put(url, json={"technical": [{"agent_id": writer["id"]}]})
    assert refused.status_code == 422 and refused.json()["code"] == "discover_agent_can_write"
    # The card generation agent is not a chat: any agent fits.
    assert client.put(url, json={"card_generation": [{"agent_id": writer["id"]}]}).status_code == 200


def test_pipeline_rejects_agents_of_other_projects(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Other")
    foreign = make_agent(client, other["id"])
    own = make_agent(client, project["id"])
    board_url = f"/api/v1/boards/{default_board(client, project['id'])['id']}/pipeline"
    body = {"columns": {"doing": [{"agent_id": own["id"]}, {"agent_id": foreign["id"]}]}}
    response = client.put(board_url, json=body)
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"loc": ["columns", "doing", 1, "agent_id"], "msg": "Agent not found in project"}
    ]
    unknown = {"technical": [{"agent_id": "00000000-0000-0000-0000-000000000000"}]}
    assert client.put(f"/api/v1/projects/{project['id']}/pipeline", json=unknown).status_code == 422
    # Nothing was saved.
    assert client.get(board_url).json()["columns"]["doing"] == []


def test_pipeline_step_rejects_legacy_chain_previous(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    board_url = f"/api/v1/boards/{default_board(client, project['id'])['id']}/pipeline"
    bad_column = {"columns": {"doing": [{"agent_id": agent["id"], "chain_previous": True}]}}
    assert client.put(board_url, json=bad_column).status_code == 422


def test_toggle_auto_advance_endpoint(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    url = f"/api/v1/boards/{board['id']}/columns/review/auto-advance"

    def review(response: Any) -> bool:
        return bool(next(c for c in response.json()["columns"] if c["key"] == "review")["auto_advance"])

    assert review(client.put(url, json={"auto_advance": True})) is True
    assert review(client.put(url, json={"auto_advance": False})) is False
    bad = client.put(f"/api/v1/boards/{board['id']}/columns/nope/auto-advance", json={"auto_advance": True})
    assert bad.status_code == 422


def test_pipeline_rejects_unknown_step_fields(client: TestClient) -> None:
    project = make_project(client)
    board_url = f"/api/v1/boards/{default_board(client, project['id'])['id']}/pipeline"
    body = {"columns": {"doing": [{"agent_id": "00000000-0000-0000-0000-000000000000", "bogus": 1}]}}
    assert client.put(board_url, json=body).status_code == 422


def test_create_project_seeds_the_discover_agent(client: TestClient) -> None:
    import uuid

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import PipelineScope, PipelineStep
    from tests.conftest import run_db

    project = make_project(client)
    agents = [a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Discover"]
    assert [(a["name"], a["can_write"], a["command"], a["skills"]) for a in agents] == [("Discover", False, None, [])]
    assert "## Critérios de aceite" in agents[0]["prompt"]

    async def steps(session: AsyncSession) -> list[tuple[str, str, int, uuid.UUID]]:
        rows = await session.scalars(
            select(PipelineStep).where(
                PipelineStep.project_id == uuid.UUID(project["id"]), PipelineStep.scope == PipelineScope.DISCOVER
            )
        )
        return [(s.scope.value, s.target, s.position, s.agent_id) for s in rows]

    assert run_db(steps) == [("discover", "discover", 0, uuid.UUID(agents[0]["id"]))]


# ---------- discover pipeline (feature 019, US5) ----------


def _discover_pipeline(client: TestClient, project_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project_id}/pipeline")
    assert response.status_code == 200
    steps: list[dict[str, Any]] = response.json()["discover"]
    return steps


def test_pipeline_returns_the_discover_step(client: TestClient) -> None:
    project = make_project(client)
    steps = _discover_pipeline(client, project["id"])
    assert len(steps) == 1 and steps[0]["agent"]["name"] == "Discover"
    assert "chain_previous" not in steps[0]


def test_pipeline_put_replaces_or_removes_the_discover_step(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/pipeline"
    seeded = _discover_pipeline(client, project["id"])[0]["agent_id"]
    other = make_agent(client, project["id"], name="Grill", skills=[])

    replaced = client.put(url, json={"discover": [{"agent_id": other["id"]}]})
    assert replaced.status_code == 200, replaced.text
    assert [s["agent_id"] for s in replaced.json()["discover"]] == [other["id"]]

    # Omitted: nothing changes.
    assert client.put(url, json={}).json()["discover"][0]["agent_id"] == other["id"]

    removed = client.put(url, json={"discover": []})
    assert removed.status_code == 200 and removed.json()["discover"] == []
    assert client.put(url, json={"discover": [{"agent_id": seeded}]}).json()["discover"][0]["agent_id"] == seeded


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"can_write": True}, "discover_agent_can_write"),
        ({"command": "/grill"}, "discover_agent_custom_command"),
    ],
)
def test_pipeline_rejects_incompatible_discover_agents(client: TestClient, fields: dict[str, Any], code: str) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Writer", skills=[], **fields)
    response = client.put(f"/api/v1/projects/{project['id']}/pipeline", json={"discover": [{"agent_id": agent["id"]}]})
    assert response.status_code == 422, response.text
    assert response.json()["code"] == code
    assert _discover_pipeline(client, project["id"])[0]["agent"]["name"] == "Discover"


def test_pipeline_rejects_two_discover_steps(client: TestClient) -> None:
    project = make_project(client)
    seeded = _discover_pipeline(client, project["id"])[0]["agent_id"]
    other = make_agent(client, project["id"], name="Grill", skills=[])
    body = {"discover": [{"agent_id": seeded}, {"agent_id": other["id"]}]}
    response = client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body)
    assert response.status_code == 422 and response.json()["code"] == "discover_too_many_steps"


def test_pipeline_rejects_unknown_discover_agent(client: TestClient) -> None:
    project = make_project(client)
    body = {"discover": [{"agent_id": "00000000-0000-0000-0000-000000000000"}]}
    response = client.put(f"/api/v1/projects/{project['id']}/pipeline", json=body)
    assert response.status_code == 422


def test_agent_used_by_discover_cannot_be_deleted(client: TestClient) -> None:
    project = make_project(client)
    seeded = _discover_pipeline(client, project["id"])[0]["agent_id"]
    response = client.delete(f"/api/v1/projects/{project['id']}/agents/{seeded}")
    assert response.status_code == 409
    assert [(u["scope"], u["target"]) for u in response.json()["usages"]] == [("discover", "discover")]


# ---------- slots and worktree setup (feature 028, US2) ----------


def test_project_exposes_setup_command_without_max_parallel(client: TestClient) -> None:
    project = make_project(client)
    assert "max_parallel" not in project
    assert project["repositories"][0]["worktree_setup_command"] is None
    fetched = client.get(f"/api/v1/projects/{project['id']}").json()
    assert "max_parallel" not in fetched
    assert fetched["repositories"][0]["worktree_setup_command"] is None


def test_update_rejects_max_parallel(client: TestClient) -> None:
    project = make_project(client)
    response = client.patch(f"/api/v1/projects/{project['id']}", json={"max_parallel": 2})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "max_parallel"]


def test_update_sets_and_clears_setup_command(client: TestClient) -> None:
    project = make_project(client)
    repository = project["repositories"][0]
    url = f"/api/v1/projects/{project['id']}/repositories/{repository['id']}"
    assert client.patch(url, json={"worktree_setup_command": "uv sync && npm ci"}).json()[
        "worktree_setup_command"
    ] == "uv sync && npm ci"
    assert client.patch(url, json={"default_branch": "develop"}).json()["worktree_setup_command"] == "uv sync && npm ci"
    assert client.patch(url, json={"worktree_setup_command": "   "}).json()["worktree_setup_command"] is None
    client.patch(url, json={"worktree_setup_command": "make"})
    assert client.patch(url, json={"worktree_setup_command": None}).json()["worktree_setup_command"] is None


def test_update_rejects_setup_command_over_2000_chars(client: TestClient) -> None:
    project = make_project(client)
    repository = project["repositories"][0]
    url = f"/api/v1/projects/{project['id']}/repositories/{repository['id']}"
    assert client.patch(url, json={"worktree_setup_command": "x" * 2000}).status_code == 200
    assert client.patch(url, json={"worktree_setup_command": "x" * 2001}).status_code == 422


def test_adr_dir_defaults_and_is_editable(client: TestClient) -> None:
    """Feature 029: the directory of the epics' ADRs in the repository."""
    project = make_project(client)
    assert project["repositories"][0]["adr_dir"] == "docs/adr"
    repository = project["repositories"][0]
    url = f"/api/v1/projects/{project['id']}/repositories/{repository['id']}"
    response = client.patch(url, json={"adr_dir": "/architecture/decisions/"})
    assert response.status_code == 200, response.text
    assert response.json()["adr_dir"] == "architecture/decisions"


@pytest.mark.parametrize("value", [None, "", "../outside", "docs/../../x", "~/adr", "docs//adr"])
def test_adr_dir_must_be_a_relative_directory(client: TestClient, value: str | None) -> None:
    project = make_project(client)
    repository = project["repositories"][0]
    url = f"/api/v1/projects/{project['id']}/repositories/{repository['id']}"
    response = client.patch(url, json={"adr_dir": value})
    assert response.status_code == 422


def test_project_pipeline_accepts_global_agents(client: TestClient) -> None:
    proj_a = make_project(client, name="A")
    proj_b = make_project(client, name="B")
    global_chat = make_agent(client, proj_a["id"], name="Global Chat", can_write=False, command=None, is_global=True)
    global_writer = make_agent(client, proj_a["id"], name="Global Writer", can_write=True, is_global=True)
    global_cmd = make_agent(client, proj_a["id"], name="Global Cmd", can_write=False, command="custom", is_global=True)
    foreign_local = make_agent(client, proj_a["id"], name="Foreign Local", is_global=False)

    url = f"/api/v1/projects/{proj_b['id']}/pipeline"
    saved = client.put(
        url,
        json={
            "discover": [{"agent_id": global_chat["id"]}],
            "technical": [{"agent_id": global_chat["id"]}],
            "card_generation": [{"agent_id": global_writer["id"]}],
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["discover"][0]["agent_id"] == global_chat["id"]
    assert body["discover"][0]["agent"]["is_global"] is True
    assert body["technical"][0]["agent_id"] == global_chat["id"]
    assert body["technical"][0]["agent"]["is_global"] is True
    assert body["card_generation"][0]["agent_id"] == global_writer["id"]
    assert body["card_generation"][0]["agent"]["is_global"] is True

    bad_write = client.put(url, json={"discover": [{"agent_id": global_writer["id"]}]})
    assert bad_write.status_code == 422 and bad_write.json()["code"] == "discover_agent_can_write"

    bad_cmd = client.put(url, json={"technical": [{"agent_id": global_cmd["id"]}]})
    assert bad_cmd.status_code == 422 and bad_cmd.json()["code"] == "discover_agent_custom_command"

    foreign = client.put(url, json={"card_generation": [{"agent_id": foreign_local["id"]}]})
    assert foreign.status_code == 422
    assert foreign.json()["errors"] == [
        {"loc": ["card_generation", 0, "agent_id"], "msg": "Agent not found in project"}
    ]


def test_public_project_create_contract_lists_repositories(client: TestClient) -> None:
    """D2: ProjectCreate requires repositories and ProjectRead exposes only the list (no legacy mirrors)."""
    from app.schemas.project import ProjectCreate, ProjectRead, ProjectRepositoryCreate

    assert set(ProjectCreate.model_fields) == {"name", "repositories", "description", "write_adrs"}
    assert set(ProjectCreate.model_json_schema()["required"]) == {"name", "repositories"}
    assert set(ProjectRepositoryCreate.model_fields) == {
        "repo_url", "alias", "default_branch", "worktree_setup_command", "adr_dir"
    }

    missing = client.post("/api/v1/projects", json={"name": "Demo"})
    assert missing.status_code == 422
    empty = client.post("/api/v1/projects", json={"name": "Demo", "repositories": []})
    assert empty.status_code == 422
    legacy = client.post("/api/v1/projects", json={"name": "Demo", "repo_url": "https://github.com/acme/demo"})
    assert legacy.status_code == 422

    created = client.post(
        "/api/v1/projects",
        json={"name": "Demo", "repositories": [{"repo_url": "https://github.com/acme/demo"}]},
    )
    assert created.status_code == 201, created.text
    assert set(created.json()) == set(ProjectRead.model_fields)
    assert created.json()["repositories"][0]["repo_url"] == "https://github.com/acme/demo"

    # The instantiation-only fields are not accepted by the public endpoint.
    refused = client.post(
        "/api/v1/projects",
        json={
            "name": "Demo",
            "repositories": [{"repo_url": "https://github.com/acme/demo"}],
            "template_name": "em branco",
        },
    )
    assert refused.status_code == 422
