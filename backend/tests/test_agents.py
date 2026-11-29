from fastapi.testclient import TestClient

from tests.conftest import default_board, make_agent, make_project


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
    project_level = {"board_id": None, "board_prefix": None, "board_name": None}
    expected = [
        {"scope": "card_generation", "target": "card_generation", "target_name": "Geração de cards", "position": 0,
         **project_level},
        {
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
