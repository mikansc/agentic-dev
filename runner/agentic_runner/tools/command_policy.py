"""Shell commands an agent may run, by mode (ADR-0020).

Agents without write access get a list of read commands (local and GitHub, with and without the `rtk`
prefix that a user hook may add) and an explicit deny of the commands with effects outside the worktree,
which the WorkspaceGuard can't undo (push, PRs, releases, publish, `gh api`). Agents with write access
keep every shell command allowed.

Rules use Claude Code's prefix syntax, `Bash(<prefix>:*)`; a deny rule wins over an allow rule.

The operator may add prefixes to these lists in a TOML file (`load_policy`); it never removes a default.
"""

import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
    return [form for p in prefixes for form in ((p,) if p.startswith(f"{RTK} ") else (p, f"{RTK} {p}"))]


def bash_rule(prefix: str) -> str:
    return f"Bash({prefix}:*)"


def shadows(prefix: str, other: str) -> bool:
    """Whether a `Bash(prefix:*)` rule also matches every command of `other`."""
    return other == prefix or other.startswith(f"{prefix} ")


# Separators of the commands in a shell line (pipes, lists, newlines).
COMMAND_SEPARATORS = re.compile(r"\|\||&&|[|;&\n]")


def requires_write(command: str) -> bool:
    """Whether any command of the shell line is one only agents with write access run (`WRITE_ONLY_COMMANDS`)."""
    restricted = with_rtk(WRITE_ONLY_COMMANDS)
    segments = (" ".join(part.split()) for part in COMMAND_SEPARATORS.split(command))
    return any(shadows(prefix, segment) for segment in segments for prefix in restricted)


class PolicyError(ValueError):
    """An invalid permissions file."""


@dataclass(frozen=True)
class CommandPolicy:
    """Command prefixes of agents without write access, allowed (`read_allow`) and denied (`read_deny`), and
    the ones denied to agents with write access (`write_deny`, none by default)."""

    read_allow: tuple[str, ...] = READ_COMMANDS
    read_deny: tuple[str, ...] = WRITE_ONLY_COMMANDS
    write_deny: tuple[str, ...] = ()

    @property
    def extra_rules(self) -> int:
        """How many prefixes the permissions file added to the defaults."""
        added_allow = len(self.read_allow) - len(READ_COMMANDS)
        added_deny = len(self.read_deny) - len(WRITE_ONLY_COMMANDS)
        return added_allow + added_deny + len(self.write_deny)

    def read_only_allowed(self) -> list[str]:
        return [bash_rule(p) for p in [*with_rtk(self.read_allow), *RTK_ONLY_READ_COMMANDS]]

    def read_only_denied(self) -> list[str]:
        return [bash_rule(p) for p in with_rtk(self.read_deny)]

    def write_denied(self) -> list[str]:
        return [bash_rule(p) for p in with_rtk(self.write_deny)]


DEFAULT_POLICY = CommandPolicy()
# Sections and keys of the permissions file.
POLICY_KEYS = {"read_only": {"allow", "deny"}, "write": {"deny"}}


def load_policy(path: Path | None) -> CommandPolicy:
    """The default policy plus the prefixes of the TOML file at `path` (None: the defaults). Format:

        [read_only]
        allow = ["uv run pytest"]   # also allowed to agents without write access
        deny = ["gh pr comment"]    # also denied to them
        [write]
        deny = ["git push --force"] # denied to agents with write access
    """
    if path is None:
        return DEFAULT_POLICY
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"{path}: {exc}") from exc
    lists = _policy_lists(path, data)
    read_allow, read_deny, write_deny = lists["read_only.allow"], lists["read_only.deny"], lists["write.deny"]
    denied = [*with_rtk(WRITE_ONLY_COMMANDS), *with_rtk(read_deny)]
    for prefix in with_rtk(read_allow):
        if blocking := next((d for d in denied if shadows(d, prefix)), None):
            raise PolicyError(f"{path}: read_only.allow {prefix!r} is denied by {blocking!r}")
    return CommandPolicy(
        read_allow=_merge(READ_COMMANDS, read_allow),
        read_deny=_merge(WRITE_ONLY_COMMANDS, read_deny),
        write_deny=_merge((), write_deny),
    )


def _policy_lists(path: Path, data: dict[str, Any]) -> dict[str, list[str]]:
    lists: dict[str, list[str]] = {f"{section}.{key}": [] for section, keys in POLICY_KEYS.items() for key in sorted(keys)}
    for section, table in data.items():
        if section not in POLICY_KEYS:
            raise PolicyError(f"{path}: unknown section [{section}] (expected read_only, write)")
        if not isinstance(table, dict):
            raise PolicyError(f"{path}: [{section}] must be a table")
        for key, value in table.items():
            name = f"{section}.{key}"
            if key not in POLICY_KEYS[section]:
                raise PolicyError(f"{path}: unknown key {name}")
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise PolicyError(f"{path}: {name} must be a list of non-empty strings")
            lists[name] = [" ".join(v.split()) for v in value]
    return lists


def _merge(defaults: tuple[str, ...], extra: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys([*defaults, *extra]))
