"""Delivery phase configuration (contracts/rest-api.md, "Fases do projeto")."""

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.conftest import make_agent, make_project, put_inline_pipeline


def test_new_project_reads_the_default_phases(client: TestClient) -> None:
    project = make_project(client)
    config = client.get(f"/api/v1/projects/{project['id']}/phases").json()
    assert config == {
        "version": 0,
        "editable": True,
        "active_deliveries": 0,
        "phases": [
            {"key": "discovery", "name": "Discovery", "position": 0, "fixed": False, "agent_count": 0},
            {"key": "technical_studies", "name": "Estudos Técnicos", "position": 1, "fixed": False, "agent_count": 0},
            {"key": "technical_decisions", "name": "Decisões Técnicas", "position": 2, "fixed": False, "agent_count": 0},
            {"key": "task_breakdown", "name": "Lista de Tarefas", "position": 3, "fixed": True, "agent_count": 0},
            {"key": "execution", "name": "Execução", "position": 4, "fixed": True, "agent_count": 0},
        ],
    }


def test_unknown_project_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/projects/00000000-0000-0000-0000-000000000000/phases").status_code == 404


# ---------- PUT /phases (US1) ----------

DEFAULTS = [
    {"key": "discovery", "name": "Discovery"},
    {"key": "technical_studies", "name": "Estudos Técnicos"},
    {"key": "technical_decisions", "name": "Decisões Técnicas"},
    {"key": "task_breakdown", "name": "Lista de Tarefas"},
    {"key": "execution", "name": "Execução"},
]


def _put(client: TestClient, project_id: str, phases: list[dict[str, Any]], version: int = 0) -> Response:
    return client.put(f"/api/v1/projects/{project_id}/phases", json={"version": version, "phases": phases})


def _pipeline_targets(client: TestClient, project_id: str) -> list[str]:
    return [p["key"] for p in client.get(f"/api/v1/projects/{project_id}/pipeline").json()["phases"]]


def test_add_rename_and_remove_in_one_save(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    agent = make_agent(client, pid, name="Architect")
    put_inline_pipeline(client, pid, phases={"technical_decisions": [{"name": "Architect"}], "discovery": [{"name": "Architect"}]})

    response = _put(
        client,
        pid,
        [
            {"key": "discovery", "name": "  Descoberta  "},
            {"name": "Revisão de Segurança"},
            {"key": "technical_studies", "name": "Estudos Técnicos"},
            {"key": "task_breakdown", "name": "Lista de Tarefas"},
            {"key": "execution", "name": "Desenvolvimento"},
        ],
    )
    assert response.status_code == 200, response.text
    config = response.json()
    assert config["version"] == 1
    phases = config["phases"]
    assert [(p["name"], p["position"], p["fixed"]) for p in phases] == [
        ("Descoberta", 0, False),
        ("Revisão de Segurança", 1, False),
        ("Estudos Técnicos", 2, False),
        ("Lista de Tarefas", 3, True),
        ("Desenvolvimento", 4, True),
    ]
    new_key = phases[1]["key"]
    assert re.fullmatch(r"p_[0-9a-f]{8}", new_key)
    # Renaming keeps the key, so the pipeline stays attached; removal drops the phase's pipeline only.
    assert phases[0]["key"] == "discovery" and phases[0]["agent_count"] == 1
    assert _pipeline_targets(client, pid) == ["discovery", new_key, "technical_studies", "task_breakdown"]
    assert client.get(f"/api/v1/projects/{pid}/agents/{agent['id']}").status_code == 200
    usages = client.get(f"/api/v1/projects/{pid}/agents/{agent['id']}").json()["usages"]
    assert [(u["target"], u["target_name"]) for u in usages] == [("discovery", "Descoberta")]
    assert client.get(f"/api/v1/projects/{pid}/phases").json() == config


@pytest.mark.parametrize(
    ("phases", "loc"),
    [
        ([{"key": "discovery", "name": "   "}, *DEFAULTS[3:]], ["body", "phases", 0, "name"]),
        ([{"key": "discovery", "name": "x" * 61}, *DEFAULTS[3:]], ["body", "phases", 0, "name"]),
        ([{"key": "discovery", "name": "Discovery"}, {"name": "DISCOVERY "}, *DEFAULTS[3:]], ["body", "phases", 1, "name"]),
        ([DEFAULTS[0], DEFAULTS[4]], ["body", "phases"]),  # no task_breakdown
        ([DEFAULTS[0], DEFAULTS[4], DEFAULTS[3]], ["body", "phases"]),  # execution not last
        ([DEFAULTS[0], DEFAULTS[3], {"name": "Depois"}, DEFAULTS[4]], ["body", "phases"]),  # new phase after the fixed ones
        ([DEFAULTS[1], DEFAULTS[0], *DEFAULTS[3:]], ["body", "phases"]),  # reordered existing phases
        ([{"key": "nope", "name": "Nope"}, *DEFAULTS[3:]], ["body", "phases", 0, "key"]),
        ([DEFAULTS[0], {"key": "discovery", "name": "Again"}, *DEFAULTS[3:]], ["body", "phases", 1, "key"]),
    ],
)
def test_invalid_phase_lists_are_rejected(client: TestClient, phases: list[dict[str, Any]], loc: list[Any]) -> None:
    project = make_project(client)
    response = _put(client, project["id"], phases)
    assert response.status_code == 422, response.text
    body = response.json()
    # Field rules come from request validation ("detail"), list rules from the service ("errors").
    assert loc in [e["loc"] for e in body.get("errors") or body["detail"]]
    assert client.get(f"/api/v1/projects/{project['id']}/phases").json()["version"] == 0


def test_more_than_twelve_phases_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    extra = [{"name": f"Fase {i}"} for i in range(11)]
    assert _put(client, project["id"], [*extra, *DEFAULTS[3:]]).status_code == 422
    assert _put(client, project["id"], [*extra[:10], *DEFAULTS[3:]]).status_code == 200


def test_only_the_fixed_phases_is_allowed(client: TestClient) -> None:
    project = make_project(client)
    response = _put(client, project["id"], DEFAULTS[3:])
    assert response.status_code == 200, response.text
    assert [p["key"] for p in response.json()["phases"]] == ["task_breakdown", "execution"]


def test_stale_version_is_refused(client: TestClient) -> None:
    project = make_project(client)
    assert _put(client, project["id"], DEFAULTS).status_code == 200
    stale = _put(client, project["id"], DEFAULTS, version=0)
    assert stale.status_code == 409
    assert stale.json()["code"] == "phases_changed" and stale.json()["version"] == 1
    assert _put(client, project["id"], DEFAULTS, version=1).json()["version"] == 2


def test_pipeline_rejects_unknown_phase_keys(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"])
    url = f"/api/v1/projects/{project['id']}/pipeline"
    for key in ("nope", "execution"):
        response = client.put(url, json={"phases": {key: [{"agent_id": agent["id"]}]}})
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "unknown_phase"


def test_new_delivery_follows_the_configured_phases(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    _put(
        client,
        pid,
        [{"name": "Revisão"}, {"key": "task_breakdown", "name": "Tarefas"}, {"key": "execution", "name": "Kanban"}],
    )
    review = client.get(f"/api/v1/projects/{pid}/phases").json()["phases"][0]["key"]
    delivery = client.post(f"/api/v1/projects/{pid}/deliveries", json={"title": "D"}).json()
    assert (delivery["phase"], delivery["phase_name"]) == (review, "Revisão")
    base = f"/api/v1/projects/{pid}/deliveries/{delivery['id']}"

    def complete(phase: str, content: str) -> dict[str, Any]:
        assert client.put(f"{base}/stages/{phase}", json={"content": content}).status_code == 200
        assert client.post(f"{base}/stages/{phase}/approve").status_code == 200
        response = client.post(f"{base}/advance")
        assert response.status_code == 200, response.text
        return response.json()

    assert complete(review, "Checked")["phase"] == "task_breakdown"
    done = complete("task_breakdown", "- [ ] First\n- [ ] Second\n")
    assert (done["phase"], done["phase_name"]) == ("execution", "Kanban")
    assert sorted(c["title"] for c in done["cards"]) == ["First", "Second"]
