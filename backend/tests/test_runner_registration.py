"""AD-135: a machine registers with its owner's runner token and serves the projects of its clones (D3, D5, D17)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.api.websocket import RUNNER_OUTDATED_DETAIL
from app.models import Runner
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services.connection_manager import manager
from app.services.runners import repo_slug
from tests.conftest import (
    ADMIN_EMAIL,
    get_user,
    issue_token,
    make_project,
    register_runner,
    run_db,
    sync_runner,
)
from tests.test_websocket_protocol import wait_for


def _register(token: str, repos: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "type": "RUNNER_REGISTER",
        "token": token,
        "runner_name": "laptop",
        "version": "0.8.0",
        "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
        "repos": repos,
        "protocol_version": RUNNER_PROTOCOL_VERSION,
        **extra,
    }


def _runners() -> list[Runner]:
    async def work(session: AsyncSession) -> list[Runner]:
        return list(await session.scalars(select(Runner)))

    return run_db(work)


def _set_max_parallel(runner_id: uuid.UUID, value: int) -> None:
    async def work(session: AsyncSession) -> None:
        runner = await session.get(Runner, runner_id)
        assert runner is not None
        runner.max_parallel = value
        await session.commit()

    run_db(work)


def test_runner_token_creates_a_machine_of_its_owner(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(token["token"], ["acme/demo"]))
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED" and reply["max_parallel"] == 2
        assert ws.receive_json() == {
            "type": "WORKTREE_SYNC",
            "project_id": project["id"],
            "repository_id": project["repositories"][0]["id"],
            "cards": [],
            "epics": [],
        }
        [runner] = _runners()
        assert str(runner.id) == reply["runner_id"]
        assert (runner.owner_id, str(runner.token_id)) == (get_user(ADMIN_EMAIL).id, token["id"])
        assert (runner.name, runner.version, runner.online) == ("laptop", "0.8.0", True)
        assert runner.system_info == {
            "os": "darwin",
            "root_dir": "/home/dev/code",
            "repos": ["acme/demo"],
            "projects": [project["id"]],
            "repositories": [project["repositories"][0]["id"]],
            "harnesses": ["claude"],
        }
    wait_for(lambda: _runners()[0].online is False)


@pytest.mark.parametrize("scope", ["read", "write"])
def test_read_and_write_tokens_do_not_connect(client: TestClient, scope: str) -> None:
    token = issue_token(client, scope=scope)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(token["token"], []))
        assert ws.receive_json() == {"type": "ERROR", "detail": "Invalid runner token"}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008
    assert _runners() == []


def test_revoked_or_expired_token_does_not_connect(client: TestClient) -> None:
    revoked = issue_token(client)
    assert client.delete(f"/api/v1/tokens/{revoked['id']}").status_code == 204
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(revoked["token"], []))
        assert ws.receive_json()["detail"] == "Invalid runner token"
    assert _runners() == []


def test_v7_runner_gets_the_upgrade_hint_in_portuguese(client: TestClient) -> None:
    token = issue_token(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(token["token"], [], protocol_version=7))
        error = ws.receive_json()
        assert error == {"type": "ERROR", "detail": RUNNER_OUTDATED_DETAIL}
        assert "agentic-runner setup" in error["detail"] and error["detail"].startswith("Runner desatualizado")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    # Refused before touching any row.
    assert _runners() == []


def test_reconnect_reuses_the_row_and_keeps_max_parallel(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        first = register_runner(ws, project["runner_token"])
    # Exiting the socket only requests the disconnect: the old session's shielded disconnect may still be
    # running. Reconnecting before it marks the row offline lets that late `mark_offline` overwrite the
    # new session's `online=True`; wait for the old session to finish before reconnecting.
    wait_for(lambda: _runners()[0].online is False)
    _set_max_parallel(uuid.UUID(first["runner_id"]), 5)
    with client.websocket_connect("/ws/runners") as ws:
        second = register_runner(ws, project["runner_token"], name="laptop-renamed")
        assert second["runner_id"] == first["runner_id"]
        assert second["max_parallel"] == 5
        [runner] = _runners()
        assert (runner.name, runner.max_parallel, runner.online) == ("laptop-renamed", 5, True)


def test_reconnect_before_the_old_socket_dies_replaces_the_session(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as old:
        register_runner(old, project["runner_token"])
        with client.websocket_connect("/ws/runners") as new:
            register_runner(new, project["runner_token"])
            with pytest.raises(WebSocketDisconnect) as closed:
                old.receive_json()
            assert closed.value.code == 1001
            assert len(manager.runners_for(uuid.UUID(project["id"]))) == 1
            assert sync_runner(new) == []
            assert _runners()[0].online is True


def test_repos_resolve_projects_across_url_forms(client: TestClient) -> None:
    demo = make_project(client)
    api = make_project(client, name="API", repo_url="git@github.com:Acme/API.git")
    make_project(client, name="Other", repo_url="https://github.com/acme/other")
    token = issue_token(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(token["token"], ["ACME/demo", "acme/api", "acme/unknown"]))
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"
        syncs = [ws.receive_json(), ws.receive_json()]
        assert {s["project_id"] for s in syncs} == {demo["id"], api["id"]}
        assert sorted(_runners()[0].system_info["projects"]) == sorted([demo["id"], api["id"]])


def test_runner_repos_updates_the_served_projects(client: TestClient) -> None:
    demo = make_project(client)
    api = make_project(client, name="API", repo_url="https://github.com/acme/api")
    token = issue_token(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={api['id']}") as browser,
        client.websocket_connect("/ws/runners") as ws,
    ):
        assert browser.receive_json()["online"] is False
        ws.send_json(_register(token["token"], ["acme/demo"]))
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"
        assert ws.receive_json()["project_id"] == demo["id"]
        assert not manager.has_runner(uuid.UUID(api["id"]))

        # A clone of the API appeared and the demo one went away.
        ws.send_json({"type": "RUNNER_REPOS", "repos": ["acme/api"]})
        [sync] = sync_runner(ws)
        assert (sync["type"], sync["project_id"]) == ("WORKTREE_SYNC", api["id"])
        # The demo clone vanishing is an external removal (D6): CLONE_STATE comes before RUNNER_STATUS.
        event = browser.receive_json()
        assert (event["type"], event["project_id"]) == ("CLONE_STATE", demo["id"])
        status = browser.receive_json()
        assert (status["type"], status["online"], status["runners"]) == ("RUNNER_STATUS", True, ["laptop"])
        assert manager.has_runner(uuid.UUID(api["id"]))
        assert not manager.has_runner(uuid.UUID(demo["id"]))
        info = _runners()[0].system_info
        assert (info["repos"], info["projects"], info["root_dir"]) == (["acme/api"], [api["id"]], "/home/dev/code")


def test_queued_card_starts_when_runner_repos_adds_its_project(client: TestClient) -> None:
    from tests.conftest import make_chain

    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix login"}).json()
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()["status"] == "queued"
    token = issue_token(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(_register(token["token"], []))
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"
        assert sync_runner(ws) == []
        # Online without the clone, the card waits for it (epic 3a00a718, D1); the clone appearing resumes it.
        assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "waiting_clone"
        ws.send_json({"type": "RUNNER_REPOS", "repos": ["acme/demo"]})
        received = sync_runner(ws)
        assert [m["type"] for m in received] == ["WORKTREE_SYNC", "JOB_DISPATCH"]
        assert received[1]["project_id"] == project["id"]
        assert received[1]["repo_url"] == "https://github.com/acme/demo"


@pytest.mark.parametrize(
    ("value", "slug"),
    [
        ("https://github.com/Acme/Demo", "acme/demo"),
        ("https://github.com/acme/demo.git", "acme/demo"),
        ("git@github.com:acme/demo.git", "acme/demo"),
        ("acme/demo", "acme/demo"),
        ("Acme/Demo.git", "acme/demo"),
        ("demo", None),
        ("acme/demo/extra", None),
    ],
)
def test_repo_slug(value: str, slug: str | None) -> None:
    assert repo_slug(value) == slug
