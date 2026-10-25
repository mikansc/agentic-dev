"""Delivery phase configuration (contracts/rest-api.md, "Fases do projeto")."""

from fastapi.testclient import TestClient

from tests.conftest import make_project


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
