"""Delivery phase configuration (contracts/rest-api.md, "Fases do projeto")."""

import asyncio
import os
import re
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.database import db
from app.models import DEFAULT_PHASES, Delivery, Project
from app.schemas.delivery import DeliveryCreate
from app.schemas.phases import PhaseConfigUpdate, PhaseWrite
from app.services.deliveries import create_delivery
from app.services.delivery_phases import ordered_phases, replace_phases
from app.services.errors import PhasesLockedError
from tests.conftest import make_agent, make_project, put_inline_pipeline, run_db
from tests.test_websocket_protocol import receive_until


def test_new_project_reads_the_default_phases(client: TestClient) -> None:
    project = make_project(client)
    config = client.get(f"/api/v1/projects/{project['id']}/phases").json()
    assert config == {
        "version": 0,
        "editable": True,
        "active_deliveries": 0,
        "phases": [
            {"key": key, "name": name, "description": description, "position": i, "fixed": i >= 3, "agent_count": 0}
            for i, (key, name, description) in enumerate(DEFAULT_PHASES)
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


def test_free_phases_can_be_reordered(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    make_agent(client, pid, name="Architect")
    put_inline_pipeline(client, pid, phases={"discovery": [{"name": "Architect"}]})
    response = _put(client, pid, [DEFAULTS[2], DEFAULTS[0], DEFAULTS[1], *DEFAULTS[3:]])
    assert response.status_code == 200, response.text
    phases = response.json()["phases"]
    assert [(p["key"], p["position"]) for p in phases] == [
        ("technical_decisions", 0),
        ("discovery", 1),
        ("technical_studies", 2),
        ("task_breakdown", 3),
        ("execution", 4),
    ]
    # Pipelines follow the key, not the position.
    assert phases[1]["agent_count"] == 1
    assert _pipeline_targets(client, pid) == ["technical_decisions", "discovery", "technical_studies", "task_breakdown"]


# ---------- description (feature 023) ----------


def _descriptions(client: TestClient, project_id: str) -> dict[str, str | None]:
    phases = client.get(f"/api/v1/projects/{project_id}/phases").json()["phases"]
    return {p["key"]: p["description"] for p in phases}


def test_description_rules(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    seeded = {key: description for key, _name, description in DEFAULT_PHASES}
    assert _descriptions(client, pid) == seeded

    too_long = _put(client, pid, [{**DEFAULTS[0], "description": "x" * 81}, *DEFAULTS[1:]])
    assert too_long.status_code == 422
    assert ["body", "phases", 0, "description"] in [e["loc"] for e in too_long.json()["detail"]]

    response = _put(
        client,
        pid,
        [
            {**DEFAULTS[0], "description": "   "},  # blank -> null
            {**DEFAULTS[1], "description": None},  # explicit null clears
            DEFAULTS[2],  # omitted on an existing phase: kept
            {"name": "Nova"},  # omitted on a new phase: null
            {**DEFAULTS[3], "description": "  Tarefas atômicas  "},
            DEFAULTS[4],
        ],
    )
    assert response.status_code == 200, response.text
    by_name = {p["name"]: p["description"] for p in response.json()["phases"]}
    assert by_name == {
        "Discovery": None,
        "Estudos Técnicos": None,
        "Decisões Técnicas": seeded["technical_decisions"],
        "Nova": None,
        "Lista de Tarefas": "Tarefas atômicas",
        "Execução": seeded["execution"],
    }


# ---------- lock while deliveries are active (US2) ----------


def _new_delivery(client: TestClient, project_id: str, title: str = "Auth") -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def test_active_delivery_locks_the_phases(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    make_agent(client, pid, name="Architect")
    put_inline_pipeline(client, pid, phases={"technical_decisions": [{"name": "Architect"}]})
    _new_delivery(client, pid)
    before = client.get(f"/api/v1/projects/{pid}/phases").json()
    assert (before["editable"], before["active_deliveries"]) == (False, 1)

    response = _put(client, pid, [DEFAULTS[0], *DEFAULTS[3:]])
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "phases_locked" and response.json()["active_deliveries"] == 1
    assert client.get(f"/api/v1/projects/{pid}/phases").json() == before
    assert _pipeline_targets(client, pid) == ["discovery", "technical_studies", "technical_decisions", "task_breakdown"]


def test_lock_is_reported_before_a_stale_version(client: TestClient) -> None:
    project = make_project(client)
    _new_delivery(client, project["id"])
    structural = _put(client, project["id"], [DEFAULTS[0], *DEFAULTS[3:]], version=7)
    assert (structural.status_code, structural.json()["code"]) == (409, "phases_locked")
    # Text changes are not locked, so the stale version is what refuses them.
    textual = _put(client, project["id"], [{**DEFAULTS[0], "name": "Descoberta"}, *DEFAULTS[1:]], version=7)
    assert (textual.status_code, textual.json()["code"]) == (409, "phases_changed")


@pytest.mark.parametrize(
    "phases",
    [
        [DEFAULTS[0], *DEFAULTS[3:]],  # remove
        [DEFAULTS[0], {"name": "Nova"}, *DEFAULTS[1:]],  # add
        [DEFAULTS[1], DEFAULTS[0], *DEFAULTS[2:]],  # reorder
    ],
)
def test_structural_changes_are_locked(client: TestClient, phases: list[dict[str, Any]]) -> None:
    project = make_project(client)
    _new_delivery(client, project["id"])
    response = _put(client, project["id"], phases)
    assert (response.status_code, response.json()["code"]) == (409, "phases_locked")
    assert response.json()["active_deliveries"] == 1


def test_renaming_and_describing_while_locked(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    delivery = _new_delivery(client, pid)

    async def row_ids(session: Any) -> list[uuid.UUID]:
        return [phase.id for phase in await ordered_phases(session, uuid.UUID(pid))]

    before = run_db(row_ids)
    with client.websocket_connect(f"/ws/clients?project_id={pid}") as ws:
        response = _put(
            client,
            pid,
            [
                {**DEFAULTS[0], "name": "Descoberta", "description": "Escopo"},
                *DEFAULTS[1:3],
                {**DEFAULTS[3], "name": "Tarefas"},
                {**DEFAULTS[4], "description": None},
            ],
        )
        assert response.status_code == 200, response.text
        event = receive_until(ws, lambda m: m["type"] == "PHASES_UPDATED")
    assert event == {"type": "PHASES_UPDATED", "project_id": pid, "version": 1}
    config = response.json()
    assert (config["version"], config["editable"]) == (1, False)
    assert [(p["key"], p["name"], p["description"]) for p in config["phases"]][::4] == [
        ("discovery", "Descoberta", "Escopo"),
        ("execution", "Execução", None),
    ]
    assert config["phases"][3]["name"] == "Tarefas"
    assert run_db(row_ids) == before
    current = client.get(f"/api/v1/projects/{pid}/deliveries/{delivery['id']}").json()
    assert (current["phase"], current["phase_name"]) == ("discovery", "Descoberta")


def test_agents_can_still_be_configured_while_locked(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    agent = make_agent(client, pid)
    _new_delivery(client, pid)
    response = client.put(f"/api/v1/projects/{pid}/pipeline", json={"phases": {"discovery": [{"agent_id": agent["id"]}]}})
    assert response.status_code == 200, response.text


def test_archiving_or_deleting_the_deliveries_unlocks_the_phases(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    archived = _new_delivery(client, pid, "Archived")
    deleted = _new_delivery(client, pid, "Deleted")
    base = f"/api/v1/projects/{pid}/deliveries"
    assert client.post(f"{base}/{archived['id']}/archive", json={"reason": "Done"}).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/phases").json()["active_deliveries"] == 1
    assert client.request("DELETE", f"{base}/{deleted['id']}", json={"confirm_title": "Deleted"}).status_code == 204
    config = client.get(f"/api/v1/projects/{pid}/phases").json()
    assert (config["editable"], config["active_deliveries"]) == (True, 0)
    assert _put(client, pid, [DEFAULTS[0], *DEFAULTS[3:]]).status_code == 200


@pytest.mark.skipif(
    not os.environ.get("AGENTIC_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="FOR UPDATE only serializes on PostgreSQL",
)
def test_creating_a_delivery_and_saving_phases_do_not_interleave(client: TestClient) -> None:
    pid = uuid.UUID(make_project(client)["id"])
    update = PhaseConfigUpdate(
        version=0,
        phases=[
            PhaseWrite(name="Revisão"),
            PhaseWrite(key="task_breakdown", name="Lista de Tarefas"),
            PhaseWrite(key="execution", name="Execução"),
        ],
    )

    async def create() -> uuid.UUID:
        async with db.session() as session:
            return (await create_delivery(session, pid, DeliveryCreate(title="Race"))).id

    async def save() -> bool:
        async with db.session() as session:
            try:
                await replace_phases(session, pid, update)
            except PhasesLockedError:
                return False
            return True

    async def race() -> tuple[uuid.UUID, bool]:
        delivery_id, saved = await asyncio.gather(create(), save())
        return delivery_id, saved

    delivery_id, saved = asyncio.run(race())

    async def check(session: Any) -> None:
        delivery = await session.get(Delivery, delivery_id)
        project = await session.get(Project, pid)
        # Either the save lost to the delivery, or the delivery started in the new first phase.
        assert delivery.phase == (await ordered_phases(session, pid))[0].key
        assert project.phases_version == (1 if saved else 0)

    run_db(check)
