"""One-line summaries of what a tool call targeted, for the per-step usage record (ADR D3, D4).

Never the raw input (RF-06): a shell command keeps only its program (plus the subcommand of well-known
CLIs), a file tool keeps a path relative to the repository, and any other tool keeps no target at all.
"""

import os
import re
import shlex
from pathlib import Path
from typing import Any

# Programs whose first non-flag word is a subcommand worth recording (`git commit`, `uv run`); any other
# program is recorded alone, since its arguments are as likely to be data as a subcommand.
SUBCOMMAND_PROGRAMS = frozenset(
    {"git", "gh", "npm", "pnpm", "yarn", "uv", "pip", "cargo", "go", "docker", "kubectl", "make", "rtk", "alembic"}
)
# File tools and the input field that holds their path. Glob/Grep point at a directory, and only when given one.
FILE_PATH_FIELDS = {
    "Read": "file_path",
    "Write": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "NotebookEdit": "notebook_path",
    "Glob": "path",
    "Grep": "path",
}
OUTSIDE_REPO = "(fora do repo)"

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUBCOMMAND = re.compile(r"^[a-z][a-z0-9-]*$")
_OPERATORS = set(";&|<>()")


def summarize_target(name: str, tool_input: Any, repo: Path | None) -> str | None:
    """The target of a tool call, or None when only the tool's name is recorded."""
    if not isinstance(tool_input, dict):
        return None
    if name == "Bash":
        return summarize_command(tool_input.get("command"))
    field = FILE_PATH_FIELDS.get(name)
    if field is not None and isinstance(path := tool_input.get(field), str) and path:
        return relative_to_repo(path, repo)
    return None


def summarize_command(command: Any) -> str | None:
    """`FOO=1 git commit -m "x" && git push` → `git commit`: the first segment's program and, for known CLIs, subcommand."""
    if not isinstance(command, str):
        return None
    words = _first_segment(command)
    while words and _ENV_ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words:
        return None
    program = os.path.basename(words[0]) or words[0]
    if program in SUBCOMMAND_PROGRAMS and len(words) > 1 and _SUBCOMMAND.match(words[1]):
        return f"{program} {words[1]}"
    return program


def relative_to_repo(path: str, repo: Path | None) -> str:
    """The path relative to the repository, or `(fora do repo)` for anything outside it (or when unknown)."""
    if repo is None:
        return OUTSIDE_REPO
    normalized = Path(os.path.normpath(path if os.path.isabs(path) else os.path.join(repo, path)))
    for root in (repo, repo.resolve()):
        if normalized.is_relative_to(root):
            return str(normalized.relative_to(root)) or "."
    return OUTSIDE_REPO


def _first_segment(command: str) -> list[str]:
    """Words up to the first unquoted `|`, `&`, `;` or redirection of the command's first line."""
    line = command.strip().split("\n", 1)[0]
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words: list[str] = []
        for word in lexer:
            if set(word) <= _OPERATORS:
                break
            words.append(word)
        return words
    except ValueError:  # unbalanced quote: the leading words are still readable
        words = []
        for word in line.split():
            if set(word) & _OPERATORS:
                break
            words.append(word)
        return words
