import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, EpicStatus
from app.models.mixins import utcnow
from tests.conftest import ADMIN_LOGIN, default_board, make_epic, make_epic_cards, make_project, run_db, set_card


def _base(project_id: str, epic: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project_id}/epics/{epic['id']}"


def test_new_epic_has_its_prd_approved_by_the_creator(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"], prd="# PRD")
    assert epic["status"] == "planning"
    assert epic["prd"] == "# PRD"
    assert epic["prd_approved_at"] is not None
    assert epic["prd_approved_by"] == ADMIN_LOGIN
    assert epic["product_in_review"] is False
    assert epic["technical_revision"] == 0
    assert epic["decisions"] == [] and epic["open_round"] is None
    assert epic["target_board_id"] == default_board(client, project["id"])["id"]
    assert epic["cards_total"] == 0 and epic["cards_done"] == 0 and len(epic["cards"]) == 1
    controller = epic["cards"][0]
    assert controller["type"] == "epic"
    assert controller["title"] == epic["title"]
    assert controller["description"] == epic["objective"]
    assert controller["column"] == "backlog"
    assert controller["status"] == "idle"
    assert controller["agentic_execution"] is False
    assert controller["board_id"] == epic["target_board_id"]
    # Controller card stays visible on the board and in /epics/{id}/cards, while progress ignores it.
    listed = client.get(f"/api/v1/projects/{project['id']}/epics").json()
    assert listed[0]["cards_total"] == 0 and listed[0]["cards_done"] == 0
    progress = client.get(f"{_base(project['id'], epic)}/progress").json()
    assert progress == {"total": 0, "done": 0, "by_column": [], "by_repository": []}
    board_cards = client.get(f"/api/v1/projects/{project['id']}/board").json()
    assert [c["id"] for c in board_cards] == [controller["id"]]
    epic_cards = client.get(f"/api/v1/epics/{epic['id']}/cards").json()
    assert [c["id"] for c in epic_cards] == [controller["id"]]


def test_list_epics_and_project_scoping(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    other = make_project(client, name="Other")
    listed = client.get(f"/api/v1/projects/{project['id']}/epics").json()
    assert [e["id"] for e in listed] == [epic["id"]]
    assert client.get(f"/api/v1/projects/{other['id']}/epics/{epic['id']}").status_code == 404
    assert client.get(f"/api/v1/projects/{project['id']}/epics/archived").json() == []


def test_listed_epics_expose_the_product_in_review(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])

    async def reopen_product(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.product_review_at = utcnow()

    run_db(reopen_product)
    listed = client.get(f"/api/v1/projects/{project['id']}/epics").json()
    assert listed[0]["product_in_review"] is True


def test_prd_is_editable_only_while_planning(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    base = _base(project["id"], epic)
    updated = client.patch(base, json={"prd": "# New PRD", "title": "Auth 2"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["prd"] == "# New PRD" and updated.json()["title"] == "Auth 2"

    async def execute(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.status = EpicStatus.EXECUTING

    run_db(execute)
    refused = client.patch(base, json={"prd": "late"})
    assert refused.status_code == 409 and refused.json()["code"] == "epic_state"
    # Title and objective stay editable.
    assert client.patch(base, json={"objective": "Faster login"}).status_code == 200


def test_epic_cards_on_any_board_and_progress(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    epic = make_epic(client, pid)
    other_board = client.post(f"/api/v1/projects/{pid}/boards", json={"name": "Specs", "prefix": "SPEC"}).json()
    default = default_board(client, pid)
    first, second = make_epic_cards(client, pid, epic["id"], ["Model", "Endpoint"])
    (third,) = make_epic_cards(client, pid, epic["id"], ["ADR"], board_id=other_board["id"])
    assert third["board_id"] == other_board["id"] and third["epic_id"] == epic["id"]
    assert first["epic_title"] == "Auth"
    set_card(first["id"], is_archived=True, column="production")
    set_card(second["id"], column="doing")

    progress = client.get(f"{_base(pid, epic)}/progress").json()
    assert progress["total"] == 3 and progress["done"] == 1
    by_column = {(c["board_id"], c["column"]): c for c in progress["by_column"]}
    assert (default["id"], "backlog") not in by_column
    assert by_column[(default["id"], "doing")]["count"] == 1
    assert by_column[(default["id"], "doing")]["column_name"] == "Doing"
    assert by_column[(other_board["id"], "backlog")]["count"] == 1

    summary = client.get(f"/api/v1/projects/{pid}/epics").json()[0]
    assert summary["cards_total"] == 3 and summary["cards_done"] == 1
    detail = client.get(_base(pid, epic)).json()
    assert detail["cards_total"] == 3 and detail["cards_done"] == 1
    assert any(c["type"] == "epic" for c in detail["cards"])


def test_board_filters_cards_by_epic(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    epic = make_epic(client, pid)
    make_epic_cards(client, pid, epic["id"], ["Epic card"])
    client.post(f"/api/v1/projects/{pid}/cards", json={"title": "Standalone"})
    filtered = client.get(f"/api/v1/projects/{pid}/board", params={"epic_id": epic["id"]}).json()
    assert [c["title"] for c in filtered if c["type"] != "epic"] == ["Epic card"]
    standalone = client.get(f"/api/v1/projects/{pid}/board", params={"standalone": True}).json()
    assert [c["title"] for c in standalone] == ["Standalone"]
    cards = client.get(f"/api/v1/epics/{epic['id']}/cards").json()
    assert [c["title"] for c in cards if c["type"] != "epic"] == ["Epic card"]


def test_epic_routes_of_the_removed_delivery_flow_are_gone(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    assert client.get(f"/api/v1/projects/{pid}/deliveries").status_code == 404
    assert client.get(f"/api/v1/projects/{pid}/phases").status_code == 404
    pipeline = client.get(f"/api/v1/projects/{pid}/pipeline").json()
    assert set(pipeline) == {"discover", "technical", "card_generation"}


def test_reconfirmed_prd_keeps_one_epic_with_its_cards(client: TestClient) -> None:
    from tests.conftest import runner_online
    from tests.test_epic_technical import NEW_PRD, approve, confirm, refined_epic, reopen_product

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
    assert approve(client, epic).status_code == 200
    cards = make_epic_cards(client, project["id"], epic["id"], ["Login"])
    idea_id = reopen_product(epic)
    with runner_online(client, project):
        assert confirm(client, idea_id).status_code == 201

    listed = client.get(f"/api/v1/projects/{project['id']}/epics").json()
    assert [(e["id"], e["title"]) for e in listed] == [(epic["id"], NEW_PRD["title"])]
    body = client.get(_base(project["id"], epic)).json()
    # The cards already generated stay with the epic; only the technical epic is archived.
    assert [c["id"] for c in body["cards"] if c["type"] != "epic"] == [cards[0]["id"]] and body["decisions"] == []
    assert sum(1 for c in body["cards"] if c["type"] == "epic") == 1


def test_create_epic_with_board_id_and_ws_events_and_no_sync(client: TestClient) -> None:
    from tests.conftest import runner_online, sync_runner

    project = make_project(client)
    pid = project["id"]
    other_board = client.post(f"/api/v1/projects/{pid}/boards", json={"name": "Specs", "prefix": "SPEC"}).json()
    other_project = make_project(client, name="Other")
    other_project_board = default_board(client, other_project["id"])

    with (
        runner_online(client, project) as runner,
        client.websocket_connect(f"/ws/clients?project_id={pid}") as browser,
    ):
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        res = client.post(
            f"/api/v1/projects/{pid}/epics",
            json={"title": "Auth", "objective": "Login flow", "prd": "# PRD", "board_id": other_board["id"]},
        )
        assert res.status_code == 201, res.text
        epic = res.json()
        assert epic["target_board_id"] == other_board["id"]
        assert len(epic["cards"]) == 1
        card = epic["cards"][0]
        assert card["type"] == "epic"
        assert card["board_id"] == other_board["id"]
        assert card["column"] == "backlog"
        assert card["status"] == "idle"
        assert card["agentic_execution"] is False
        assert card["title"] == "Auth"
        assert card["description"] == "Login flow"

        # The runner coming online also broadcasts a RUNNER_STATUS, which can race the browser connect
        # (`on_runner_online` vs. `add_client`); it is unrelated to the epic creation, so ignore it and
        # assert only the two events the creation emits.
        events: set[str] = set()
        while not {"EPIC_UPDATED", "CARD_UPDATED"} <= events:
            kind = browser.receive_json()["type"]
            if kind != "RUNNER_STATUS":
                events.add(kind)
        assert events == {"EPIC_UPDATED", "CARD_UPDATED"}

        # No JOB_DISPATCH sent to runner (controller card is idle, not triggered).
        assert all(m["type"] != "JOB_DISPATCH" for m in sync_runner(runner))

    # D4: editing epic title/objective does not sync to the controller card.
    patched = client.patch(
        _base(pid, epic),
        json={"title": "Auth renamed", "objective": "Updated objective"},
    )
    assert patched.status_code == 200
    card_after = [c for c in patched.json()["cards"] if c["type"] == "epic"][0]
    assert card_after["title"] == "Auth"
    assert card_after["description"] == "Login flow"

    # Invalid or cross-project board_id returns 404.
    assert (
        client.post(
            f"/api/v1/projects/{pid}/epics",
            json={"title": "Bad", "board_id": str(uuid.uuid4())},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/projects/{pid}/epics",
            json={"title": "Cross", "board_id": other_project_board["id"]},
        ).status_code
        == 404
    )


# ---------- pending confirmation flags (AD-507) ----------


def test_pending_flags_follow_the_additive_complement_close(client: TestClient) -> None:
    from tests.conftest import runner_online
    from tests.test_epic_technical import approved_complement, close_with, new_decision

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = approved_complement(client, project, runner)
        opened = client.get(_base(project["id"], epic)).json()
        assert (opened["complement_open"], opened["pending_confirmation"]) == (True, False)
        assert not any(d["pending"] for d in opened["decisions"])
        body = close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [new_decision("Nova")]})
    assert (body["complement_open"], body["pending_confirmation"]) == (False, True)
    assert {d["key"]: d["pending"] for d in body["decisions"]} == {"D1": False, "D2": False, "D3": False, "D4": True}
