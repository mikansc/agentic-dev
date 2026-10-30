from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import default_board, make_project, put_inline_pipeline


def _create(client: TestClient) -> tuple[str, dict[str, Any]]:
    project = make_project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/deliveries", json={"title": "Auth", "objective": "Login with GitHub"}
    )
    assert response.status_code == 201, response.text
    return project["id"], response.json()


def _complete_phase(client: TestClient, base: str, phase: str, content: str) -> dict[str, Any]:
    assert client.put(f"{base}/stages/{phase}", json={"content": content}).status_code == 200
    assert client.post(f"{base}/stages/{phase}/approve").status_code == 200
    response = client.post(f"{base}/advance")
    assert response.status_code == 200, response.text
    return response.json()


def test_new_delivery_starts_in_discovery(client: TestClient) -> None:
    _, delivery = _create(client)
    assert delivery["phase"] == "discovery"
    assert [s["phase"] for s in delivery["stages"]] == ["discovery"]
    assert delivery["stages"][0]["status"] == "draft"


def test_cannot_advance_without_approval(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    response = client.post(f"{base}/advance")
    assert response.status_code == 409
    # Empty artifact cannot be approved either.
    assert client.post(f"{base}/stages/discovery/approve").status_code == 409


def test_editing_approved_adr_reopens_draft(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    _complete_phase(client, base, "discovery", "Scope")
    _complete_phase(client, base, "technical_studies", "Studies")

    client.put(f"{base}/stages/technical_decisions", json={"content": "ADR-1: use OAuth"})
    client.post(f"{base}/stages/technical_decisions/approve")
    edited = client.put(f"{base}/stages/technical_decisions", json={"content": "ADR-1: use OAuth device flow"}).json()
    assert edited["status"] == "draft"
    assert client.post(f"{base}/advance").status_code == 409


def test_only_current_phase_is_editable(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    assert client.put(f"{base}/stages/technical_studies", json={"content": "x"}).status_code == 409


def test_full_refinement_generates_backlog_cards(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    _complete_phase(client, base, "discovery", "Requirements")
    _complete_phase(client, base, "technical_studies", "Studies")
    _complete_phase(client, base, "technical_decisions", "ADR-001")
    tasks_md = "- [ ] Create user model\n  with email field\n- [ ] Add login endpoint\n- [ ] Write tests\n"
    result = _complete_phase(client, base, "task_breakdown", tasks_md)

    assert result["phase"] == "execution"
    assert [s["phase"] for s in result["stages"]] == [
        "discovery",
        "technical_studies",
        "technical_decisions",
        "task_breakdown",
    ]
    cards = result["cards"]
    assert [c["title"] for c in sorted(cards, key=lambda c: c["position"])] == [
        "Create user model",
        "Add login endpoint",
        "Write tests",
    ]
    assert all(c["column"] == "backlog" and c["status"] == "idle" for c in cards)
    assert next(c for c in cards if c["title"] == "Create user model")["description"] == "with email field"

    board = client.get(f"/api/v1/projects/{project_id}/board").json()
    assert len(board) == 3
    assert client.post(f"{base}/advance").status_code == 409


def test_execution_preview_and_board_of_the_advance(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    assert client.get(f"{base}/execution-preview").status_code == 409
    for phase in ("discovery", "technical_studies", "technical_decisions"):
        _complete_phase(client, base, phase, "text")
    client.put(f"{base}/stages/task_breakdown", json={"content": "- [ ] One\n- [ ] Two\n- [ ] Three\n"})
    # Not approved yet.
    assert client.get(f"{base}/execution-preview").status_code == 409
    assert client.post(f"{base}/stages/task_breakdown/approve").status_code == 200
    client.post(f"/api/v1/projects/{project_id}/cards", json={"title": "Standalone"})  # takes number 1

    board = default_board(client, project_id)
    preview = client.get(f"{base}/execution-preview").json()
    assert preview == {"board": {"id": board["id"], "prefix": board["prefix"], "name": board["name"]}, "card_count": 3}
    advanced = client.post(f"{base}/advance").json()
    assert advanced["execution_board"] == preview["board"]
    keys = sorted((c["number"], c["board_id"]) for c in advanced["cards"])
    assert keys == [(2, board["id"]), (3, board["id"]), (4, board["id"])]
    # Other phases' advances carry no board.
    assert _create(client)[1].get("execution_board") is None


def test_task_breakdown_requires_tasks(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    for phase in ("discovery", "technical_studies", "technical_decisions"):
        _complete_phase(client, base, phase, "text")
    client.put(f"{base}/stages/task_breakdown", json={"content": "just prose, no list"})
    assert client.post(f"{base}/stages/task_breakdown/approve").status_code == 409


def test_list_deliveries_and_project_scoping(client: TestClient) -> None:
    project_id, delivery = _create(client)
    other = make_project(client, name="Other")
    assert [d["id"] for d in client.get(f"/api/v1/projects/{project_id}/deliveries").json()] == [delivery["id"]]
    assert client.get(f"/api/v1/projects/{other['id']}/deliveries/{delivery['id']}").status_code == 404


def test_run_stage_without_agents_or_runner(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"
    response = client.post(f"{base}/stages/discovery/run")
    assert response.status_code == 409
    put_inline_pipeline(client, project_id, phases={"discovery": [{"name": "Analyst"}]})
    response = client.post(f"{base}/stages/discovery/run")
    assert response.status_code == 409
    assert response.json()["code"] == "runner_offline"
