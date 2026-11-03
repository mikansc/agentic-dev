"""Shell commands an agent may run, by mode (ADR-0020).

Agents without write access get a list of read commands (local and GitHub, with and without the `rtk`
prefix that a user hook may add) and an explicit deny of the commands with effects outside the worktree,
which the WorkspaceGuard can't undo (push, PRs, releases, publish, `gh api`). Agents with write access
keep every shell command allowed.

Rules use Claude Code's prefix syntax, `Bash(<prefix>:*)`; a deny rule wins over an allow rule.
"""

from collections.abc import Iterable
from dataclasses import dataclass

RTK = "rtk"

# Read commands for agents without write access, also allowed behind `rtk`. `find`, `sed` and `awk` stay out
# (`-exec`/`-delete`, `-i` and `system()` run or change anything), and so does `rtk proxy <cmd>`.
READ_COMMANDS: tuple[str, ...] = (
    "git status", "git diff", "git log", "git show", "git grep", "git blame", "git ls-files", "git ls-tree",
    "git rev-parse", "git merge-base", "git cat-file", "git describe", "git branch --show-current",
    "git branch --list", "git remote -v",
    "gh pr view", "gh pr diff", "gh pr list", "gh pr checks", "gh pr status", "gh issue view", "gh issue list",
    "gh repo view", "gh run list", "gh run view", "gh release list", "gh release view", "gh search", "gh status",
    "gh auth status",
    "ls", "cat", "head", "tail", "wc", "grep", "rg", "tree", "sort", "uniq", "cut", "jq",
)
# rtk's own read commands (no plain equivalent).
RTK_ONLY_READ_COMMANDS: tuple[str, ...] = (
    "rtk gain", "rtk discover", "rtk ls", "rtk grep", "rtk find", "rtk read", "rtk tree", "rtk --version",
)
# Commands with effects outside the worktree: only agents with write access run them.
WRITE_ONLY_COMMANDS: tuple[str, ...] = (
    "git push",
    "gh pr create", "gh pr merge", "gh pr close", "gh pr reopen", "gh pr edit", "gh pr comment", "gh pr review",
    "gh pr ready",
    "gh issue create", "gh issue edit", "gh issue close", "gh issue reopen", "gh issue delete", "gh issue comment",
    "gh issue transfer", "gh issue lock", "gh issue unlock", "gh issue pin", "gh issue unpin", "gh issue develop",
    "gh repo create", "gh repo edit", "gh repo delete", "gh repo fork", "gh repo rename", "gh repo archive",
    "gh repo unarchive", "gh repo sync",
    "gh release create", "gh release edit", "gh release delete", "gh release upload", "gh release delete-asset",
    "gh label create", "gh label edit", "gh label delete", "gh label clone",
    "gh secret set", "gh secret delete", "gh variable set", "gh variable delete",
    "gh workflow run", "gh workflow enable", "gh workflow disable",
    "gh run rerun", "gh run cancel", "gh run delete",
    "gh api",
    "npm publish", "pnpm publish", "yarn publish", "cargo publish", "uv publish", "poetry publish", "twine upload",
    "gem push",
)


def with_rtk(prefixes: Iterable[str]) -> list[str]:
    """Each prefix and its `rtk <prefix>` form (a user hook may rewrite `git …` into `rtk git …`)."""
    return [form for prefix in prefixes for form in (prefix, f"{RTK} {prefix}")]


def bash_rule(prefix: str) -> str:
    return f"Bash({prefix}:*)"


@dataclass(frozen=True)
class CommandPolicy:
    """Command prefixes of agents without write access: allowed (`read_allow`) and denied (`read_deny`)."""

    read_allow: tuple[str, ...] = READ_COMMANDS
    read_deny: tuple[str, ...] = WRITE_ONLY_COMMANDS

    def read_only_allowed(self) -> list[str]:
        return [bash_rule(p) for p in [*with_rtk(self.read_allow), *RTK_ONLY_READ_COMMANDS]]

    def read_only_denied(self) -> list[str]:
        return [bash_rule(p) for p in with_rtk(self.read_deny)]


DEFAULT_POLICY = CommandPolicy()
