"""A stand-in for the GitHub CLI in runner tests (feature 029, T003).

Put first on PATH by the `fake_gh` fixture as a `gh` script. Its state is a JSON file (FAKE_GH_STATE):

    {"prs": {"<branch>": {"url", "state": "OPEN" | "CLOSED" | "MERGED", "draft", "base", "title", "body",
                          "mergedAt"}},
     "allowed": {"mergeCommitAllowed": true, "squashMergeAllowed": true, "rebaseMergeAllowed": true},
     "fail": {"pr create": "message", ...},   # commands ("pr view", "pr create", ...) that fail
     "merge_conflict": false,
     "calls": [["pr", "create", ...], ...]}   # every invocation, appended

It answers `pr view`, `pr create [--draft]`, `pr edit`, `pr ready`, `pr merge` and `repo view --json`.
"""

import json
import os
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


def main(argv: list[str]) -> int:
    path = Path(os.environ["FAKE_GH_STATE"])
    state: dict[str, Any] = json.loads(path.read_text())
    state.setdefault("calls", []).append(argv)
    prs: dict[str, dict[str, Any]] = state.setdefault("prs", {})
    command = " ".join(argv[:2])
    rest = argv[2:]

    def save() -> None:
        path.write_text(json.dumps(state))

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
