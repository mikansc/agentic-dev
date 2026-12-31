"""Finalized cards listing (UC041, D2-D5, D13)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProjectRepository, TaskCard, User
from tests.conftest import default_board, login_as, make_epic, make_project, make_user, run_db, set_card

API = "/api/v1"


def _project(client: TestClient, **overrides: Any) -> str:
    return str(make_project(client, **overrides)["id"])


def _create(client: TestClient, project_id: str, title: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": title, **body})
    assert response.status_code == 201, response.text
    return response.json()


def _archive(card_id: str, archived_at: datetime, **fields: Any) -> None:
    set_card(card_id, is_archived=True, archived_at=archived_at, **fields)


def _archive_epic(client: TestClient, project_id: str, epic_id: str) -> None:
    response = client.post(
        f"{API}/projects/{project_id}/epics/{epic_id}/archive", json={"reason": "Done"}
    )
    assert response.status_code == 200, response.text


def _list(client: TestClient, project_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/projects/{project_id}/cards/archived", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _seed_archived(
    project_id: str, board_id: str, rows: list[dict[str, Any]]
) -> list[uuid.UUID]:
    """Inserts archived cards straight in the DB, for volume and exact timestamp cases."""

    async def work(session: AsyncSession) -> list[uuid.UUID]:
        board_uuid = uuid.UUID(board_id)
        current = await session.scalar(
            select(func.max(TaskCard.number)).where(TaskCard.board_id == board_uuid)
        )
        number = (current or 0) + 1
        # Every non-controller card targets one of the project's repositories (D7).
        repository_id = await session.scalar(
            select(ProjectRepository.id).where(ProjectRepository.project_id == uuid.UUID(project_id)).limit(1)
        )
        cards: list[TaskCard] = []
        for row in rows:
            card = TaskCard(
                project_id=uuid.UUID(project_id),
                board_id=board_uuid,
                repository_id=repository_id,
                number=number,
                column="production",
                title=row["title"],
                is_archived=True,
                archived_at=row["archived_at"],
                epic_id=row.get("epic_id"),
                requested_by_id=row.get("requested_by_id"),
            )
            number += 1
            session.add(card)
            cards.append(card)
        await session.flush()
        return [card.id for card in cards]

    return run_db(work)


def _filters(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/projects/{project_id}/cards/archived/filters")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _set_user_name(user_id: uuid.UUID, name: str | None) -> None:
    async def work(session: AsyncSession) -> None:
        user = await session.get(User, user_id)
        assert user is not None
        user.name = name

    run_db(work)


def test_lists_only_archived_cards_of_the_project_across_boards_and_epics(client: TestClient) -> None:
    project_id = _project(client)
    other_project_id = _project(client, name="Other")
    board_response = client.post(
        f"{API}/projects/{project_id}/boards", json={"name": "Ops", "prefix": "OPS"}
    )
    assert board_response.status_code == 201, board_response.text
    board = board_response.json()
    active_epic = make_epic(client, project_id, title="Epico ativo")
    archived_epic = make_epic(client, project_id, title="Epico arquivado")
    requester = make_user(github_login="octocat", email="secret@example.com")

    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    standalone = _create(client, project_id, "Avulso")
    _archive(standalone["id"], at, requested_by_id=requester.id)
    on_other_board = _create(client, project_id, "Outro quadro", board_id=board["id"])
    _archive(on_other_board["id"], at)
    active_epic_card = _create(client, project_id, "Do epico ativo", epic_id=active_epic["id"])
    _archive(active_epic_card["id"], at)
    archived_epic_card = _create(client, project_id, "Do epico arquivado", epic_id=archived_epic["id"])
    _archive_epic(client, project_id, archived_epic["id"])
    _archive(archived_epic_card["id"], at)
    unarchived = _create(client, project_id, "Nao arquivado")
    other_project_card = _create(client, other_project_id, "De outro projeto")
    _archive(other_project_card["id"], at)

    page = _list(client, project_id)
    by_id = {item["id"]: item for item in page["items"]}

    assert set(by_id) == {
        standalone["id"],
        on_other_board["id"],
        active_epic_card["id"],
        archived_epic_card["id"],
    }
    assert unarchived["id"] not in by_id
    assert other_project_card["id"] not in by_id
    assert page["total"] == 4
    assert page["next_offset"] is None
    assert all(item["is_archived"] for item in page["items"])
    assert by_id[standalone["id"]]["epic_title"] is None
    assert by_id[active_epic_card["id"]]["epic_title"] == "Epico ativo"
    assert by_id[archived_epic_card["id"]]["epic_title"] == "Epico arquivado"
    requester_read = by_id[standalone["id"]]["requested_by"]
    assert requester_read == {"id": str(requester.id), "name": "octocat"}
    assert "email" not in requester_read


def test_default_limit_is_30_and_pagination_reports_total_and_next_offset(client: TestClient) -> None:
    project_id = _project(client)
    board_id = default_board(client, project_id)["id"]
    base = datetime(2026, 1, 10, 12, tzinfo=UTC)
    ids = _seed_archived(
        project_id,
        board_id,
        [{"title": f"Card {i:02d}", "archived_at": base.replace(minute=i)} for i in range(31)],
    )

    first = _list(client, project_id)
    assert first["total"] == 31
    assert len(first["items"]) == 30
    assert first["next_offset"] == 30

    second = _list(client, project_id, offset=30)
    assert second["total"] == 31
    assert len(second["items"]) == 1
    assert second["next_offset"] is None

    seen = [item["id"] for item in first["items"] + second["items"]]
    assert len(seen) == 31 and set(seen) == {str(card_id) for card_id in ids}
    # Newest archive first, deterministic by id on equal timestamps.
    assert seen[0] == str(ids[-1])


def test_pagination_breaks_archived_at_ties_by_id_without_gaps_or_duplicates(client: TestClient) -> None:
    project_id = _project(client)
    board_id = default_board(client, project_id)["id"]
    base = datetime(2026, 2, 1, 12, tzinfo=UTC)
    times = [base, base, base, base.replace(second=1), base.replace(second=59)]
    rows = [{"title": f"Card {i}", "archived_at": times[i]} for i in range(len(times))]
    ids = _seed_archived(project_id, board_id, rows)
    expected = [
        str(card_id)
        for card_id, _ in sorted(
            zip(ids, times, strict=True), key=lambda pair: (pair[1], pair[0]), reverse=True
        )
    ]

    collected: list[str] = []
    offset = 0
    while offset is not None:
        page = _list(client, project_id, limit=2, offset=offset)
        assert page["total"] == len(rows)
        collected.extend(item["id"] for item in page["items"])
        offset = page["next_offset"]

    assert collected == expected
    assert len(collected) == len(set(collected)) == len(rows)


@pytest.mark.parametrize(("params", "expected"), [({"limit": 0}, 422), ({"limit": 101}, 422), ({"offset": -1}, 422)])
def test_limit_and_offset_are_validated(client: TestClient, params: dict[str, int], expected: int) -> None:
    project_id = _project(client)
    response = client.get(f"{API}/projects/{project_id}/cards/archived", params=params)
    assert response.status_code == expected


@pytest.mark.parametrize(
    ("query", "expected_titles"),
    [
        ("acao", {"Ação de Cobrança", "Acao de Cobranca"}),
        ("AÇÃO", {"Ação de Cobrança", "Acao de Cobranca"}),
        ("cobranca", {"Ação de Cobrança", "Acao de Cobranca"}),
        ("Acao de Cobranca", {"Ação de Cobrança", "Acao de Cobranca"}),
    ],
)
def test_q_matches_title_ignoring_case_and_accents(
    client: TestClient, query: str, expected_titles: set[str]
) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    for title in ("Ação de Cobrança", "Acao de Cobranca", "Outro assunto"):
        _archive(_create(client, project_id, title)["id"], at)

    page = _list(client, project_id, q=query)
    assert {item["title"] for item in page["items"]} == expected_titles
    assert page["total"] == len(expected_titles)


def test_q_matches_letters_outside_the_fold_map_only_exactly(client: TestClient) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    for title in ("Ømega", "Omega"):
        _archive(_create(client, project_id, title)["id"], at)

    exact = _list(client, project_id, q="Ømega")
    assert [item["title"] for item in exact["items"]] == ["Ømega"]

    # `ø` is outside the explicit map on both SQL and Python, so case does not fold either side.
    lowered = _list(client, project_id, q="ømega")
    assert lowered["items"] == []


def test_q_matches_exact_card_key_ignoring_case(client: TestClient) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    card = _create(client, project_id, "Sem relacao com a chave")
    _archive(card["id"], at)

    page = _list(client, project_id, q=card["key"].lower())
    assert [item["id"] for item in page["items"]] == [card["id"]]

    partial = _list(client, project_id, q=card["key"].lower()[:-1])
    assert partial["items"] == []


def test_q_treats_percent_and_underscore_literally(client: TestClient) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    for title in ("100% pronto", "1000 pronto", "a_b", "axb"):
        _archive(_create(client, project_id, title)["id"], at)

    percent = _list(client, project_id, q="100%")
    assert [item["title"] for item in percent["items"]] == ["100% pronto"]

    underscore = _list(client, project_id, q="a_b")
    assert [item["title"] for item in underscore["items"]] == ["a_b"]


@pytest.mark.parametrize("query", ["", "   "])
def test_blank_q_does_not_filter(client: TestClient, query: str) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    for title in ("Primeiro", "Segundo"):
        _archive(_create(client, project_id, title)["id"], at)

    assert _list(client, project_id, q=query)["total"] == 2


def test_from_and_to_are_inclusive_local_days_in_the_given_timezone(client: TestClient) -> None:
    project_id = _project(client)
    board_id = default_board(client, project_id)["id"]
    # America/Sao_Paulo is UTC-3: local 2026-01-10 is [2026-01-10T03:00Z, 2026-01-11T03:00Z).
    before = datetime(2026, 1, 10, 2, 59, 59, 999999, tzinfo=UTC)
    start = datetime(2026, 1, 10, 3, 0, 0, tzinfo=UTC)
    end = datetime(2026, 1, 11, 2, 59, 59, 999999, tzinfo=UTC)
    after = datetime(2026, 1, 11, 3, 0, 0, tzinfo=UTC)
    ids = _seed_archived(
        project_id,
        board_id,
        [
            {"title": "before", "archived_at": before},
            {"title": "start", "archived_at": start},
            {"title": "end", "archived_at": end},
            {"title": "after", "archived_at": after},
        ],
    )

    both = _list(client, project_id, **{"from": "2026-01-10", "to": "2026-01-10"}, tz="America/Sao_Paulo")
    assert {item["id"] for item in both["items"]} == {str(ids[1]), str(ids[2])}

    from_only = _list(client, project_id, **{"from": "2026-01-10"}, tz="America/Sao_Paulo")
    assert {item["id"] for item in from_only["items"]} == {str(ids[1]), str(ids[2]), str(ids[3])}

    to_only = _list(client, project_id, **{"to": "2026-01-10"}, tz="America/Sao_Paulo")
    assert {item["id"] for item in to_only["items"]} == {str(ids[0]), str(ids[1]), str(ids[2])}


def test_local_day_range_handles_dst_transition(client: TestClient) -> None:
    project_id = _project(client)
    board_id = default_board(client, project_id)["id"]
    # 2026-03-08 in America/New_York is 23 hours long: [05:00Z, 2026-03-09T04:00Z).
    ids = _seed_archived(
        project_id,
        board_id,
        [
            {"title": "inicio", "archived_at": datetime(2026, 3, 8, 5, 0, tzinfo=UTC)},
            {"title": "fim", "archived_at": datetime(2026, 3, 9, 3, 59, 59, tzinfo=UTC)},
            {"title": "depois", "archived_at": datetime(2026, 3, 9, 4, 0, tzinfo=UTC)},
        ],
    )
    page = _list(client, project_id, **{"from": "2026-03-08", "to": "2026-03-08"}, tz="America/New_York")
    assert {item["id"] for item in page["items"]} == {str(ids[0]), str(ids[1])}


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-01-10"},
        {"to": "2026-01-10"},
        {"from": "2026-01-10", "tz": "Mars/Olympus"},
        {"from": "not-a-date", "tz": "UTC"},
        {"from": "2026-01-11", "to": "2026-01-10", "tz": "UTC"},
        {"tz": "Not/AZone"},
    ],
)
def test_invalid_period_or_timezone_is_422(client: TestClient, params: dict[str, str]) -> None:
    project_id = _project(client)
    response = client.get(f"{API}/projects/{project_id}/cards/archived", params=params)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "params",
    [
        {"to": "9999-12-31", "tz": "UTC"},
        {"from": "0001-01-01", "tz": "Asia/Tokyo"},
    ],
)
def test_out_of_range_dates_are_422(client: TestClient, params: dict[str, str]) -> None:
    project_id = _project(client)
    response = client.get(f"{API}/projects/{project_id}/cards/archived", params=params)
    assert response.status_code == 422, response.text


def test_epic_and_requester_filters_accept_uuid_and_none(client: TestClient) -> None:
    project_id = _project(client)
    epic_one = make_epic(client, project_id, title="Um")
    epic_two = make_epic(client, project_id, title="Dois")
    first_user = make_user(github_login="first")
    second_user = make_user(github_login="second")
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)

    standalone = _create(client, project_id, "Avulso")
    _archive(standalone["id"], at, requested_by_id=first_user.id)
    one = _create(client, project_id, "Do um", epic_id=epic_one["id"])
    _archive(one["id"], at, requested_by_id=first_user.id)
    two = _create(client, project_id, "Do dois", epic_id=epic_two["id"])
    _archive(two["id"], at, requested_by_id=second_user.id)
    without_requester = _create(client, project_id, "Sem solicitante")
    _archive(without_requester["id"], at)

    by_epic = _list(client, project_id, epic_id=epic_one["id"])
    assert [item["id"] for item in by_epic["items"]] == [one["id"]]
    no_epic = _list(client, project_id, epic_id="none")
    assert {item["id"] for item in no_epic["items"]} == {standalone["id"], without_requester["id"]}

    by_requester = _list(client, project_id, requested_by_id=first_user.id)
    assert {item["id"] for item in by_requester["items"]} == {standalone["id"], one["id"]}
    unrequested = _list(client, project_id, requested_by_id="none")
    assert [item["id"] for item in unrequested["items"]] == [without_requester["id"]]
    assert unrequested["total"] == 1


def test_well_formed_nonexistent_uuid_filters_return_an_empty_page(client: TestClient) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    _archive(_create(client, project_id, "Avulso")["id"], at, requested_by_id=make_user().id)

    missing = uuid.uuid4()
    for params in ({"epic_id": str(missing)}, {"requested_by_id": str(missing)}):
        assert _list(client, project_id, **params) == {"items": [], "total": 0, "next_offset": None}


@pytest.mark.parametrize("params", [{"epic_id": "not-a-uuid"}, {"requested_by_id": "not-a-uuid"}])
def test_malformed_uuid_filters_are_422(client: TestClient, params: dict[str, str]) -> None:
    project_id = _project(client)
    response = client.get(f"{API}/projects/{project_id}/cards/archived", params=params)
    assert response.status_code == 422, response.text


def test_filters_combine_with_search_period_and_pagination(client: TestClient) -> None:
    project_id = _project(client)
    epic = make_epic(client, project_id, title="Epico")
    requester = make_user(github_login="combined")
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)

    matching = _create(client, project_id, "Ação combinada", epic_id=epic["id"])
    _archive(matching["id"], at, requested_by_id=requester.id)
    other_user = _create(client, project_id, "Ação combinada", epic_id=epic["id"])
    _archive(other_user["id"], at, requested_by_id=make_user().id)
    other_epic = _create(client, project_id, "Ação combinada", epic_id=make_epic(client, project_id, title="Outro")["id"])
    _archive(other_epic["id"], at, requested_by_id=requester.id)
    other_day = _create(client, project_id, "Ação combinada", epic_id=epic["id"])
    _archive(other_day["id"], datetime(2026, 1, 12, 12, tzinfo=UTC), requested_by_id=requester.id)

    page = _list(
        client,
        project_id,
        q="acao",
        epic_id=epic["id"],
        requested_by_id=requester.id,
        **{"from": "2026-01-10", "to": "2026-01-10"},
        tz="UTC",
        limit=10,
        offset=0,
    )
    assert [item["id"] for item in page["items"]] == [matching["id"]]
    assert page["total"] == 1


def test_unknown_project_is_404(client: TestClient) -> None:
    response = client.get(f"{API}/projects/{uuid.uuid4()}/cards/archived")
    assert response.status_code == 404, response.text


def test_member_can_list_archived_cards(client: TestClient, login_as: Any) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    card = _create(client, project_id, "Finalizado")
    _archive(card["id"], at)

    member_client, _ = login_as(role="member")
    response = member_client.get(f"{API}/projects/{project_id}/cards/archived")
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == [card["id"]]

def test_filters_lists_only_epics_with_archived_cards_active_first_by_title(
    client: TestClient,
) -> None:
    project_id = _project(client)
    other_project_id = _project(client, name="Other")
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    active_zebra = make_epic(client, project_id, title="Zebra")
    active_alfa = make_epic(client, project_id, title="Alfa")
    archived_bbb = make_epic(client, project_id, title="Bbb")
    archived_aaa = make_epic(client, project_id, title="Aaa")
    without_archived = make_epic(client, project_id, title="Sem arquivados")
    other_epic = make_epic(client, other_project_id, title="Outro projeto")

    for epic in (active_zebra, active_alfa, archived_bbb, archived_aaa):
        card = _create(client, project_id, f"Card {epic['title']}", epic_id=epic["id"])
        _archive(card["id"], at)
    _create(client, project_id, "Ativo sem arquivar", epic_id=without_archived["id"])
    other_card = _create(client, other_project_id, "Outro", epic_id=other_epic["id"])
    _archive(other_card["id"], at)
    _archive_epic(client, project_id, archived_bbb["id"])
    _archive_epic(client, project_id, archived_aaa["id"])

    epics = _filters(client, project_id)["epics"]
    assert [epic["title"] for epic in epics] == ["Alfa", "Zebra", "Aaa", "Bbb"]
    assert [epic["archived"] for epic in epics] == [False, False, True, True]
    assert all(set(epic) == {"id", "title", "archived"} for epic in epics)
    assert {epic["id"] for epic in epics} == {
        active_zebra["id"],
        active_alfa["id"],
        archived_bbb["id"],
        archived_aaa["id"],
    }


def test_filters_requesters_are_distinct_ordered_by_label_and_never_email(
    client: TestClient,
) -> None:
    project_id = _project(client)
    other_project_id = _project(client, name="Other")
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    ana = make_user(github_login="ana-login", email="ana-secret@example.com")
    bruno = make_user(github_login="aaa-login", email="bruno-secret@example.com")
    _set_user_name(bruno.id, "Bruno")
    carla = make_user(github_login="zzz-login", email="carla-secret@example.com")
    _set_user_name(carla.id, "Carla")
    zelia = make_user(github_login="aaa-first", email="zelia-secret@example.com")
    _set_user_name(zelia.id, "Zélia")
    active_only = make_user(github_login="ativo", email="ativo-secret@example.com")
    other_user = make_user(github_login="outro", email="outro-secret@example.com")

    for requester in (zelia, bruno, ana, carla, bruno):
        card = _create(client, project_id, f"Card de {requester.id}")
        _archive(card["id"], at, requested_by_id=requester.id)
    active_card = _create(client, project_id, "Ativo")
    set_card(active_card["id"], requested_by_id=active_only.id)
    other_card = _create(client, other_project_id, "Outro projeto")
    _archive(other_card["id"], at, requested_by_id=other_user.id)
    unrequested = _create(client, project_id, "Sem solicitante")
    _archive(unrequested["id"], at)

    response = client.get(f"{API}/projects/{project_id}/cards/archived/filters")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["requesters"] == [
        {"id": str(ana.id), "name": "ana-login"},
        {"id": str(bruno.id), "name": "Bruno"},
        {"id": str(carla.id), "name": "Carla"},
        {"id": str(zelia.id), "name": "Zélia"},
    ]
    assert all(set(requester) == {"id", "name"} for requester in payload["requesters"])
    assert "secret@example.com" not in response.text
    assert payload["has_unrequested"] is True


def test_filters_has_unrequested_considers_only_archived_cards(client: TestClient) -> None:
    project_with = _project(client)
    project_without = _project(client, name="Com solicitante")
    requester = make_user(github_login="requester")
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)

    unrequested = _create(client, project_with, "Sem solicitante")
    _archive(unrequested["id"], at)
    requested = _create(client, project_without, "Com solicitante")
    _archive(requested["id"], at, requested_by_id=requester.id)
    _create(client, project_without, "Ativo sem solicitante")

    assert _filters(client, project_with)["has_unrequested"] is True
    assert _filters(client, project_without)["has_unrequested"] is False


def test_filters_are_empty_when_the_project_has_no_archived_cards(client: TestClient) -> None:
    project_id = _project(client)
    _create(client, project_id, "Ainda ativo")
    assert _filters(client, project_id) == {"epics": [], "requesters": [], "has_unrequested": False}


def test_filters_unknown_project_is_404(client: TestClient) -> None:
    response = client.get(f"{API}/projects/{uuid.uuid4()}/cards/archived/filters")
    assert response.status_code == 404, response.text


def test_member_can_read_archived_card_filters(client: TestClient, login_as: Any) -> None:
    project_id = _project(client)
    at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    card = _create(client, project_id, "Finalizado")
    _archive(card["id"], at)

    member_client, _ = login_as(role="member")
    response = member_client.get(f"{API}/projects/{project_id}/cards/archived/filters")
    assert response.status_code == 200, response.text
    assert response.json()["has_unrequested"] is True

