"""The `merge_pull_request` built-in action of card jobs (feature 029, US5, research R9): an epic card reaching the
final column merges its PR into the epic's feature branch, on a real repository with the fake `gh`."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import Executor
from tests.conftest import FakeGh, Recorder, card_job, git
from tests.test_epic_jobs import other, remote  # noqa: F401 - fixtures

FEATURE = "epic/e-1-auth"
CARD = "feature/abc-setup"


@pytest.fixture
def card_branch(remote: Path, other: Path) -> None:  # noqa: F811 - fixtures
    """The feature branch on origin and the card's branch one commit ahead of it."""
    git(other, "switch", "-q", "-c", FEATURE)
    git(other, "push", "-q", "origin", FEATURE)
    git(other, "switch", "-q", "-c", CARD)
    (other / "login.py").write_text("print('login')\n")
    git(other, "add", "login.py")
    git(other, "commit", "-q", "-m", "login")
    git(other, "push", "-q", "origin", CARD)


def merge_job(*step_specs: dict[str, Any], actions: list[str] | None = None) -> dict[str, Any]:
    return card_job(
        list(step_specs),
        column="production",
        branch_name=CARD,
        base_branch=FEATURE,
        actions=actions if actions is not None else ["merge_pull_request"],
    )


async def run(repo: Path, tmp_path: Path, job: dict[str, Any]) -> tuple[Recorder, dict[str, Any]]:
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(job)
    [finished] = rec.of("JOB_FINISHED")
    return rec, finished


@pytest.mark.parametrize(
    ("allowed", "flag"),
    [
        ({"mergeCommitAllowed": True, "squashMergeAllowed": True, "rebaseMergeAllowed": True}, "--merge"),
        ({"mergeCommitAllowed": False, "squashMergeAllowed": True, "rebaseMergeAllowed": True}, "--squash"),
        ({"mergeCommitAllowed": False, "squashMergeAllowed": False, "rebaseMergeAllowed": True}, "--rebase"),
    ],
)
async def test_merges_with_the_first_allowed_method(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None, allowed: dict[str, bool], flag: str
) -> None:
    fake_gh.update(allowed=allowed)
    _, finished = await run(repo, tmp_path, merge_job())

    assert finished["status"] == "success", finished
    assert finished["pr_merged"] is True and finished["pr_url"] == "https://github.com/acme/demo/pull/1"
    pr = fake_gh.prs[CARD]
    assert (pr["base"], pr["state"]) == (FEATURE, "MERGED")
    assert ["pr", "merge", CARD, flag] in fake_gh.calls


async def test_no_commits_beyond_the_base_succeeds_without_a_pr(
    repo: Path, tmp_path: Path, remote: Path, other: Path, fake_gh: FakeGh  # noqa: F811 - fixtures
) -> None:
    git(other, "switch", "-q", "-c", FEATURE)
    git(other, "push", "-q", "origin", FEATURE)
    rec, finished = await run(repo, tmp_path, merge_job())

    assert finished["status"] == "success", finished
    assert "pr_merged" not in finished and "pr_url" not in finished
    assert fake_gh.prs == {} and not any(call[:2] == ["pr", "create"] for call in fake_gh.calls)
    assert "Nada a mergear" in rec.output()


async def test_conflict_fails_with_merge_conflict(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    fake_gh.update(merge_conflict=True)
    _, finished = await run(repo, tmp_path, merge_job({"name": "Dev", "command": "echo should-not-run"}))

    assert (finished["status"], finished["error_code"]) == ("failed", "merge_conflict")
    assert "cannot be merged" in finished["error"]


async def test_conflict_stops_before_the_agents(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    fake_gh.update(merge_conflict=True)
    rec, _ = await run(repo, tmp_path, merge_job({"name": "Dev", "command": "echo should-not-run"}))
    assert rec.of("AGENT_RUN_STARTED") == [] and "should-not-run" not in rec.output()


async def test_other_pr_failures_are_pr_failed(repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None) -> None:
    fake_gh.update(fail={"repo view": "HTTP 502"})
    _, finished = await run(repo, tmp_path, merge_job())
    assert (finished["status"], finished["error_code"]) == ("failed", "pr_failed")


async def test_order_is_ensure_then_merge_then_agents(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    rec, finished = await run(
        repo,
        tmp_path,
        merge_job({"name": "Notifier", "command": "echo agent-ran"}, actions=["ensure_pull_request", "merge_pull_request"]),
    )

    assert finished["status"] == "success", finished
    gh_steps = [call[:2] for call in fake_gh.calls if call[:2] in (["pr", "create"], ["pr", "merge"])]
    assert gh_steps == [["pr", "create"], ["pr", "merge"]]
    output = rec.output()
    assert output.index("Pull request mergeado") < output.index("agent-ran")
    assert finished["pr_merged"] is True


async def test_final_column_without_agents_only_merges(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    rec, finished = await run(repo, tmp_path, merge_job())
    assert finished["status"] == "success" and rec.of("AGENT_RUN_STARTED") == []


def test_fixture_branch_has_one_commit_beyond_the_feature_branch(remote: Path, card_branch: None) -> None:  # noqa: F811
    count = subprocess.run(
        ["git", "rev-list", "--count", f"{FEATURE}..{CARD}"], cwd=remote, check=True, capture_output=True, text=True
    ).stdout.strip()
    assert count == "1"


async def test_merge_into_feature_branch_syncs_feature_pr_body(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    fake_gh.update(
        prs={FEATURE: {"url": "https://github.com/acme/demo/pull/99", "state": "OPEN", "draft": True, "body": "Antigo"}}
    )
    job = merge_job()
    job["epic"] = {
        "id": "e-1",
        "title": "Auth",
        "feature_branch": FEATURE,
        "feature_pr_body": "Corpo\n\nCloses #5\nCloses #12",
    }
    _, finished = await run(repo, tmp_path, job)

    assert finished["status"] == "success" and finished["pr_merged"] is True
    assert fake_gh.prs[FEATURE]["body"] == "Corpo\n\nCloses #5\nCloses #12"
    assert ["pr", "edit", FEATURE, "--body", "Corpo\n\nCloses #5\nCloses #12"] in fake_gh.calls


async def test_feature_pr_body_sync_failure_does_not_fail_completed_merge(
    repo: Path, tmp_path: Path, fake_gh: FakeGh, card_branch: None
) -> None:
    fake_gh.update(
        prs={FEATURE: {"url": "https://github.com/acme/demo/pull/99", "state": "OPEN", "draft": True, "body": "Antigo"}},
        fail={"pr edit": "HTTP 502"},
    )
    job = merge_job()
    job["epic"] = {
        "id": "e-1",
        "title": "Auth",
        "feature_branch": FEATURE,
        "feature_pr_body": "Corpo\n\nCloses #5",
    }
    rec, finished = await run(repo, tmp_path, job)

    assert finished["status"] == "success" and finished["pr_merged"] is True
    assert fake_gh.prs[CARD]["state"] == "MERGED"
    assert "Aviso: não foi possível atualizar o corpo do PR" in rec.output()


async def test_pull_request_url_is_read_only(repo: Path, fake_gh: FakeGh) -> None:
    from agentic_runner.tools import github

    assert await github.pull_request_url(repo, "feature/x") is None
    fake_gh.update(prs={"feature/x": {"url": "https://github.com/acme/demo/pull/7", "state": "OPEN"}})
    assert await github.pull_request_url(repo, "feature/x") == "https://github.com/acme/demo/pull/7"
    assert all(call[:2] == ["pr", "view"] for call in fake_gh.calls)
    fake_gh.update(fail={"pr view": "boom"})
    assert await github.pull_request_url(repo, "feature/x") is None


async def test_no_commits_beyond_base_reports_already_merged_pr(
    repo: Path, tmp_path: Path, remote: Path, other: Path, fake_gh: FakeGh  # noqa: F811 - fixtures
) -> None:
    git(other, "switch", "-q", "-c", FEATURE)
    git(other, "push", "-q", "origin", FEATURE)
    fake_gh.update(
        prs={
            CARD: {
                "url": "https://github.com/acme/demo/pull/503",
                "state": "MERGED",
                "mergedAt": "2026-12-23T23:58:00Z",
            }
        }
    )
    _, finished = await run(repo, tmp_path, merge_job())

    assert finished["status"] == "success", finished
    assert finished["pr_merged"] is True
    assert finished["pr_url"] == "https://github.com/acme/demo/pull/503"
    assert not any(call[:2] in (["pr", "create"], ["pr", "merge"]) for call in fake_gh.calls)


async def test_no_commits_beyond_base_ignores_open_pr(
    repo: Path, tmp_path: Path, remote: Path, other: Path, fake_gh: FakeGh  # noqa: F811 - fixtures
) -> None:
    git(other, "switch", "-q", "-c", FEATURE)
    git(other, "push", "-q", "origin", FEATURE)
    fake_gh.update(
        prs={
            CARD: {
                "url": "https://github.com/acme/demo/pull/504",
                "state": "OPEN",
                "mergedAt": None,
            }
        }
    )
    _, finished = await run(repo, tmp_path, merge_job())

    assert finished["status"] == "success", finished
    assert "pr_merged" not in finished and "pr_url" not in finished
    assert not any(call[:2] in (["pr", "create"], ["pr", "merge"]) for call in fake_gh.calls)


async def test_ensure_pull_request_rejects_invalid_pr_view_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from agentic_runner.tools import github

    bin_dir = tmp_path / "bad-gh"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text("#!/bin/sh\necho 'not-a-pr-url'\nexit 0\n")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    with pytest.raises(github.GitHubError, match="did not return a GitHub PR URL"):
        await github.ensure_pull_request(tmp_path, "feature/x", "main", "title", "body")


async def test_ensure_pull_request_rejects_invalid_pr_create_output(
    repo: Path, remote: Path, other: Path, monkeypatch: pytest.MonkeyPatch  # noqa: F811 - fixtures
) -> None:
    import os

    from agentic_runner.tools import github

    git(other, "switch", "-q", "-c", "feature/bad-create")
    git(other, "push", "-q", "origin", "feature/bad-create")
    bin_dir = repo.parent / "bad-create-gh"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "pr view" ]; then exit 1; fi\n'
        'if [ "$1 $2" = "pr create" ]; then echo "created without url"; exit 0; fi\n'
        "exit 1\n"
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    with pytest.raises(github.GitHubError, match="did not return a GitHub PR URL"):
        await github.ensure_pull_request(other, "feature/bad-create", "main", "title", "body")
