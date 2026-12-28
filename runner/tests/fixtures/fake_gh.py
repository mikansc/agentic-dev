"""A stand-in for the GitHub CLI in runner tests (feature 029, T003).

Put first on PATH by the `fake_gh` fixture as a `gh` script. Its state is a JSON file (FAKE_GH_STATE):

    {"prs": {"<branch>": {"url", "state": "OPEN" | "CLOSED" | "MERGED", "draft", "base", "title", "body",
                          "mergedAt"}},
     "allowed": {"mergeCommitAllowed": true, "squashMergeAllowed": true, "rebaseMergeAllowed": true},
     "fail": {"pr create": "message", ...},   # commands ("pr view", "pr create", "api PATCH", ...) that fail
     "merge_conflict": false,
     "comments": {"<id>": {"id", "pr", "body", "html_url"}},   # PR comments of `gh api`, by id
     "next_comment_id": 1000,
     "calls": [["pr", "create", ...], ...]}   # every invocation, appended

It answers `pr view`, `pr create [--draft]`, `pr edit`, `pr ready`, `pr merge`, `repo view --json` and the comment
endpoints of `api --method <GET|POST|PATCH|DELETE> repos/{owner}/{repo}/issues/...` (body in `--input <file>`).
"""

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

URL = "https://github.com/acme/demo/pull/{n}"


def option(args: list[str], name: str) -> str | None:
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None


def positional(args: list[str]) -> str | None:
    """The first argument after the subcommand that is not an option or an option's value."""
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg.startswith("--"):
            skip = arg not in ("--draft", "--merge", "--squash", "--rebase")
            continue
        return arg
    return None


def api(state: dict[str, Any], args: list[str], save: Any) -> int:
    method = (option(args, "--method") or "GET").upper()
    endpoint = next((a for a in args if a.startswith("repos/")), "")
    if f"api {method}" in state.get("fail", {}):
        save()
        print(state["fail"][f"api {method}"], file=sys.stderr)
        return 1
    comments: dict[str, dict[str, Any]] = state.setdefault("comments", {})
    single = re.fullmatch(r"repos/\{owner\}/\{repo\}/issues/comments/(\d+)", endpoint)
    listing = re.fullmatch(r"repos/\{owner\}/\{repo\}/issues/(\d+)/comments", endpoint)
    payload: dict[str, Any] = {}
    if option(args, "--input"):
        payload = json.loads(Path(option(args, "--input") or "").read_text())
    if single and (comment := comments.get(single.group(1))) is None:
        save()
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        return 1
    if single and method == "PATCH":
        comment["body"] = payload["body"]
        save()
        print(json.dumps(comment))
        return 0
    if single and method == "DELETE":
        del comments[single.group(1)]
        save()
        return 0
    if listing and method == "GET":
        save()
        print(json.dumps([c for c in comments.values() if c["pr"] == int(listing.group(1))]))
        return 0
    if listing and method == "POST":
        number = state["next_comment_id"] = state.get("next_comment_id", 1000) + 1
        pr = int(listing.group(1))
        comments[str(number)] = {
            "id": number,
            "pr": pr,
            "body": payload["body"],
            "html_url": f"{URL.format(n=pr)}#issuecomment-{number}",
        }
        save()
        print(json.dumps(comments[str(number)]))
        return 0
    save()
    print(f"fake gh: unsupported api call {method} {endpoint}", file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    path = Path(os.environ["FAKE_GH_STATE"])
    state: dict[str, Any] = json.loads(path.read_text())
    state.setdefault("calls", []).append(argv)
    prs: dict[str, dict[str, Any]] = state.setdefault("prs", {})
    command = " ".join(argv[:2])
    rest = argv[2:]

    def save() -> None:
        path.write_text(json.dumps(state))

    if argv[:1] == ["api"]:
        return api(state, argv[1:], save)

    if command in state.get("fail", {}):
        save()
        print(state["fail"][command], file=sys.stderr)
        return 1

    if command == "pr view":
        pr = prs.get(positional(rest) or "")
        save()
        if pr is None:
            print("no pull requests found for branch", file=sys.stderr)
            return 1
        if option(rest, "--jq") == ".url":
            print(pr["url"])
        else:
            fields = (option(rest, "--json") or "url").split(",")
            print(json.dumps({field: pr.get(field) for field in fields}))
        return 0
    if command == "pr create":
        head = option(rest, "--head") or ""
        url = URL.format(n=len(prs) + 1)
        prs[head] = {
            "url": url,
            "state": "OPEN",
            "draft": "--draft" in rest,
            "base": option(rest, "--base"),
            "title": option(rest, "--title"),
            "body": option(rest, "--body"),
            "mergedAt": None,
        }
        save()
        print(url)
        return 0
    if command in ("pr edit", "pr ready", "pr merge"):
        pr = prs.get(positional(rest) or "")
        if pr is None:
            save()
            print("no pull requests found", file=sys.stderr)
            return 1
        if command == "pr edit" and option(rest, "--body") is not None:
            pr["body"] = option(rest, "--body")
        elif command == "pr ready":
            pr["draft"] = False
        elif command == "pr merge":
            if state.get("merge_conflict"):
                save()
                print("Pull request is not mergeable: the merge commit cannot be cleanly created", file=sys.stderr)
                return 1
            pr.update(state="MERGED", mergedAt="2026-11-02T12:00:00Z")
        save()
        return 0
    if command == "repo view":
        allowed = state.get("allowed") or {"mergeCommitAllowed": True, "squashMergeAllowed": True, "rebaseMergeAllowed": True}
        save()
        print(json.dumps(allowed))
        return 0
    save()
    print(f"fake gh: unsupported command {argv}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
