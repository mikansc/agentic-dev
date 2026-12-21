"""Jobs go to the runners of the user who triggered them (AD-137, epic D1, D2, D6, D17).

`requested_by_id` is recorded at every dispatch (move, retry, restart, approve, send a message) and kept by
the automatic steps; the dispatch picks among that user's machines.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiscoverTurn, GitHubAuthorization, TaskCard, User
from app.schemas.task_card import RequestedByRead
from app.services import github_auth, repo_access
from app.services.errors import GitHubUnavailableError
from app.services.github_client import GitHubRepo, GitHubTokenRevokedError
from tests.conftest import (
    RUNNER_REPOS,
    finish_discover_turn,
    get_user,
    issue_token,
    machine_online,
    machine_token,
    make_agent,
    make_project,
    repo_slug,
    run_db,
    runner_online,
    set_card,
    set_column_pipelines,
    set_machine_limit,
    sync_runner,
)
from tests.test_epic_technical import approve, refined_epic
from tests.test_github_repos import authorize

TEXT_REPLY = {"type": "text", "text": "Entendi. Quem vai exportar?"}


def _project(client: TestClient, *, auto_advance: bool = False) -> dict[str, Any]:
    """A project whose default board runs one agent in `doing` (and in `review`, for auto-advance)."""
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev", skills=[])
    reviewer = make_agent(client, project["id"], name="Reviewer", skills=[])
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": dev["id"]}], auto_advance), "review": ([{"agent_id": reviewer["id"]}], False)},
    )
    return project


def _card(client: TestClient, project_id: str, title: str = "Fix login", **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": title, **body})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _move(client: TestClient, card: dict[str, Any], column: str = "doing") -> dict[str, Any]:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _dispatches(messages: list[dict[str, Any]], kind: str = "JOB_DISPATCH") -> list[dict[str, Any]]:
    return [m for m in messages if m["type"] == kind]


def _requester(card: dict[str, Any]) -> uuid.UUID | None:
    async def work(session: AsyncSession) -> uuid.UUID | None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        return row.requested_by_id

    return run_db(work)


def _turn_requester(turn_id: str) -> uuid.UUID | None:
    async def work(session: AsyncSession) -> uuid.UUID | None:
        turn = await session.get(DiscoverTurn, uuid.UUID(turn_id))
        assert turn is not None
        return turn.requested_by_id

    return run_db(work)


# ---------- requested_by_id (D1) ----------


def test_move_and_retry_record_who_triggered_the_card(client: TestClient) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    assert _requester(card) is None

    _move(client, card)
    assert _requester(card) == get_user().id

    response = client.post(f"/api/v1/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text
    assert _requester(card) == get_user().id


def test_auto_advance_keeps_the_previous_requester(client: TestClient) -> None:
    project = _project(client, auto_advance=True)
    with runner_online(client, project) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"}
        )
        [advanced] = _dispatches(sync_runner(runner))

    assert advanced["column"] == "review"
    assert _requester(card) == get_user().id


def test_discover_turns_record_who_sent_the_message(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        response = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"})
        assert response.status_code == 201, response.text
        idea = response.json()
        first = idea["active_turn"]["id"]
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        reply = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só admins"})
        assert reply.status_code == 202, reply.text

    assert _turn_requester(first) == get_user().id
    assert _turn_requester(reply.json()["active_turn"]["id"]) == get_user().id


# ---------- repository access at dispatch (D2) ----------


def _access(monkeypatch: pytest.MonkeyPatch, answer: str) -> list[str]:
    """Makes GitHub answer `answer` for every user; returns the repositories asked about."""
    asked: list[str] = []

    async def check(session: AsyncSession, user: Any, repo_url: str) -> str:
        asked.append(repo_url)
        return answer

    monkeypatch.setattr(repo_access, "_dispatch_access", check)
    return asked


def test_denied_access_refuses_the_dispatch_in_portuguese(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    asked = _access(monkeypatch, "denied")
    with runner_online(client, project) as runner:
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        retried = client.post(f"/api/v1/cards/{card['id']}/retry")
        ran = client.post(f"/api/v1/cards/{card['id']}/run")
        idea = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"})
        sent = sync_runner(runner)

    assert moved.status_code == 403, moved.text
    assert moved.json()["code"] == "repo_access_denied"
    assert "acme/demo" in moved.json()["detail"]
    assert moved.json()["repositories"] == [{"repo_url": "https://github.com/acme/demo", "label": "acme/demo"}]
    assert retried.status_code == 403 and ran.status_code == 403 and idea.status_code == 403
    assert asked and set(asked) == {project["repo_url"]}
    assert _dispatches(sent) == [] and _dispatches(sent, "DISCOVER_DISPATCH") == []
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "backlog"


def test_unknown_access_does_not_block_the_dispatch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _access(monkeypatch, "unknown")
    with runner_online(client, project) as runner:
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))

    assert dispatch["task_id"] == card["id"]


# The real dispatch gate, taken before the autouse `github_repo_access` fixture grants every dispatch.
_REAL_DISPATCH_ACCESS = repo_access._dispatch_access


class _GitHub:
    """What GitHub answers about any repository: `granted`, `denied`, `down` or `revoked` (a 401)."""

    def __init__(self, answer: str) -> None:
        self.answer = answer

    async def get_repo(self, token: str, owner: str, repo: str) -> GitHubRepo | None:
        if self.answer == "down":
            raise GitHubUnavailableError("GitHub is unavailable")
        if self.answer == "revoked":
            raise GitHubTokenRevokedError
        if self.answer == "denied":
            return None
        return GitHubRepo(f"{owner}/{repo}", f"https://github.com/{owner}/{repo}", "main", True, owner)


def _real_gate(monkeypatch: pytest.MonkeyPatch, answer: str = "granted") -> _GitHub:
    """Dispatches go through the real gate, with GitHub answering `answer` (changeable later)."""
    github = _GitHub(answer)
    monkeypatch.setattr(repo_access, "_dispatch_access", _REAL_DISPATCH_ACCESS)
    monkeypatch.setattr(repo_access, "get_github_client", lambda: github)
    return github


def _drop_authorization() -> None:
    user_id = get_user().id

    async def work(session: AsyncSession) -> None:
        await github_auth.delete(session, user_id)

    run_db(work)


def _authorization_stored() -> bool:
    user_id = get_user().id

    async def work(session: AsyncSession) -> bool:
        return await session.get(GitHubAuthorization, user_id) is not None

    return run_db(work)


def _any_dispatch(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m for m in messages if m["type"].endswith("_DISPATCH")]


def _refused_to_sign_in(response: Any) -> bool:
    body = response.json()
    return bool(
        response.status_code == 409
        and body["code"] == "github_authorization_required"
        and body["detail"] == repo_access.DISPATCH_SIGN_IN
    )


@pytest.mark.parametrize("answer", ["granted", "down"])
def test_granted_or_github_down_lets_the_dispatch_go(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _real_gate(monkeypatch, answer)
    authorize()
    with runner_online(client, project) as runner:
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))

    assert dispatch["task_id"] == card["id"]


def test_denied_by_github_refuses_the_dispatch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _real_gate(monkeypatch, "denied")
    authorize()
    with runner_online(client, project) as runner:
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        sent = sync_runner(runner)

    assert (moved.status_code, moved.json()["code"]) == (403, "repo_access_denied")
    assert "acme/demo" in moved.json()["detail"]
    assert moved.json()["repositories"] == [{"repo_url": "https://github.com/acme/demo", "label": "acme/demo"}]
    assert _any_dispatch(sent) == []


def test_denied_by_github_refuses_discover_restart_and_retry_turn(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(client)
    authorize()
    with runner_online(client, project) as runner:
        idea = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"}).json()
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        agent_message_id = next(m["id"] for m in client.get(f"/api/v1/ideas/{idea['id']}").json()["messages"] if m["author"] == "agent")
        turn_id = idea["active_turn"]["id"]

        _real_gate(monkeypatch, "denied")
        restarted = client.post(f"/api/v1/ideas/{idea['id']}/messages/{agent_message_id}/restart")
        retried = client.post(f"/api/v1/ideas/{idea['id']}/turns/{turn_id}/retry")

    assert (restarted.status_code, restarted.json()["code"]) == (403, "repo_access_denied")
    assert (retried.status_code, retried.json()["code"]) == (403, "repo_access_denied")


def test_without_github_authorization_every_dispatch_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _real_gate(monkeypatch)
    authorize()
    with runner_online(client, project) as runner:
        idea = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"}).json()
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        epic, _ = refined_epic(client, project, runner)
        # `granted` is still cached for this repository: the missing authorization wins over it.
        _drop_authorization()
        responses = {
            "move": client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}),
            "retry": client.post(f"/api/v1/cards/{card['id']}/retry"),
            "run": client.post(f"/api/v1/cards/{card['id']}/run"),
            "restart": client.post(f"/api/v1/cards/{card['id']}/steps/0/restart", json={"agent_id": str(uuid.uuid4())}),
            "new idea": client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Outra ideia"}),
            "idea message": client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só admins"}),
            "approve epic": approve(client, epic),
        }
        sent = sync_runner(runner)

    assert {name: _refused_to_sign_in(r) for name, r in responses.items()} == dict.fromkeys(responses, True)
    assert _any_dispatch(sent) == []
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "backlog"
    assert _requester(card) is None


def test_a_401_drops_the_authorization_and_the_next_dispatch_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    github = _real_gate(monkeypatch, "revoked")
    authorize()
    with runner_online(client, project) as runner:
        first = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        github.answer = "granted"
        second = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        sent = sync_runner(runner)

    assert _refused_to_sign_in(first) and _refused_to_sign_in(second)
    assert not _authorization_stored()
    assert _any_dispatch(sent) == []


def test_signing_in_with_github_again_lets_the_dispatch_go_at_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _real_gate(monkeypatch)
    with runner_online(client, project) as runner:
        refused = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        authorize()
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))

    assert _refused_to_sign_in(refused)
    assert dispatch["task_id"] == card["id"]


# ---------- requested_by in TaskCardRead (D13) ----------


def test_card_reads_carry_who_requested_the_card(client: TestClient) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    assert card["requested_by"] is None

    moved = _move(client, card)
    admin = get_user()
    expected = {"id": str(admin.id), "name": admin.name or admin.github_login}
    assert moved["requested_by"] == expected
    board = client.get(f"/api/v1/projects/{project['id']}/board").json()
    assert [c["requested_by"] for c in board] == [expected]


def test_a_new_requester_shows_at_once_not_the_loaded_one(client: TestClient, login_as: Any) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _move(client, card)
    colleague, user = login_as(role="admin", github_login="ana-dev")

    response = colleague.post(f"/api/v1/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text
    assert response.json()["requested_by"] == {"id": str(user.id), "name": "ana-dev"}


def test_requested_by_prefers_the_name_and_never_shows_the_email() -> None:
    named = RequestedByRead.model_validate(User(id=uuid.uuid4(), name="Ana Souza", github_login="ana", email="a@x.io"))
    assert named.name == "Ana Souza"
    unknown = RequestedByRead.model_validate(User(id=uuid.uuid4(), email="a@x.io"))
    assert unknown.name is None


# ---------- runner selection among the requester's machines (D1, D5, D6, D17) ----------


def test_a_colleagues_runner_does_not_take_the_card_and_ours_starts_it(client: TestClient, login_as: Any) -> None:
    project = _project(client)
    colleague, _ = login_as()
    peer_token = machine_token(colleague, project, "colleague-laptop")

    with machine_online(client, peer_token, "colleague-laptop") as peer:
        card = _card(client, project["id"])
        moved = _move(client, card)
        assert moved["status"] == "queued"
        assert _dispatches(sync_runner(peer)) == []

    # The card leaves when a machine of the user who moved it connects (D6).
    with runner_online(client, project) as runner:
        [dispatch] = _dispatches(sync_runner(runner))
    assert dispatch["task_id"] == card["id"]


def test_the_least_busy_machine_of_the_requester_takes_each_job(client: TestClient) -> None:
    project = _project(client)
    first_token = machine_token(client, project, "a-laptop")
    second_token = machine_token(client, project, "b-laptop")
    with (
        machine_online(client, first_token, "a-laptop") as first,
        machine_online(client, second_token, "b-laptop") as second,
    ):
        first_card = _card(client, project["id"], "First")
        second_card = _card(client, project["id"], "Second")
        _move(client, first_card)
        _move(client, second_card)
        sent_first = _dispatches(sync_runner(first))
        sent_second = _dispatches(sync_runner(second))

    # The first job goes to the first machine in the stable order; the second to the idle one.
    assert [d["task_id"] for d in sent_first] == [first_card["id"]]
    assert [d["task_id"] for d in sent_second] == [second_card["id"]]


def test_a_project_nobody_clones_never_reaches_a_machine_without_the_clone(client: TestClient) -> None:
    project = _project(client)
    # A machine of the requester whose root folder has no clone for this project.
    token = issue_token(client, name="no-clone-laptop")["token"]
    with machine_online(client, token, sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        # The job would only fail there: it is not sent, and the card waits for the clone (epic 3a00a718, D1).
        assert _dispatches(sync_runner(runner)) == []
        assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "waiting_clone"


def test_a_full_machine_leaves_the_next_card_waiting_for_a_slot(client: TestClient) -> None:
    project = _project(client)
    set_machine_limit(1)
    with runner_online(client, project) as runner:
        blocker = _card(client, project["id"], "Blocker")
        _move(client, blocker)
        [first] = _dispatches(sync_runner(runner))
        waiting = _card(client, project["id"], "Waiting")
        assert _move(client, waiting)["status"] == "waiting_slot"
        assert _dispatches(sync_runner(runner)) == []

        runner.send_json({"type": "JOB_FINISHED", "task_id": blocker["id"], "job_id": first["job_id"], "status": "success"})
        [next_job] = _dispatches(sync_runner(runner))
    assert next_job["task_id"] == waiting["id"]


# ---------- one queue per owner, drained across their projects (D6) ----------


def _owner_machine(client: TestClient, projects: list[dict[str, Any]], name: str = "dev-laptop") -> str:
    """A machine of the signed-in user serving every one of `projects` (one runner per machine, v8)."""
    token: str = issue_token(client, name=name)["token"]
    RUNNER_REPOS[token] = [repo_slug(project["repo_url"]) for project in projects]
    return token


def _finish(runner: Any, card: dict[str, Any], dispatch: dict[str, Any]) -> list[dict[str, Any]]:
    runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"})
    return _dispatches(sync_runner(runner))


def test_two_projects_of_the_owner_share_the_machine_limit(client: TestClient) -> None:
    set_machine_limit(2)
    first, second = _project(client), _project(client)
    token = _owner_machine(client, [first, second])
    with machine_online(client, token) as runner:
        a = _card(client, first["id"], "A")
        _move(client, a)
        [job_a] = _dispatches(sync_runner(runner))
        b = _card(client, second["id"], "B")
        _move(client, b)
        [job_b] = _dispatches(sync_runner(runner))
        third = _card(client, second["id"], "Third")
        assert _move(client, third)["status"] == "waiting_slot"
        assert _dispatches(sync_runner(runner)) == []
    assert {job_a["task_id"], job_b["task_id"]} == {a["id"], b["id"]}


def test_a_slot_freed_in_one_project_starts_the_other_projects_card(client: TestClient) -> None:
    set_machine_limit(1)
    first, second = _project(client), _project(client)
    token = _owner_machine(client, [first, second])
    with machine_online(client, token) as runner:
        blocker = _card(client, first["id"], "Blocker")
        _move(client, blocker)
        [job] = _dispatches(sync_runner(runner))
        waiting = _card(client, second["id"], "Waiting")
        assert _move(client, waiting)["status"] == "waiting_slot"
        assert _dispatches(sync_runner(runner)) == []
        [next_job] = _finish(runner, blocker, job)
    assert next_job["task_id"] == waiting["id"]


def test_the_owner_queue_keeps_the_global_arrival_order(client: TestClient) -> None:
    set_machine_limit(1)
    first, second = _project(client), _project(client)
    token = _owner_machine(client, [first, second])
    with machine_online(client, token) as runner:
        blocker = _card(client, first["id"], "Blocker")
        _move(client, blocker)
        [blocking] = _dispatches(sync_runner(runner))
        older = _card(client, second["id"], "Older")
        assert _move(client, older)["status"] == "waiting_slot"
        newer = _card(client, first["id"], "Newer")
        assert _move(client, newer)["status"] == "waiting_slot"
        [older_job] = _finish(runner, blocker, blocking)
        [newer_job] = _finish(runner, older, older_job)
    assert [older_job["task_id"], newer_job["task_id"]] == [older["id"], newer["id"]]


def test_a_projects_queue_shows_the_position_in_the_owners_queue(client: TestClient) -> None:
    set_machine_limit(1)
    first, second = _project(client), _project(client)
    token = _owner_machine(client, [first, second])
    with machine_online(client, token) as runner:
        blocker = _card(client, first["id"], "Blocker")
        _move(client, blocker)
        _dispatches(sync_runner(runner))
        older = _card(client, second["id"], "Older")
        _move(client, older)
        newer = _card(client, first["id"], "Newer")
        _move(client, newer)
        first_queue = client.get(f"/api/v1/projects/{first['id']}/slot-queue").json()["items"]
        second_queue = client.get(f"/api/v1/projects/{second['id']}/slot-queue").json()["items"]
    assert [(i["card_id"], i["position"]) for i in first_queue] == [(newer["id"], 2)]
    assert [(i["card_id"], i["position"]) for i in second_queue] == [(older["id"], 1)]


def test_runner_repos_drains_the_owners_queue(client: TestClient) -> None:
    project = _project(client)
    token = issue_token(client, name="cold-laptop")["token"]
    with machine_online(client, token, sync=False) as runner:
        card = _card(client, project["id"])
        # Waiting for a slot while the machine is free: a transient state a RUNNER_REPOS drain fixes.
        set_card(card["id"], column="doing", status="waiting_slot", requested_by_id=get_user().id)
        runner.send_json({"type": "RUNNER_REPOS", "repos": [repo_slug(project["repo_url"])]})
        sent = sync_runner(runner)
    assert [d["task_id"] for d in _dispatches(sent)] == [card["id"]]


def test_an_epic_job_waits_for_a_runner_of_who_approved_it(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
    colleague, _ = login_as()
    peer_token = machine_token(colleague, project, "colleague-laptop")

    with machine_online(client, peer_token, "colleague-laptop") as peer:
        approved = approve(client, epic)
        assert approved.json()["job_state"] == "queued"
        assert [m for m in sync_runner(peer) if m["type"] == "EPIC_DISPATCH"] == []

    with runner_online(client, project) as runner:
        [prepare] = [m for m in sync_runner(runner) if m["type"] == "EPIC_DISPATCH"]
    assert prepare["action"] == "prepare"


def test_discover_runs_on_the_requesters_machine_outside_the_slot_limit(client: TestClient) -> None:
    project = _project(client)
    set_machine_limit(1)
    with runner_online(client, project) as runner:
        card = _card(client, project["id"], "Blocker")
        _move(client, card)
        [job] = _dispatches(sync_runner(runner))
        response = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"})
        assert response.status_code == 201, response.text
        sent = sync_runner(runner)

    assert job["task_id"] == card["id"]
    assert [m for m in sent if m["type"] == "DISCOVER_DISPATCH"]


# ---------- a machine draining for `agentic-runner stop` (D9) ----------


def test_a_draining_machine_finishes_its_job_and_the_next_card_goes_to_another(client: TestClient) -> None:
    project = _project(client)
    first_token = machine_token(client, project, "a-laptop")
    second_token = machine_token(client, project, "b-laptop")
    with (
        machine_online(client, first_token, "a-laptop") as draining,
        machine_online(client, second_token, "b-laptop") as other,
    ):
        running = _card(client, project["id"], "Running")
        _move(client, running)
        [dispatch] = _dispatches(sync_runner(draining))
        draining.send_json({"type": "RUNNER_DRAINING"})
        sync_runner(draining)

        new = _card(client, project["id"], "New")
        assert _move(client, new)["status"] != "queued"
        assert _dispatches(sync_runner(draining)) == []
        [elsewhere] = _dispatches(sync_runner(other))

        # The draining machine's job still finishes normally, without any new job in return.
        draining.send_json({"type": "JOB_FINISHED", "task_id": running["id"], "job_id": dispatch["job_id"], "status": "success"})
        assert _dispatches(sync_runner(draining)) == []
    assert elsewhere["task_id"] == new["id"]


def test_a_card_stays_queued_while_the_only_machine_drains(client: TestClient) -> None:
    project = _project(client)
    with runner_online(client, project) as runner:
        runner.send_json({"type": "RUNNER_DRAINING"})
        sync_runner(runner)
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "queued"
        assert _dispatches(sync_runner(runner)) == []


def test_a_job_cancelled_by_stop_ends_as_cancelled(client: TestClient) -> None:
    project = _project(client)
    with runner_online(client, project) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))
        # `stop --cancel` (SIGTERM): the runner cancels its jobs and reports them before closing (D9).
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "cancelled"})
        sync_runner(runner)
    response = client.get(f"/api/v1/cards/{card['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
