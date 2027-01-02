import pytest
from fastapi.testclient import TestClient

from app.services.epic_requirements import detect_requirement_ids
from tests.conftest import make_epic, make_project, seed_decisions


@pytest.mark.parametrize(
    ("prd", "expected"),
    [
        ("", []),
        (None, []),
        ("Sem requisitos aqui", []),
        ("- RF-01 Login\n- RNF-02 Rápido\n- US-05 Como usuário", ["RF-01", "RNF-02", "US-05"]),
        ("RF-02, RF-01 e de novo RF-02", ["RF-02", "RF-01"]),
        # Not an ID: other prefixes, lower case, glued to letters or digits, no number.
        ("XRF-01 rf-01 RF-A RF- RFC-01 RF-01a", []),
        ("(RF-10) e [US-3]", ["RF-10", "US-3"]),
    ],
)
def test_detect_requirement_ids(prd: str | None, expected: list[str]) -> None:
    assert detect_requirement_ids(prd) == expected


def test_epic_read_exposes_requirement_ids_and_removed_decisions(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"], prd="# PRD\n- RF-01 a\n- US-02 b\n- RF-01 de novo")
    seed_decisions(epic["id"], ["D1", "D2", "D3"], removed=("D2",))

    read = client.get(f"/api/v1/projects/{project['id']}/epics/{epic['id']}").json()

    assert read["requirement_ids"] == ["RF-01", "US-02"]
    assert [d["key"] for d in read["decisions"]] == ["D1", "D3"]
    assert read["removed_decision_keys"] == ["D2"]
