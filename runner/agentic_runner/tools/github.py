import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentic_runner.tools.process import run_capture, run_capture_streams


class GitHubError(RuntimeError):
    pass


class MergeConflictError(GitHubError):
    """The PR cannot be merged (conflict with its base or not mergeable): the card goes back to its agents."""


# `gh repo view --json` fields and the matching `gh pr merge` flag, in order of preference (research R9).
MERGE_METHODS = (("mergeCommitAllowed", "--merge"), ("squashMergeAllowed", "--squash"), ("rebaseMergeAllowed", "--rebase"))
_CONFLICT_HINTS = ("not mergeable", "conflict", "cannot be cleanly created")
_PR_URL_RE = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/pull/\d+")


def _error_detail(stdout: str, stderr: str) -> str:
    if stderr and stdout:
        return f"{stderr}\n{stdout}"
    return stderr or stdout


def _extract_pr_url(stdout: str, context: str) -> str:
    matches = [line for raw in stdout.splitlines() if (line := raw.strip()) and _PR_URL_RE.fullmatch(line)]
    if len(matches) != 1:
        raise GitHubError(f"{context} did not return a GitHub PR URL: {stdout[:200]}")
    return matches[0]


def _require_gh() -> None:
    if shutil.which("gh") is None:
        raise GitHubError("GitHub CLI (gh) is not installed; cannot manage the pull request")


async def _gh(repo: Path, *args: str) -> str:
    _require_gh()
    code, out, err = await run_capture_streams(["gh", *args], repo)
    if code != 0:
        raise GitHubError(f"gh {' '.join(args[:2])} failed: {_error_detail(out, err)}")
    return out


async def ensure_pull_request(
    repo: Path, branch: str, base: str, title: str, body: str = "", *, draft: bool = False
) -> str:
    """Returns the URL of the branch's open PR, pushing the branch and creating the PR if needed (uses `gh`).

    An existing PR of the branch is reused as is (draft or not); `draft` only applies to a new one.
    """
    _require_gh()
    code, out, _ = await run_capture_streams(["gh", "pr", "view", branch, "--json", "url", "--jq", ".url"], repo)
    if code == 0 and out:
        return _extract_pr_url(out, "gh pr view")
    code, out = await run_capture(["git", "push", "--set-upstream", "origin", branch], repo)
    if code != 0:
        raise GitHubError(f"git push failed: {out}")
    command = ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body or title]
    if draft:
        command.append("--draft")
    code, out, err = await run_capture_streams(command, repo)
    if code != 0:
        raise GitHubError(f"gh pr create failed: {_error_detail(out, err)}")
    return _extract_pr_url(out, "gh pr create")


async def pull_request_url(repo: Path, branch: str) -> str | None:
    """URL of the branch's PR, read only (`gh pr view`); None when the branch has none or `gh` cannot tell."""
    if shutil.which("gh") is None:
        return None
    code, out, _ = await run_capture_streams(["gh", "pr", "view", branch, "--json", "url"], repo)
    if code != 0:
        return None
    try:
        url = json.loads(out).get("url")
    except (ValueError, AttributeError):
        return None
    if not isinstance(url, str):
        return None
    stripped = url.strip()
    return stripped if _PR_URL_RE.fullmatch(stripped) else None


async def edit_pull_request_body(repo: Path, branch: str, body: str) -> None:
    """Updates the body of the branch's PR via `gh pr edit`."""
    await _gh(repo, "pr", "edit", branch, "--body", body)


async def _merged_pull_request_url(repo: Path, branch: str) -> str | None:
    """URL of the branch's PR when it is already MERGED (e.g. merged by an agent); else None."""
    code, out, _ = await run_capture_streams(["gh", "pr", "view", branch, "--json", "state,url"], repo)
    if code != 0 or not out:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("state") != "MERGED":
        return None
    url = data.get("url")
    if not isinstance(url, str):
        return None
    stripped = url.strip()
    return stripped if _PR_URL_RE.fullmatch(stripped) else None


async def merge_pull_request(repo: Path, branch: str, base: str, title: str = "", body: str = "") -> str | None:
    """Merges the branch into `base` through its PR (feature 029, R9); returns the PR url.

    A branch without commits beyond `origin/<base>` has nothing new to merge: if its PR is already MERGED
    (e.g. merged by an agent before this step), its URL is returned so the card records the merge; otherwise
    None, and no PR is created.
    The method is the first one the repository allows (merge commit, squash, rebase). A PR that cannot be
    merged raises MergeConflictError.
    """
    _require_gh()
    await run_capture(["git", "fetch", "--quiet", "origin", base], repo)
    code, out = await run_capture(["git", "rev-list", "--count", f"origin/{base}..HEAD"], repo)
    if code == 0 and out.strip() == "0":
        return await _merged_pull_request_url(repo, branch)
    url = await ensure_pull_request(repo, branch, base, title or branch, body)
    out = await _gh(repo, "repo", "view", "--json", ",".join(field for field, _ in MERGE_METHODS))
    try:
        allowed = json.loads(out)
    except ValueError as exc:
        raise GitHubError(f"gh repo view returned an unexpected answer: {out[:200]}") from exc
    flag = next((flag for field, flag in MERGE_METHODS if allowed.get(field)), None)
    if flag is None:
        raise GitHubError("The repository allows no merge method")
    code, out, err = await run_capture_streams(["gh", "pr", "merge", branch, flag], repo)
    if code != 0:
        detail = _error_detail(out, err)
        if any(hint in detail.lower() for hint in _CONFLICT_HINTS):
            raise MergeConflictError(f"Pull request {url} cannot be merged into {base}: {detail}")
        raise GitHubError(f"gh pr merge failed: {detail}")
    return url


# ---------- the epic's single ADR comment (epic 3d2480e6, D4) ----------

# GitHub rejects a comment above this many characters; the comment is published whole or not at all.
MAX_GITHUB_COMMENT_CHARS = 65_536
_ADR_MARKER = re.compile(r"<!--\s*agentic-dev:epic-adrs\s+epic_id=\S+\s*-->")
_PR_NUMBER = re.compile(r"/pull/(\d+)")


class CommentTooLargeError(GitHubError):
    """The comment exceeds GitHub's limit: nothing is published, and it is never truncated."""


@dataclass(frozen=True)
class PublishedComment:
    id: int
    url: str


def _is_not_found(error: GitHubError) -> bool:
    text = str(error).lower()
    return "404" in text or "not found" in text


def _comment_of(out: str) -> PublishedComment:
    try:
        data = json.loads(out)
        return PublishedComment(id=int(data["id"]), url=str(data.get("html_url") or ""))
    except (ValueError, KeyError, TypeError) as exc:
        raise GitHubError(f"gh api returned an unexpected answer: {out[:200]}") from exc


async def _api(repo: Path, method: str, endpoint: str, payload: dict[str, str] | None = None) -> str:
    """`gh api` with the payload in a temporary JSON file (`--input`), never in the command line."""
    _require_gh()
    command = ["gh", "api", "--method", method, endpoint]
    if payload is None:
        code, out, err = await run_capture_streams(command, repo)
    else:
        with tempfile.TemporaryDirectory(prefix="agentic-gh-") as folder:
            body_file = Path(folder) / "comment.json"
            body_file.write_text(json.dumps(payload), encoding="utf-8")
            code, out, err = await run_capture_streams([*command, "--input", str(body_file)], repo)
    if code != 0:
        raise GitHubError(f"gh api {method} failed: {_error_detail(out, err)}")
    return out


def _json_documents(out: str) -> list[Any]:
    """The JSON values of `gh api --paginate`, one per page, written back to back."""
    decoder, index, documents = json.JSONDecoder(), 0, []
    while index < len(out):
        if out[index].isspace():
            index += 1
            continue
        value, index = decoder.raw_decode(out, index)
        documents.append(value)
    return documents


async def _find_adr_comment(repo: Path, pr_number: int, marker: str) -> int | None:
    _require_gh()
    code, out, err = await run_capture_streams(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/issues/{pr_number}/comments", "--paginate"], repo
    )
    if code != 0:
        raise GitHubError(f"gh api GET failed: {_error_detail(out, err)}")
    try:
        pages = _json_documents(out)
    except ValueError as exc:
        raise GitHubError(f"gh api returned an unexpected answer: {out[:200]}") from exc
    for page in pages:
        for comment in page if isinstance(page, list) else [page]:
            if isinstance(comment, dict) and marker in str(comment.get("body") or ""):
                return int(comment["id"])
    return None


async def upsert_adr_comment(repo: Path, pr_url: str, body: str, comment_id: int | None = None) -> PublishedComment:
    """Publishes the epic's single ADR comment on the PR, idempotently (D4).

    The comment `comment_id` is updated in place; when it is gone (404) or unknown, the comment carrying the
    marker is looked for among the PR's comments and updated; only then a new one is posted. A body above
    GitHub's limit is refused before any request (CommentTooLargeError).
    """
    if len(body) > MAX_GITHUB_COMMENT_CHARS:
        raise CommentTooLargeError(
            f"O comentário de ADRs tem {len(body)} caracteres; o GitHub aceita no máximo {MAX_GITHUB_COMMENT_CHARS}"
        )
    match = _PR_NUMBER.search(pr_url)
    marker = _ADR_MARKER.search(body)
    if match is None or marker is None:
        raise GitHubError(f"Cannot publish the ADR comment: unexpected PR url or comment without marker ({pr_url})")
    payload = {"body": body}
    if comment_id is not None:
        try:
            return _comment_of(await _api(repo, "PATCH", f"repos/{{owner}}/{{repo}}/issues/comments/{comment_id}", payload))
        except GitHubError as exc:
            if not _is_not_found(exc):
                raise
    found = await _find_adr_comment(repo, int(match.group(1)), marker.group(0))
    if found is not None:
        return _comment_of(await _api(repo, "PATCH", f"repos/{{owner}}/{{repo}}/issues/comments/{found}", payload))
    return _comment_of(await _api(repo, "POST", f"repos/{{owner}}/{{repo}}/issues/{match.group(1)}/comments", payload))


async def delete_adr_comment(repo: Path, comment_id: int) -> None:
    """Removes the epic's ADR comment; one that is already gone (404) counts as removed."""
    try:
        await _api(repo, "DELETE", f"repos/{{owner}}/{{repo}}/issues/comments/{comment_id}")
    except GitHubError as exc:
        if not _is_not_found(exc):
            raise
