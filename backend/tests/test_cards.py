"""Standalone cards and card editing on the board (feature 014, contracts/cards-api.md)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AgentRunLog, AgentRunStatus, CardStatus, CardType, Epic, EpicStatus, PipelineScope, TaskCard
from tests.conftest import AGENT, bearer, issue, make_project, put_inline_pipeline, run_db

API = "/api/v1"


def _project(client: TestClient) -> str:
    return str(make_project(client)["id"])


def _epic(client: TestClient, project_id: str, title: str = "Auth") -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/epics", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def _create(client: TestClient, project_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Fix typo", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _epic_card(client: TestClient, epic_id: str, title: str = "Setup auth") -> dict[str, Any]:
    response = client.post(f"{API}/epics/{epic_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def _archive_epic(client: TestClient, project_id: str, epic_id: str) -> None:
    response = client.post(f"{API}/projects/{project_id}/epics/{epic_id}/archive", json={"reason": "Done"})
    assert response.status_code == 200, response.text


def _board_ids(client: TestClient, project_id: str, **params: Any) -> set[str]:
    response = client.get(f"{API}/projects/{project_id}/board", params=params)
    assert response.status_code == 200, response.text
    return {card["id"] for card in response.json()}


def _set_card(card_id: str, **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            setattr(card, key, value)

    run_db(work)


# ---------- US1: create standalone cards ----------


def test_create_standalone_card_goes_to_the_end_of_the_backlog(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    first = _epic_card(client, epic["id"])

    card = _create(client, project_id, description="README")

    assert card["epic_id"] is None
    assert card["project_id"] == project_id
    assert card["column"] == "backlog" and card["status"] == "idle"
    assert card["description"] == "README"
    # The board mixes epics and standalone cards: positions are per project.
    assert card["position"] == first["position"] + 1
    assert card["id"] in _board_ids(client, project_id)


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "   "}, {"title": "x" * 301}, {"title": "T", "extra": 1}])
def test_create_card_validates_the_body(client: TestClient, body: dict[str, Any]) -> None:
    project_id = _project(client)
    response = client.post(f"{API}/projects/{project_id}/cards", json=body)
    assert response.status_code == 422


def test_create_card_trims_the_title(client: TestClient) -> None:
    assert _create(client, _project(client), title="  Fix typo  ")["title"] == "Fix typo"


def test_create_card_in_unknown_project_is_not_found(client: TestClient) -> None:
    response = client.post(f"{API}/projects/{uuid.uuid4()}/cards", json={"title": "T"})
    assert response.status_code == 404


def test_create_card_without_type_persists_and_returns_task(client: TestClient) -> None:
    card = _create(client, _project(client))
    assert card["type"] == "task"
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == "task"


@pytest.mark.parametrize("card_type", ["task", "epic", "bug", "study"])
def test_create_card_with_an_explicit_type(client: TestClient, card_type: str) -> None:
    project_id = _project(client)
    extra: dict[str, Any] = {}
    if card_type == "epic":
        epic = _epic(client, project_id)
        assert client.delete(f"{API}/cards/{epic['cards'][0]['id']}").status_code == 204
        extra["epic_id"] = epic["id"]
    card = _create(client, project_id, type=card_type, **extra)
    assert card["type"] == card_type
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == card_type


def test_create_card_rejects_an_unknown_type_without_creating_the_card(client: TestClient) -> None:
    project_id = _project(client)
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "T", "type": "spike"})
    assert response.status_code == 422
    assert _board_ids(client, project_id) == set()


def test_every_card_read_returns_the_type(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _create(client, project_id, type="bug", epic_id=epic["id"])

    board = client.get(f"{API}/projects/{project_id}/board").json()
    assert [(c["id"], c["type"]) for c in board if c["type"] != "epic"] == [(card["id"], "bug")]
    listed = client.get(f"{API}/epics/{epic['id']}/cards").json()
    assert [(c["id"], c["type"]) for c in listed if c["type"] != "epic"] == [(card["id"], "bug")]
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == "bug"
    by_key = client.get(f"{API}/projects/{project_id}/cards/by-key/{card['key']}").json()
    assert by_key["type"] == "bug"


def test_read_only_token_cannot_create_cards(client: TestClient) -> None:
    project_id = _project(client)
    _, token = issue(scope="read")
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "T"}, headers=bearer(token))
    assert response.status_code == 403 and response.json()["code"] == "token_read_only"


def test_standalone_card_runs_the_column_pipeline(client: TestClient) -> None:
    project_id = _project(client)
    put_inline_pipeline(client, project_id, columns={"todo": {"agents": [AGENT]}})
    card = _create(client, project_id)

    moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "todo"})
    assert moved.status_code == 200, moved.text
    # No runner connected: the job waits in the queue, exactly like a epic card.
    assert moved.json()["status"] == "queued"

    retried = client.post(f"{API}/cards/{card['id']}/retry")
    assert retried.status_code == 200, retried.text


def test_standalone_card_can_be_archived_in_production(client: TestClient) -> None:
    project_id = _project(client)
    card = _create(client, project_id)
    _set_card(card["id"], column="production")
    archived = client.post(f"{API}/cards/{card['id']}/archive")
    assert archived.status_code == 200 and archived.json()["is_archived"] is True
    assert card["id"] not in _board_ids(client, project_id)


def test_archiving_or_deleting_an_epic_keeps_standalone_cards(client: TestClient) -> None:
    project_id = _project(client)
    archived = _epic(client, project_id, "Old")
    deleted = _epic(client, project_id, "Gone")
    linked = _epic_card(client, archived["id"])
    standalone = _create(client, project_id)

    _archive_epic(client, project_id, archived["id"])
    response = client.request(
        "DELETE", f"{API}/projects/{project_id}/epics/{deleted['id']}", json={"confirm_title": "Gone"}
    )
    assert response.status_code == 204, response.text

    assert _board_ids(client, project_id) == {standalone["id"]}
    assert linked["id"] not in _board_ids(client, project_id)
    assert client.get(f"{API}/cards/{standalone['id']}").status_code == 200


def test_epic_route_still_creates_linked_cards(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _epic_card(client, epic["id"])
    assert card["epic_id"] == epic["id"] and card["type"] == "task"
    response = client.post(f"{API}/epics/{epic['id']}/cards", json={"title": "   "})
    assert response.status_code == 422



# ---------- US2: create cards linked to a epic ----------


def _report_card_ids(client: TestClient, project_id: str, epic_id: str) -> set[str]:
    response = client.get(f"{API}/projects/{project_id}/epics/{epic_id}/report")
    assert response.status_code == 200, response.text
    return {card["id"] for card in response.json()["cards"]}


def test_create_card_linked_to_an_active_epic_in_any_phase(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)  # still in its first refinement phase

    card = _create(client, project_id, epic_id=epic["id"])

    assert card["epic_id"] == epic["id"]
    listed = client.get(f"{API}/epics/{epic['id']}/cards").json()
    assert [c["id"] for c in listed if c["type"] != "epic"] == [card["id"]]
    assert _report_card_ids(client, project_id, epic["id"]) == {card["id"]}


def test_create_card_in_archived_epic_is_refused(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    _archive_epic(client, project_id, epic["id"])
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "T", "epic_id": epic["id"]})
    assert response.status_code == 409 and response.json()["code"] == "epic_archived"


@pytest.mark.parametrize("other_project", [True, False])
def test_create_card_in_foreign_or_unknown_epic_is_not_found(client: TestClient, other_project: bool) -> None:
    project_id = _project(client)
    epic_id = _epic(client, _project(client))["id"] if other_project else str(uuid.uuid4())
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "T", "epic_id": epic_id})
    assert response.status_code == 404

def _count(model: type[AgentRun] | type[AgentRunLog], card_id: str) -> int:
    async def work(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.count()).select_from(model).where(model.card_id == uuid.UUID(card_id))) or 0)

    return run_db(work)


# ---------- US3: edit, (un)link and delete cards in the Backlog ----------


def _patch(client: TestClient, card_id: str, **body: Any) -> Any:
    return client.patch(f"{API}/cards/{card_id}", json=body)


def _add_history(project_id: str, card_id: str) -> None:
    """One agent run and one log chunk for the card, as a finished job would leave them."""

    async def work(session: AsyncSession) -> None:
        job_id = uuid.uuid4()
        session.add(
            AgentRun(
                project_id=uuid.UUID(project_id),
                job_id=job_id,
                card_id=uuid.UUID(card_id),
                scope=PipelineScope.COLUMN,
                target="backlog",
                step_index=0,
                agent_snapshot={"name": "Dev"},
                status=AgentRunStatus.SUCCESS,
            )
        )
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        session.add(
            AgentRunLog(card_id=card.id, board_id=card.board_id, job_id=job_id, column="backlog", chunk="ok\n")
        )

    run_db(work)


def test_edit_title_and_description(client: TestClient) -> None:
    card = _create(client, _project(client))
    response = _patch(client, card["id"], title="  Renamed ", description="More detail")
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Renamed" and response.json()["description"] == "More detail"
    assert _patch(client, card["id"], description="Only this").json()["title"] == "Renamed"


def test_link_switch_and_unlink_a_card(client: TestClient) -> None:
    project_id = _project(client)
    first = _epic(client, project_id, "First")
    second = _epic(client, project_id, "Second")
    card = _create(client, project_id)

    linked = _patch(client, card["id"], epic_id=first["id"]).json()
    assert linked["epic_id"] == first["id"]
    assert _report_card_ids(client, project_id, first["id"]) == {card["id"]}

    switched = _patch(client, card["id"], epic_id=second["id"]).json()
    assert switched["epic_id"] == second["id"]
    assert _report_card_ids(client, project_id, first["id"]) == set()
    assert [c["id"] for c in client.get(f"{API}/epics/{second['id']}/cards").json() if c["type"] != "epic"] == [
        card["id"]
    ]

    unlinked = _patch(client, card["id"], epic_id=None).json()
    assert unlinked["epic_id"] is None
    assert (unlinked["column"], unlinked["position"]) == (card["column"], card["position"])
    assert [c for c in client.get(f"{API}/epics/{second['id']}/cards").json() if c["type"] != "epic"] == []


def test_unlinking_a_epic_card_keeps_it(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _epic_card(client, epic["id"])
    client.get(f"{API}/projects/{project_id}/epics/{epic['id']}")  # loads the epic with its cards

    assert _patch(client, card["id"], epic_id=None).status_code == 200
    assert client.get(f"{API}/cards/{card['id']}").json()["epic_id"] is None
    assert card["id"] in _board_ids(client, project_id)


@pytest.mark.parametrize("body", [{}, {"title": None}, {"title": "  "}, {"column": "todo"}])
def test_edit_validates_the_body(client: TestClient, body: dict[str, Any]) -> None:
    card = _create(client, _project(client))
    assert _patch(client, card["id"], **body).status_code == 422


@pytest.mark.parametrize(
    "state",
    [
        {"column": "todo"},
        {"status": CardStatus.RUNNING},
        {"status": CardStatus.QUEUED},
        {"is_archived": True},
    ],
)
def test_only_idle_backlog_cards_can_be_edited_or_deleted(client: TestClient, state: dict[str, Any]) -> None:
    card = _create(client, _project(client))
    _set_card(card["id"], **state)

    edit = _patch(client, card["id"], title="New")
    assert edit.status_code == 409 and edit.json()["code"] == "card_not_editable"
    delete = client.delete(f"{API}/cards/{card['id']}")
    assert delete.status_code == 409 and delete.json()["code"] == "card_not_editable"


def test_cards_of_archived_epics_cannot_be_edited_or_deleted(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _epic_card(client, epic["id"])
    _archive_epic(client, project_id, epic["id"])

    assert _patch(client, card["id"], title="New").json()["code"] == "epic_archived"
    assert client.delete(f"{API}/cards/{card['id']}").json()["code"] == "epic_archived"


def test_cannot_link_to_archived_foreign_or_unknown_epics(client: TestClient) -> None:
    project_id = _project(client)
    archived = _epic(client, project_id)
    _archive_epic(client, project_id, archived["id"])
    foreign = _epic(client, _project(client))
    card = _create(client, project_id)

    assert _patch(client, card["id"], epic_id=archived["id"]).json()["code"] == "epic_archived"
    assert _patch(client, card["id"], epic_id=foreign["id"]).status_code == 404
    assert _patch(client, card["id"], epic_id=str(uuid.uuid4())).status_code == 404
    assert _patch(client, str(uuid.uuid4()), title="T").status_code == 404


def test_delete_removes_the_card_its_runs_and_logs(client: TestClient) -> None:
    project_id = _project(client)
    card = _create(client, project_id)
    _add_history(project_id, card["id"])
    assert (_count(AgentRun, card["id"]), _count(AgentRunLog, card["id"])) == (1, 1)

    response = client.delete(f"{API}/cards/{card['id']}")
    assert response.status_code == 204, response.text

    assert (_count(AgentRun, card["id"]), _count(AgentRunLog, card["id"])) == (0, 0)
    assert client.get(f"{API}/cards/{card['id']}").status_code == 404
    assert client.delete(f"{API}/cards/{card['id']}").status_code == 404
    assert card["id"] not in _board_ids(client, project_id)


def test_read_only_token_cannot_edit_or_delete(client: TestClient) -> None:
    card = _create(client, _project(client))
    _, token = issue(scope="read")
    assert client.patch(f"{API}/cards/{card['id']}", json={"title": "T"}, headers=bearer(token)).status_code == 403
    assert client.delete(f"{API}/cards/{card['id']}", headers=bearer(token)).status_code == 403


# ---------- type edits in any column and status (tipos de card, D2) ----------


@pytest.mark.parametrize(
    ("column", "status"),
    [
        ("backlog", "idle"),
        ("doing", "running"),
        ("doing", "queued"),
        ("doing", "waiting_slot"),
        ("doing", "waiting_clone"),
        ("review", "ready_for_review"),
    ],
)
def test_type_only_edit_works_in_any_column_and_status(
    client: TestClient, column: str, status: str
) -> None:
    project_id = _project(client)
    card = _create(client, project_id)
    job_id = uuid.uuid4()
    _set_card(card["id"], column=column, status=CardStatus(status), current_job_id=job_id, position=3)

    response = _patch(client, card["id"], type="bug")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["type"] == "bug"
    # Nothing but the type changed: identity, placement and the in-flight job stay as they were.
    assert (body["column"], body["position"], body["status"]) == (column, 3, status)
    assert (body["board_id"], body["number"], body["key"]) == (card["board_id"], card["number"], card["key"])
    assert body["current_job_id"] == str(job_id)
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["type"] == "bug" and stored["current_job_id"] == str(job_id)


@pytest.mark.parametrize("archived_epic", [False, True])
def test_type_only_edit_works_on_an_archived_card(client: TestClient, archived_epic: bool) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _epic_card(client, epic["id"])
    if archived_epic:
        _archive_epic(client, project_id, epic["id"])
    _set_card(card["id"], column="production", status=CardStatus.SUCCESS, is_archived=True)

    response = _patch(client, card["id"], type="study")

    assert response.status_code == 200, response.text
    body = response.json()
    # The card is edited without being reopened or unarchived.
    assert (body["type"], body["is_archived"], body["archived_at"]) == ("study", True, None)
    assert (body["column"], body["status"], body["epic_id"]) == ("production", "success", epic["id"])
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == "study"


def test_type_only_edit_is_refused_for_a_card_of_an_archived_epic(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _epic_card(client, epic["id"])
    _archive_epic(client, project_id, epic["id"])

    response = _patch(client, card["id"], type="bug")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "epic_archived"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["type"], stored["column"], stored["is_archived"]) == ("task", "backlog", False)


@pytest.mark.parametrize(
    "state",
    [
        {"column": "doing"},
        {"status": CardStatus.RUNNING},
        {"status": CardStatus.QUEUED},
        {"status": CardStatus.WAITING_SLOT},
        {"is_archived": True},
    ],
)
def test_mixed_payload_with_type_outside_the_backlog_applies_nothing(
    client: TestClient, state: dict[str, Any]
) -> None:
    project_id = _project(client)
    card = _create(client, project_id)
    _set_card(card["id"], **state)

    response = _patch(client, card["id"], title="Renamed", description="New", type="bug")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "card_not_editable"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["title"], stored["description"], stored["type"]) == (
        card["title"],
        card["description"],
        card["type"],
    )


def test_mixed_payload_in_the_backlog_saves_title_and_type_together(client: TestClient) -> None:
    card = _create(client, _project(client))

    response = _patch(client, card["id"], title="  Renamed ", type="bug")

    assert response.status_code == 200, response.text
    assert (response.json()["title"], response.json()["type"]) == ("Renamed", "bug")


@pytest.mark.parametrize("value", [None, "", "   ", "spike", "TASK", 1])
def test_patch_rejects_an_invalid_type_without_changing_the_card(
    client: TestClient, value: Any
) -> None:
    card = _create(client, _project(client))

    response = _patch(client, card["id"], type=value)

    assert response.status_code == 422, response.text
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["type"], stored["title"]) == (card["type"], card["title"])


def test_read_only_token_cannot_edit_the_type(client: TestClient) -> None:
    card = _create(client, _project(client))
    _, token = issue(scope="read")

    response = client.patch(f"{API}/cards/{card['id']}", json={"type": "bug"}, headers=bearer(token))

    assert response.status_code == 403
    assert response.json()["code"] == "token_read_only"
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == card["type"]


# ---------- US4: board filters for standalone and archived cards ----------


def test_board_filters_standalone_and_archived_cards(client: TestClient) -> None:
    project_id = _project(client)
    active = _epic(client, project_id, "Active")
    archived = _epic(client, project_id, "Archived")
    linked = _epic_card(client, active["id"])
    hidden = _epic_card(client, archived["id"])
    standalone = _create(client, project_id)
    shipped = _create(client, project_id, title="Shipped")
    _set_card(shipped["id"], column="production")
    assert client.post(f"{API}/cards/{shipped['id']}/archive").status_code == 200
    _set_card(hidden["id"], column="todo")
    _archive_epic(client, project_id, archived["id"])

    assert _board_ids(client, project_id) == {active["cards"][0]["id"], linked["id"], standalone["id"]}
    assert _board_ids(client, project_id, standalone="true") == {standalone["id"]}
    assert _board_ids(client, project_id, include_archived="true") == {
        active["cards"][0]["id"],
        linked["id"],
        standalone["id"],
        shipped["id"],
    }
    assert _board_ids(client, project_id, standalone="true", include_archived="true") == {standalone["id"], shipped["id"]}


def test_board_refuses_standalone_with_an_epic_filter(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    response = client.get(
        f"{API}/projects/{project_id}/board", params={"standalone": "true", "epic_id": epic["id"]}
    )
    assert response.status_code == 422


# ---------- feature 016: chain of the card ----------


def test_card_chain_view(client: TestClient) -> None:
    from tests.conftest import add_card_run, chain_card, make_chain

    project_id = _project(client)
    agents = make_chain(client, project_id, ("Planner", "Coder"))
    card = chain_card(client, project_id, "failed")
    job = add_card_run(card, 0, agents[0]["id"], "success", output="plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)

    response = client.get(f"{API}/cards/{card['id']}/chain")
    assert response.status_code == 200, response.text
    chain = response.json()
    assert {k: chain[k] for k in ("card_id", "column", "card_status", "current_job_id", "resume_step_index")} == {
        "card_id": card["id"],
        "column": "doing",
        "card_status": "failed",
        "current_job_id": None,
        "resume_step_index": None,
    }
    first, second = chain["steps"]
    assert (first["step_index"], first["agent_id"], first["agent"]["name"]) == (0, agents[0]["id"], "Planner")
    assert first["agent_version"] == 1
    assert first["latest_run"]["output"] == "plan" and first["latest_run"]["job_id"] == str(job)
    assert (second["status"], second["can_restart"]) == ("failed", True)

    assert client.get(f"{API}/cards/{uuid.uuid4()}/chain").status_code == 404
    assert client.get(f"{API}/cards/{card['id']}").json()["resume_step_index"] is None


# ---------- epic controller uniqueness and manual linking (AD-266, D2) ----------


def _set_epic_status(epic_id: str, status: EpicStatus) -> None:
    async def work(session: AsyncSession) -> None:
        epic = await session.get(Epic, uuid.UUID(epic_id))
        assert epic is not None
        epic.status = status

    run_db(work)


def test_second_epic_card_is_rejected_with_409_on_create_and_update(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)

    via_project = client.post(
        f"{API}/projects/{project_id}/cards",
        json={"title": "Second controller", "type": "epic", "epic_id": epic["id"]},
    )
    assert via_project.status_code == 409, via_project.text
    assert via_project.json()["code"] == "epic_card_already_exists"

    via_epic = client.post(
        f"{API}/epics/{epic['id']}/cards",
        json={"title": "Second controller", "type": "epic"},
    )
    assert via_epic.status_code == 409, via_epic.text
    assert via_epic.json()["code"] == "epic_card_already_exists"

    other_epic = _epic(client, project_id, title="Billing")
    other_controller = other_epic["cards"][0]
    link_patch = _patch(client, other_controller["id"], epic_id=epic["id"])
    assert link_patch.status_code == 409, link_patch.text
    assert link_patch.json()["code"] == "epic_card_already_exists"

    task_on_epic = _epic_card(client, epic["id"], title="Regular task")
    retype_patch = _patch(client, task_on_epic["id"], type="epic")
    assert retype_patch.status_code == 409, retype_patch.text
    assert retype_patch.json()["code"] == "epic_card_already_exists"


def test_partial_unique_index_enforces_epic_controller_uniqueness_at_db_level(client: TestClient) -> None:
    from sqlalchemy.exc import IntegrityError

    project_id = _project(client)
    epic = _epic(client, project_id)
    controller = epic["cards"][0]

    async def insert_duplicate(session: AsyncSession) -> None:
        session.add(
            TaskCard(
                project_id=uuid.UUID(project_id),
                board_id=uuid.UUID(controller["board_id"]),
                epic_id=uuid.UUID(epic["id"]),
                number=999,
                type=CardType.EPIC,
                title="Duplicate controller",
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        run_db(insert_duplicate)


def test_manual_epic_card_requires_linked_epic_and_allows_retype_unlink(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    original_controller = epic["cards"][0]

    # Standard Backlog rules: controller card can be deleted normally.
    deleted = client.delete(f"{API}/cards/{original_controller['id']}")
    assert deleted.status_code == 204, deleted.text

    standalone_attempt = client.post(
        f"{API}/projects/{project_id}/cards",
        json={"title": "Manual controller", "type": "epic"},
    )
    assert standalone_attempt.status_code == 422, standalone_attempt.text
    assert standalone_attempt.json()["code"] == "validation_error"

    manual_epic = _create(client, project_id, title="Manual controller", type="epic", epic_id=epic["id"])
    assert manual_epic["type"] == "epic" and manual_epic["epic_id"] == epic["id"]

    edited = _patch(client, manual_epic["id"], title="Updated controller")
    assert edited.status_code == 200 and edited.json()["title"] == "Updated controller"

    unlink_attempt = _patch(client, manual_epic["id"], epic_id=None)
    assert unlink_attempt.status_code == 422, unlink_attempt.text
    assert unlink_attempt.json()["code"] == "validation_error"

    # Unlinking and reclassifying away from epic together succeeds.
    retyped_and_unlinked = _patch(client, manual_epic["id"], type="task", epic_id=None)
    assert retyped_and_unlinked.status_code == 200, retyped_and_unlinked.text
    assert retyped_and_unlinked.json()["type"] == "task"
    assert retyped_and_unlinked.json()["epic_id"] is None

    # Reclassifying a standalone card to epic without epic_id is rejected.
    retype_standalone = _patch(client, manual_epic["id"], type="epic")
    assert retype_standalone.status_code == 422, retype_standalone.text
    assert retype_standalone.json()["code"] == "validation_error"

    # Reclassifying and linking together succeeds.
    relinked = _patch(client, manual_epic["id"], type="epic", epic_id=epic["id"])
    assert relinked.status_code == 200, relinked.text
    assert relinked.json()["type"] == "epic" and relinked.json()["epic_id"] == epic["id"]

    # Legacy epic card without epic_id cannot be edited without linking or reclassifying.
    _set_card(manual_epic["id"], epic_id=None)
    legacy_edit = _patch(client, manual_epic["id"], title="Legacy title")
    assert legacy_edit.status_code == 422, legacy_edit.text
    assert legacy_edit.json()["code"] == "validation_error"

    legacy_fixed = _patch(client, manual_epic["id"], epic_id=epic["id"], title="Legacy fixed")
    assert legacy_fixed.status_code == 200 and legacy_fixed.json()["epic_id"] == epic["id"]

    assert client.delete(f"{API}/cards/{manual_epic['id']}").status_code == 204


def test_completed_epic_rejects_epic_card_create_link_and_reclassify(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    controller = epic["cards"][0]
    task_card = _epic_card(client, epic["id"], title="Existing task")
    assert client.delete(f"{API}/cards/{controller['id']}").status_code == 204
    _set_epic_status(epic["id"], EpicStatus.COMPLETED)

    created = client.post(
        f"{API}/projects/{project_id}/cards",
        json={"title": "Controller for completed", "type": "epic", "epic_id": epic["id"]},
    )
    assert created.status_code == 409, created.text
    assert created.json()["code"] == "epic_state"

    other_epic = _epic(client, project_id, title="Other")
    other_controller = other_epic["cards"][0]
    linked = _patch(client, other_controller["id"], epic_id=epic["id"])
    assert linked.status_code == 409, linked.text
    assert linked.json()["code"] == "epic_state"

    reclassified = _patch(client, task_card["id"], type="epic")
    assert reclassified.status_code == 409, reclassified.text
    assert reclassified.json()["code"] == "epic_state"


@pytest.mark.parametrize(
    "state",
    [
        {"is_archived": True, "column": "production", "status": CardStatus.SUCCESS},
        {"column": "doing", "status": CardStatus.RUNNING},
        {"column": "doing", "status": CardStatus.QUEUED},
        {"column": "doing", "status": CardStatus.WAITING_SLOT},
        {"column": "doing", "status": CardStatus.WAITING_CLONE},
    ],
)
def test_type_only_patch_to_epic_rejects_archived_and_active_cards(
    client: TestClient, state: dict[str, Any]
) -> None:
    project_id = _project(client)
    card = _create(client, project_id)
    _set_card(card["id"], **state)

    response = _patch(client, card["id"], type="epic")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "card_not_editable"
    assert client.get(f"{API}/cards/{card['id']}").json()["type"] == "task"


def test_type_only_patch_to_epic_allows_idle_backlog_card(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    assert client.delete(f"{API}/cards/{epic['cards'][0]['id']}").status_code == 204
    card = _epic_card(client, epic["id"], title="Idle backlog task")

    response = _patch(client, card["id"], type="epic")

    assert response.status_code == 200, response.text
    assert response.json()["type"] == "epic"
    assert response.json()["epic_id"] == epic["id"]


def test_create_and_reclassify_epic_card_normalizes_agentic_execution_false(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    assert client.delete(f"{API}/cards/{epic['cards'][0]['id']}").status_code == 204

    created = _create(client, project_id, title="Epic card", type="epic", epic_id=epic["id"], agentic_execution=True)
    assert created["type"] == "epic"
    assert created["agentic_execution"] is False
    assert client.delete(f"{API}/cards/{created['id']}").status_code == 204

    task_card = _create(client, project_id, title="Task card", type="task", epic_id=epic["id"], agentic_execution=True)
    assert task_card["agentic_execution"] is True
    reclassified = _patch(client, task_card["id"], type="epic")
    assert reclassified.status_code == 200, reclassified.text
    assert reclassified.json()["type"] == "epic"
    assert reclassified.json()["agentic_execution"] is False


# ---------- github_issue_number (D1, D2, RF-01..RF-03, RNF-03) ----------


def test_create_card_without_github_issue_persists_null(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    standalone = _create(client, project_id)
    linked = _epic_card(client, epic["id"])

    assert standalone["github_issue_number"] is None
    assert linked["github_issue_number"] is None
    assert client.get(f"{API}/cards/{standalone['id']}").json()["github_issue_number"] is None
    assert client.get(f"{API}/cards/{linked['id']}").json()["github_issue_number"] is None


@pytest.mark.parametrize(
    "raw_issue",
    [
        123,
        "123",
        "#123",
        "  #123  ",
        "https://github.com/acme/demo/issues/123",
        "https://github.com/acme/demo/issues/123/",
        "https://github.com/acme/demo/issues/123?utm_source=test",
        "https://github.com/acme/demo/issues/123#issuecomment-456",
    ],
)
def test_github_issue_number_normalizes_valid_inputs(client: TestClient, raw_issue: int | str) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)

    via_project = _create(client, project_id, github_issue_number=raw_issue)
    assert via_project["github_issue_number"] == 123

    via_epic_res = client.post(
        f"{API}/epics/{epic['id']}/cards", json={"title": "Epic task", "github_issue_number": raw_issue}
    )
    assert via_epic_res.status_code == 201, via_epic_res.text
    assert via_epic_res.json()["github_issue_number"] == 123

    target = _create(client, project_id)
    patched = _patch(client, target["id"], github_issue_number=raw_issue)
    assert patched.status_code == 200, patched.text
    assert patched.json()["github_issue_number"] == 123
    assert client.get(f"{API}/cards/{target['id']}").json()["github_issue_number"] == 123


@pytest.mark.parametrize("blank_issue", [None, "", "   "])
def test_github_issue_number_blank_or_null_normalizes_to_none(
    client: TestClient, blank_issue: str | None
) -> None:
    project_id = _project(client)
    created = _create(client, project_id, github_issue_number=blank_issue)
    assert created["github_issue_number"] is None

    with_issue = _create(client, project_id, github_issue_number=42)
    cleared = _patch(client, with_issue["id"], github_issue_number=blank_issue)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["github_issue_number"] is None


@pytest.mark.parametrize(
    "invalid_issue",
    [
        0,
        -1,
        True,
        False,
        12.5,
        "0",
        "-1",
        "#0",
        "org/repo#123",
        "https://github.com/org/repo/pull/123",
        "http://github.com/org/repo/issues/123",
        "https://github.com/org/repo/issues/123/extra",
        "not-an-issue",
    ],
)
def test_github_issue_number_rejects_invalid_values(client: TestClient, invalid_issue: Any) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _create(client, project_id)

    assert (
        client.post(
            f"{API}/projects/{project_id}/cards", json={"title": "T", "github_issue_number": invalid_issue}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/epics/{epic['id']}/cards", json={"title": "T", "github_issue_number": invalid_issue}
        ).status_code
        == 422
    )
    assert _patch(client, card["id"], github_issue_number=invalid_issue).status_code == 422


def test_patch_github_issue_number_null_clears_and_omitted_preserves(client: TestClient) -> None:
    card = _create(client, _project(client), github_issue_number=42)

    preserved = _patch(client, card["id"], title="Renamed")
    assert preserved.status_code == 200, preserved.text
    assert preserved.json()["github_issue_number"] == 42

    cleared = _patch(client, card["id"], github_issue_number=None)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["github_issue_number"] is None
    assert client.get(f"{API}/cards/{card['id']}").json()["github_issue_number"] is None


@pytest.mark.parametrize(
    "state",
    [
        {"column": "todo"},
        {"status": CardStatus.RUNNING},
        {"status": CardStatus.QUEUED},
        {"is_archived": True},
    ],
)
def test_github_issue_number_edit_and_clear_require_idle_backlog(
    client: TestClient, state: dict[str, Any]
) -> None:
    card = _create(client, _project(client), github_issue_number=42)
    _set_card(card["id"], **state)

    edit = _patch(client, card["id"], github_issue_number=99)
    assert edit.status_code == 409 and edit.json()["code"] == "card_not_editable"

    clear = _patch(client, card["id"], github_issue_number=None)
    assert clear.status_code == 409 and clear.json()["code"] == "card_not_editable"

    mixed = _patch(client, card["id"], type="bug", github_issue_number=99)
    assert mixed.status_code == 409 and mixed.json()["code"] == "card_not_editable"

    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["github_issue_number"] == 42 and stored["type"] == "task"


def test_github_issue_number_edit_rejected_for_archived_epic(client: TestClient) -> None:
    project_id = _project(client)
    epic = _epic(client, project_id)
    card = _create(client, project_id, epic_id=epic["id"], github_issue_number=42)
    _archive_epic(client, project_id, epic["id"])

    edit = _patch(client, card["id"], github_issue_number=99)
    assert edit.status_code == 409 and edit.json()["code"] == "epic_archived"

    clear = _patch(client, card["id"], github_issue_number=None)
    assert clear.status_code == 409 and clear.json()["code"] == "epic_archived"
    assert client.get(f"{API}/cards/{card['id']}").json()["github_issue_number"] == 42


# ---------- manual links to decisions and PRD requirements (AD-510) ----------

REFS_PRD = "# PRD\n- RF-01 Login\n- RNF-02 Rápido\n- US-05 Como usuário"


def _refs_epic(client: TestClient, project_id: str, *, removed: tuple[str, ...] = ("D3",)) -> dict[str, Any]:
    """An epic whose PRD cites RF-01, RNF-02 and US-05, with decisions D1, D2 and D3 (`removed` ones removed)."""
    from tests.conftest import seed_decisions

    response = client.post(
        f"{API}/projects/{project_id}/epics", json={"title": "Auth", "objective": "Login", "prd": REFS_PRD}
    )
    assert response.status_code == 201, response.text
    epic = response.json()
    seed_decisions(epic["id"], ["D1", "D2", "D3"], removed=removed)
    return epic


def _refs_card(client: TestClient, project_id: str, epic_id: str, **body: Any) -> dict[str, Any]:
    return _create(client, project_id, epic_id=epic_id, **body)


def _links(client: TestClient, card_id: str) -> tuple[list[str], list[str]]:
    stored = client.get(f"{API}/cards/{card_id}").json()
    return stored["decision_keys"], stored["requirement_refs"]


def test_create_card_links_decisions_and_requirements_normalized(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)

    card = _refs_card(
        client, project_id, epic["id"], decision_keys=[" d1", "D2", "D1"], requirement_refs=["rf-01", "RF-01", "US-05"]
    )

    assert (card["decision_keys"], card["requirement_refs"]) == (["D1", "D2"], ["RF-01", "US-05"])
    assert _links(client, card["id"]) == (["D1", "D2"], ["RF-01", "US-05"])


def test_create_card_without_links_has_none(client: TestClient) -> None:
    card = _create(client, _project(client))

    assert (card["decision_keys"], card["requirement_refs"]) == ([], [])


@pytest.mark.parametrize("body", [{"decision_keys": ["D1"]}, {"requirement_refs": ["RF-01"]}])
def test_create_card_links_without_an_epic_are_refused(client: TestClient, body: dict[str, Any]) -> None:
    project_id = _project(client)

    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Solo", **body})

    assert response.status_code == 422, response.text
    assert client.get(f"{API}/projects/{project_id}/board").json() == []


@pytest.mark.parametrize("keys", [["D9"], ["D3"], ["D1", "D3"]])
def test_create_card_refuses_unknown_or_removed_decisions(client: TestClient, keys: list[str]) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)

    response = client.post(
        f"{API}/projects/{project_id}/cards", json={"title": "x", "epic_id": epic["id"], "decision_keys": keys}
    )

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "unknown_decision"
    assert _board_ids(client, project_id) == {c["id"] for c in epic["cards"]}


def test_create_card_refuses_decisions_of_another_epic(client: TestClient) -> None:
    project_id = _project(client)
    _refs_epic(client, project_id)
    other = _epic(client, project_id, title="Other")

    response = client.post(
        f"{API}/projects/{project_id}/cards", json={"title": "x", "epic_id": other["id"], "decision_keys": ["D1"]}
    )

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "unknown_decision"


def test_create_card_refuses_requirements_outside_the_prd(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)

    response = client.post(
        f"{API}/projects/{project_id}/cards",
        json={"title": "x", "epic_id": epic["id"], "requirement_refs": ["RF-01", "RF-99"]},
    )

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "unknown_requirement"


def test_create_card_links_are_refused_for_completed_and_archived_epics(client: TestClient) -> None:
    project_id = _project(client)
    completed = _refs_epic(client, project_id)
    _set_epic_status(completed["id"], EpicStatus.COMPLETED)
    archived = _refs_epic(client, project_id)
    _archive_epic(client, project_id, archived["id"])

    on_completed = client.post(
        f"{API}/projects/{project_id}/cards", json={"title": "x", "epic_id": completed["id"], "decision_keys": ["D1"]}
    )
    on_archived = client.post(
        f"{API}/projects/{project_id}/cards", json={"title": "x", "epic_id": archived["id"], "decision_keys": ["D1"]}
    )

    assert (on_completed.status_code, on_completed.json()["code"]) == (409, "epic_state")
    assert (on_archived.status_code, on_archived.json()["code"]) == (409, "epic_archived")


@pytest.mark.parametrize("body", [{"decision_keys": None}, {"requirement_refs": None}, {"decision_keys": [" "]}])
def test_patch_refuses_null_or_blank_links(client: TestClient, body: dict[str, Any]) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"])

    response = _patch(client, card["id"], **body)

    assert response.status_code == 422, response.text
    assert _links(client, card["id"]) == (["D1"], [])


@pytest.mark.parametrize(
    ("column", "status"),
    [
        ("backlog", "idle"),
        ("doing", "running"),
        ("doing", "queued"),
        ("doing", "waiting_slot"),
        ("doing", "waiting_clone"),
        ("review", "ready_for_review"),
    ],
)
def test_isolated_links_edit_works_in_any_column_and_status(
    client: TestClient, caplog: pytest.LogCaptureFixture, column: str, status: str
) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    card = _refs_card(client, project_id, epic["id"], decision_keys=["D1"])
    job_id = uuid.uuid4()
    _set_card(card["id"], column=column, status=CardStatus(status), current_job_id=job_id, position=3)
    caplog.set_level("INFO", logger="app.services.cards")

    response = _patch(client, card["id"], decision_keys=["D2"], requirement_refs=["RNF-02"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["decision_keys"], body["requirement_refs"]) == (["D2"], ["RNF-02"])
    # Nothing but the links changed: placement, status and the in-flight job stay as they were.
    assert (body["column"], body["position"], body["status"]) == (column, 3, status)
    assert body["current_job_id"] == str(job_id)
    assert _links(client, card["id"]) == (["D2"], ["RNF-02"])
    record = [r for r in caplog.records if getattr(r, "event", None) == "card_refs_updated"][-1]
    assert (record.card_id, record.isolated, record.decision_count, record.requirement_count) == (
        card["id"],
        True,
        1,
        1,
    )


def test_isolated_links_edit_alone_clears_with_an_empty_list(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(
        client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"], requirement_refs=["RF-01"]
    )

    response = _patch(client, card["id"], decision_keys=[])

    assert response.status_code == 200, response.text
    assert _links(client, card["id"]) == ([], ["RF-01"])


def test_isolated_links_edit_does_not_touch_the_running_job_or_queue(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    card = _refs_card(client, project_id, epic["id"])
    other = _refs_card(client, project_id, epic["id"], title="Next")
    _set_card(card["id"], column="doing", status=CardStatus.RUNNING, current_job_id=uuid.uuid4(), position=1)
    _set_card(other["id"], column="doing", status=CardStatus.QUEUED, position=2)

    assert _patch(client, card["id"], decision_keys=["D1"]).status_code == 200

    async def work(session: AsyncSession) -> tuple[Any, ...]:
        rows = await session.execute(
            select(TaskCard.id, TaskCard.column, TaskCard.status, TaskCard.position, func.count(AgentRun.id))
            .outerjoin(AgentRun, AgentRun.card_id == TaskCard.id)
            .where(TaskCard.id.in_([uuid.UUID(card["id"]), uuid.UUID(other["id"])]))
            .group_by(TaskCard.id)
            .order_by(TaskCard.position)
        )
        return tuple(tuple(row)[1:4] for row in rows)

    assert run_db(work) == (("doing", CardStatus.RUNNING, 1), ("doing", CardStatus.QUEUED, 2))


def test_isolated_links_edit_is_refused_on_archived_cards_and_epics(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    archived_card = _refs_card(client, project_id, epic["id"], decision_keys=["D1"])
    _set_card(archived_card["id"], column="production", status=CardStatus.SUCCESS, is_archived=True)
    completed = _refs_epic(client, project_id)
    on_completed = _refs_card(client, project_id, completed["id"], decision_keys=["D1"])
    _set_epic_status(completed["id"], EpicStatus.COMPLETED)
    archived = _refs_epic(client, project_id)
    on_archived = _refs_card(client, project_id, archived["id"], decision_keys=["D1"])
    _archive_epic(client, project_id, archived["id"])
    standalone = _create(client, project_id)

    results = [
        (_patch(client, card["id"], decision_keys=["D2"]), code)
        for card, code in [
            (archived_card, "card_not_editable"),
            (on_completed, "epic_state"),
            (on_archived, "epic_archived"),
            (standalone, "card_not_editable"),
        ]
    ]

    for response, code in results:
        assert (response.status_code, response.json()["code"]) == (409, code), response.text
    assert _links(client, on_completed["id"]) == (["D1"], [])
    assert _links(client, on_archived["id"]) == (["D1"], [])


def test_isolated_links_edit_is_refused_on_the_epic_controller_card(client: TestClient) -> None:
    epic = _refs_epic(client, _project(client))

    response = _patch(client, epic["cards"][0]["id"], decision_keys=["D1"])

    assert (response.status_code, response.json()["code"]) == (409, "card_not_editable")


def test_isolated_links_edit_validates_only_the_added_keys(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    card = _refs_card(client, project_id, epic["id"])
    # D3 was removed after the link, and a free citation sits among the requirements (agent-generated card).
    _set_card(
        card["id"], decision_keys=["D1", "D3"], requirement_refs=["O usuário entra com GitHub", "RF-01"], column="doing"
    )

    kept = _patch(client, card["id"], decision_keys=["D1", "D2", "D3"], requirement_refs=["o usuário entra com github"])
    assert kept.status_code == 200, kept.text
    # The removed D3 stays as history and the citation keeps the form it was written in.
    assert _links(client, card["id"]) == (["D1", "D2", "D3"], ["O usuário entra com GitHub"])

    refused = _patch(client, card["id"], decision_keys=["D1", "D2", "D3", "D9"])
    assert (refused.status_code, refused.json()["code"]) == (422, "unknown_decision")
    assert _links(client, card["id"]) == (["D1", "D2", "D3"], ["O usuário entra com GitHub"])

    dropped = _patch(client, card["id"], decision_keys=["D1"])
    assert dropped.status_code == 200, dropped.text
    assert _links(client, card["id"])[0] == ["D1"]

    readded = _patch(client, card["id"], decision_keys=["D1", "D3"])
    assert (readded.status_code, readded.json()["code"]) == (422, "unknown_decision")


def test_isolated_links_edit_refuses_requirements_outside_the_prd(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"], requirement_refs=["RF-01"])

    response = _patch(client, card["id"], requirement_refs=["RF-01", "RF-77"])

    assert (response.status_code, response.json()["code"]) == (422, "unknown_requirement")
    assert _links(client, card["id"]) == ([], ["RF-01"])


@pytest.mark.parametrize("state", [{"column": "doing"}, {"status": CardStatus.RUNNING}, {"is_archived": True}])
def test_mixed_payload_with_links_outside_the_backlog_applies_nothing(
    client: TestClient, state: dict[str, Any]
) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"])
    _set_card(card["id"], **state)

    response = _patch(client, card["id"], title="Renamed", decision_keys=["D2"], requirement_refs=["RF-01"])

    assert (response.status_code, response.json()["code"]) == (409, "card_not_editable")
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["title"], stored["decision_keys"], stored["requirement_refs"]) == (card["title"], ["D1"], [])


def test_mixed_payload_with_invalid_links_in_the_backlog_applies_nothing(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"])

    response = _patch(client, card["id"], title="Renamed", decision_keys=["D2", "D9"])

    assert (response.status_code, response.json()["code"]) == (422, "unknown_decision")
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["title"], stored["decision_keys"]) == (card["title"], ["D1"])


def test_mixed_payload_with_links_in_the_backlog_saves_everything(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"])

    response = _patch(client, card["id"], title="Renamed", decision_keys=["D2"], requirement_refs=["US-05"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["title"], body["decision_keys"], body["requirement_refs"]) == ("Renamed", ["D2"], ["US-05"])


def test_switching_the_epic_clears_the_previous_links(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    card = _refs_card(client, project_id, epic["id"], decision_keys=["D1"], requirement_refs=["RF-01"])
    other = _epic(client, project_id, title="Other")

    response = _patch(client, card["id"], epic_id=other["id"])

    assert response.status_code == 200, response.text
    assert (response.json()["decision_keys"], response.json()["requirement_refs"]) == ([], [])
    assert _links(client, card["id"]) == ([], [])


def test_removing_the_epic_clears_the_links(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(
        client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"], requirement_refs=["RF-01"]
    )

    response = _patch(client, card["id"], epic_id=None)

    assert response.status_code == 200, response.text
    assert (response.json()["epic_id"], response.json()["decision_keys"]) == (None, [])
    assert _links(client, card["id"]) == ([], [])


def test_switching_the_epic_with_new_links_validates_them_against_the_new_epic(client: TestClient) -> None:
    project_id = _project(client)
    epic = _refs_epic(client, project_id)
    card = _refs_card(client, project_id, epic["id"], decision_keys=["D1"])
    other = _refs_epic(client, project_id)

    # D1 was linked to the former epic: against the new one it is a new link, valid here too.
    ok = _patch(client, card["id"], epic_id=other["id"], decision_keys=["D2"])
    assert ok.status_code == 200, ok.text
    assert _links(client, card["id"]) == (["D2"], [])

    refused = _patch(client, card["id"], epic_id=epic["id"], decision_keys=["D3"])
    assert (refused.status_code, refused.json()["code"]) == (422, "unknown_decision")
    assert _links(client, card["id"]) == (["D2"], [])


def test_links_with_the_epic_removed_in_the_same_request_are_refused(client: TestClient) -> None:
    project_id = _project(client)
    card = _refs_card(client, project_id, _refs_epic(client, project_id)["id"], decision_keys=["D1"])

    response = _patch(client, card["id"], epic_id=None, decision_keys=["D2"])

    assert response.status_code == 422, response.text
    assert client.get(f"{API}/cards/{card['id']}").json()["epic_id"] == card["epic_id"]
    assert _links(client, card["id"]) == (["D1"], [])
