"""GET /api/v1/operations/multi-repo (epic 1e9a218d, D19, RF-23, RNF-03)."""

import uuid
from datetime import timedelta

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AuditEvent,
    CloneRequest,
    DiscoverIdea,
    DiscoverTurn,
    Epic,
    EpicRepository,
    PersonalAccessToken,
    Runner,
    TaskCard,
    User,
)
from app.models.enums import (
    AuditEventType,
    CardStatus,
    CloneStatus,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    EpicStatus,
    PrepareStatus,
    TokenScope,
    UserRole,
)
from app.models.mixins import utcnow
from tests.conftest import default_board, make_project, run_db
from tests.test_usage_summary import add_record


def _multi_repo(client: TestClient, **params: int | str) -> dict:
    response = client.get("/api/v1/operations/multi-repo", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_database_returns_zeroes(client: TestClient) -> None:
    data = _multi_repo(client, days=30)
    assert data["days"] == 30
    assert data["projects"] == {
        "active_total": 0,
        "active_multi_repo": 0,
        "active_multi_repo_pct": 0.0,
        "created_total": 0,
        "created_multi_repo": 0,
        "created_multi_repo_pct": 0.0,
    }
    assert data["epics"] == {
        "completed_total": 0,
        "completed_multi_repo": 0,
        "completed_multi_repo_pct": 0.0,
    }
    assert data["preparation"] == {"partial_failures": 0, "recoveries": 0}
    assert data["clones"] == {
        "planning_waiting": 0,
        "planning_failed": 0,
        "cards_waiting": 0,
        "cards_failed": 0,
    }
    assert data["dispatch_access_denied"] == 0
    assert data["cost_split"] == {
        "planning_cost_usd": 0.0,
        "repositories_cost_usd": 0.0,
        "total_cost_usd": 0.0,
        "planning_pct": 0.0,
        "repositories_pct": 0.0,
    }


def test_member_user_can_read_multi_repo_operations(
    login_as: Callable[..., tuple[TestClient, object]],
) -> None:
    member_client, _ = login_as(role=UserRole.MEMBER)
    data = _multi_repo(member_client, days=7)
    assert data["days"] == 7


def test_invalid_days_returns_422(client: TestClient) -> None:
    assert client.get("/api/v1/operations/multi-repo", params={"days": 0}).status_code == 422
    assert client.get("/api/v1/operations/multi-repo", params={"days": 366}).status_code == 422


def test_aggregates_multi_repo_indicators_within_period(client: TestClient) -> None:
    now = utcnow()
    old = now - timedelta(days=45)

    single = make_project(
        client,
        name="Single",
        repositories=[{"repo_url": "https://github.com/acme/single", "alias": "single"}],
    )
    multi = make_project(
        client,
        name="Multi",
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api"},
            {"repo_url": "https://github.com/acme/web", "alias": "web"},
        ],
    )
    api_id, web_id = (repo["id"] for repo in multi["repositories"])
    single_repo_id = single["repositories"][0]["id"]
    board_id = default_board(client, multi["id"])["id"]

    # Completed epics: 1 multi-repo, 1 single-repo, and 1 multi-repo completed before the window but updated inside it.
    ep_multi = client.post(f"/api/v1/projects/{multi['id']}/epics", json={"title": "E-Multi"}).json()
    ep_single = client.post(f"/api/v1/projects/{single['id']}/epics", json={"title": "E-Single"}).json()
    ep_old = client.post(f"/api/v1/projects/{multi['id']}/epics", json={"title": "E-Old-Updated"}).json()

    async def seed(session: AsyncSession) -> None:
        m = await session.get(Epic, uuid.UUID(ep_multi["id"]))
        s = await session.get(Epic, uuid.UUID(ep_single["id"]))
        o = await session.get(Epic, uuid.UUID(ep_old["id"]))
        assert m is not None and s is not None and o is not None
        m.status = EpicStatus.COMPLETED
        m.completed_at = now
        s.status = EpicStatus.COMPLETED
        s.completed_at = now
        o.status = EpicStatus.COMPLETED
        o.completed_at = old
        o.updated_at = now

        # Multi-repo epic: api failed once and recovered, web failed and stayed failed -> 1 partial failure, 1 recovery.
        session.add_all(
            [
                EpicRepository(
                    epic_id=m.id,
                    repository_id=uuid.UUID(api_id),
                    position=0,
                    prepare_status=PrepareStatus.DONE,
                    failures=1,
                ),
                EpicRepository(
                    epic_id=m.id,
                    repository_id=uuid.UUID(web_id),
                    position=1,
                    prepare_status=PrepareStatus.FAILED,
                    failures=1,
                ),
                EpicRepository(
                    epic_id=s.id,
                    repository_id=uuid.UUID(single_repo_id),
                    position=0,
                    prepare_status=PrepareStatus.DONE,
                    failures=0,
                ),
                EpicRepository(
                    epic_id=o.id,
                    repository_id=uuid.UUID(api_id),
                    position=0,
                    prepare_status=PrepareStatus.DONE,
                    failures=0,
                    updated_at=old,
                ),
                EpicRepository(
                    epic_id=o.id,
                    repository_id=uuid.UUID(web_id),
                    position=1,
                    prepare_status=PrepareStatus.DONE,
                    failures=0,
                    updated_at=old,
                ),
            ]
        )

        # Card waiting for clone.
        session.add(
            TaskCard(
                id=uuid.uuid4(),
                project_id=uuid.UUID(multi["id"]),
                board_id=uuid.UUID(board_id),
                repository_id=uuid.UUID(api_id),
                number=99,
                title="Waiting card",
                column="doing",
                status=CardStatus.WAITING_CLONE,
            )
        )

        # Runner + failed clone request.
        from sqlalchemy import select

        owner_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        token = PersonalAccessToken(
            owner_id=owner_id,
            name="r1-token",
            token_prefix="ag_test1",
            token_hash="h" * 64,
            scope=TokenScope.RUNNER,
        )
        session.add(token)
        await session.flush()
        runner_id = uuid.uuid4()
        session.add(Runner(id=runner_id, name="r1", owner_id=owner_id, token_id=token.id))
        session.add(
            CloneRequest(
                project_id=uuid.UUID(multi["id"]),
                repository_id=uuid.UUID(web_id),
                runner_id=runner_id,
                status=CloneStatus.FAILED,
                category="clone_failed",
                message="timeout",
            )
        )

        # Discover turns: 1 waiting_clone, 1 failed mentioning clone, 1 failed unrelated.
        idea = DiscoverIdea(project_id=uuid.UUID(multi["id"]), title="Idea", initial_text="Idea")
        session.add(idea)
        await session.flush()
        session.add_all(
            [
                DiscoverTurn(
                    idea_id=idea.id,
                    job_id=uuid.uuid4(),
                    kind=DiscoverTurnKind.CHAT,
                    status=DiscoverTurnStatus.WAITING_CLONE,
                    started_at=now,
                ),
                DiscoverTurn(
                    idea_id=idea.id,
                    job_id=uuid.uuid4(),
                    kind=DiscoverTurnKind.CHAT,
                    status=DiscoverTurnStatus.FAILED,
                    error="Falha ao clonar api",
                    started_at=now,
                ),
                DiscoverTurn(
                    idea_id=idea.id,
                    job_id=uuid.uuid4(),
                    kind=DiscoverTurnKind.CHAT,
                    status=DiscoverTurnStatus.FAILED,
                    error="timeout do modelo",
                    started_at=now,
                ),
            ]
        )

        # Audit events: 1 inside period, 1 outside period.
        session.add_all(
            [
                AuditEvent(type=AuditEventType.DISPATCH_ACCESS_DENIED, created_at=now, details={}),
                AuditEvent(type=AuditEventType.DISPATCH_ACCESS_DENIED, created_at=old, details={}),
            ]
        )

    run_db(seed)

    # Usage: $2.50 planning (null repo), $7.50 repositories -> 25% / 75%.
    add_record(multi["id"], None, at=now, source="discover", cost="2.50")
    add_record(multi["id"], None, at=now, cost="5.00", repository_id=api_id)
    add_record(multi["id"], None, at=now, cost="2.50", repository_id=web_id)
    # Outside window: ignored.
    add_record(multi["id"], None, at=old, cost="99.00", repository_id=api_id)

    data = _multi_repo(client, days=30)
    assert data["projects"]["active_total"] == 2
    assert data["projects"]["active_multi_repo"] == 1
    assert data["projects"]["active_multi_repo_pct"] == 50.0
    assert data["projects"]["created_total"] == 2
    assert data["projects"]["created_multi_repo"] == 1
    assert data["projects"]["created_multi_repo_pct"] == 50.0

    assert data["epics"]["completed_total"] == 2
    assert data["epics"]["completed_multi_repo"] == 1
    assert data["epics"]["completed_multi_repo_pct"] == 50.0

    assert data["preparation"] == {"partial_failures": 1, "recoveries": 1}
    assert data["clones"] == {
        "planning_waiting": 1,
        "planning_failed": 1,
        "cards_waiting": 1,
        "cards_failed": 1,
    }
    assert data["dispatch_access_denied"] == 1
    assert data["cost_split"] == {
        "planning_cost_usd": 2.5,
        "repositories_cost_usd": 7.5,
        "total_cost_usd": 10.0,
        "planning_pct": 25.0,
        "repositories_pct": 75.0,
    }
