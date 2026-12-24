"""One-line summaries of what a tool call targeted, for the per-step usage record (ADR D3, D4).

Never the raw input (RF-06): a shell command keeps only its program (plus the subcommand of well-known
CLIs), a file tool keeps a path relative to the repository, and any other tool keeps no target at all.
"""

import logging
import os
import re
from pathlib import Path
from typing import Any, NamedTuple

logger = logging.getLogger(__name__)

# Programs whose first non-flag word is a subcommand worth recording (`git commit`, `uv run`); any other
# program is recorded alone, since its arguments are as likely to be data as a subcommand.
SUBCOMMAND_PROGRAMS = frozenset(
    {"git", "gh", "npm", "pnpm", "yarn", "uv", "pip", "cargo", "go", "docker", "kubectl", "make", "rtk", "alembic"}
)
# File tools and the candidate input fields that hold their path (Claude Code + agy tools).
# Glob/Grep/list_dir/find_by_name/grep_search point at a directory, and only when given one.
FILE_PATH_FIELDS: dict[str, tuple[str, ...]] = {
    "Read": ("file_path",),
    "Write": ("file_path",),
    "Edit": ("file_path",),
    "MultiEdit": ("file_path",),
    "NotebookEdit": ("notebook_path",),
    "Glob": ("path",),
    "Grep": ("path",),
    "view_file": ("Path", "AbsolutePath", "file_path"),
    "read_file": ("Path", "AbsolutePath", "file_path"),
    "write_to_file": ("TargetFile", "Path", "file_path"),
    "write_file": ("TargetFile", "Path", "file_path"),
    "replace_file_content": ("TargetFile", "Path", "file_path"),
    "multi_replace_file_content": ("TargetFile", "Path", "file_path"),
    "edit_file": ("TargetFile", "Path", "file_path"),
    "list_dir": ("DirectoryPath", "SearchDirectory", "SearchPath", "path"),
    "find_by_name": ("DirectoryPath", "SearchDirectory", "SearchPath", "path"),
    "grep_search": ("DirectoryPath", "SearchDirectory", "SearchPath", "path"),
}
OUTSIDE_REPO = "(fora do repo)"

# Shell builtins that only set the stage for the real command (`cd x && pytest` is a `pytest` step).
PREFIX_PROGRAMS = frozenset({"cd", "export", "pushd"})

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUBCOMMAND = re.compile(r"^[a-z][a-z0-9-]*$")
_OPERATORS = set(";&|<>()")
# Shell operators, longest first. `&&`, `;` and the line break separate commands; the pipe, `||`, a lone `&`
# and parentheses end the analysis; anything else is a redirection whose target is never recorded.
_OPERATOR = re.compile(r"&&|\|\||\|&|\||;;|;|&>>|&>|&|<<<|<<-|<<|<&|<>|<|>>|>&|>\||>|\(|\)")
_SEPARATORS = frozenset({"&&", ";"})
_STOPPERS = frozenset({"||", "|&", "|", "&", ";;", "(", ")"})


def summarize_target(name: str, tool_input: Any, repo: Path | None) -> str | None:
    """The target of a tool call, or None when only the tool's name is recorded."""
    if not isinstance(tool_input, dict):
        return None
    if name == "Bash":
        return summarize_command(tool_input.get("command"))
    if name == "run_command":
        return summarize_command(tool_input.get("CommandLine") or tool_input.get("command"))
    if (fields := FILE_PATH_FIELDS.get(name)) is not None:
        for field in fields:
            if isinstance(path := tool_input.get(field), str) and path:
                return relative_to_repo(path, repo)
    return None


def summarize_command(command: Any) -> str | None:
    """`cd x && FOO=1 git commit -m "x" && git push` → `git commit`: the first real command's program and, for known CLIs, subcommand."""
    if not isinstance(command, str):
        return None
    try:
        segments = _segments(command)
    except Exception:  # noqa: BLE001 - best effort (ADR D10): fall back to the first-line reading
        logger.warning("Could not segment a shell command; using its first line", exc_info=True)
        return _legacy_summary(command)
    first_prefix: str | None = None
    for words in segments:
        words = _without_assignments(words)
        if not words:
            continue
        program = os.path.basename(words[0].text) or words[0].text
        if program in PREFIX_PROGRAMS:
            first_prefix = first_prefix or program
            continue
        return _program_with_subcommand(program, words)
    return first_prefix


def _program_with_subcommand(program: str, words: list["_Word"]) -> str:
    if program in SUBCOMMAND_PROGRAMS and len(words) > 1 and _SUBCOMMAND.match(words[1].text):
        return f"{program} {words[1].text}"
    return program


def _without_assignments(words: list["_Word"]) -> list["_Word"]:
    start = 0
    while start < len(words) and _ENV_ASSIGNMENT.match(words[start].text):
        start += 1
    return words[start:]


def relative_to_repo(path: str, repo: Path | None) -> str:
    """The path relative to the repository, or `(fora do repo)` for anything outside it (or when unknown)."""
    if repo is None:
        return OUTSIDE_REPO
    normalized = Path(os.path.normpath(path if os.path.isabs(path) else os.path.join(repo, path)))
    for root in (repo, repo.resolve()):
        if normalized.is_relative_to(root):
            return str(normalized.relative_to(root)) or "."
    return OUTSIDE_REPO


class _Word(NamedTuple):
    text: str
    dynamic: bool  # carries a variable, substitution, glob or `~`: its value is only known to the shell


class _Op(NamedTuple):
    kind: str  # "sep" | "stop" | "redir"


def _segments(command: str) -> list[list[_Word]]:
    """The words of each command of a shell line, split at `&&`, `;` and line breaks.

    Stops at the first pipe, `||`, `&` or parenthesis. The target of every redirection is dropped.
    """
    segments: list[list[_Word]] = []
    current: list[_Word] = []
    skip_target = False
    for token in _tokenize(command):
        if isinstance(token, _Word):
            if skip_target:
                skip_target = False
            else:
                current.append(token)
            continue
        skip_target = token.kind == "redir"
        if token.kind == "redir":
            continue
        segments.append(current)
        current = []
        if token.kind == "stop":
            return segments
    segments.append(current)
    return segments


def _tokenize(command: str) -> list[_Word | _Op]:
    """A small shell lexer: words with a `dynamic` mark, and the operators that matter to the summary.

    Lenient on purpose: an unterminated quote runs to the end of the line instead of failing.
    """
    text = command.replace("\\\r\n", "").replace("\\\n", "")
    tokens: list[_Word | _Op] = []
    buf: list[str] = []
    in_word = dynamic = quoted = False

    def flush() -> None:
        nonlocal in_word, dynamic, quoted
        if in_word:
            tokens.append(_Word("".join(buf), dynamic))
        buf.clear()
        in_word = dynamic = quoted = False

    i, n = 0, len(text)
    while i < n:
        char = text[i]
        if char in " \t\r":
            flush()
            i += 1
        elif char == "\n":
            flush()
            tokens.append(_Op("sep"))
            i += 1
        elif char == "#" and not in_word:
            while i < n and text[i] != "\n":
                i += 1
        elif char == "'":
            end = text.find("'", i + 1)
            end = n if end < 0 else end
            buf.append(text[i + 1 : end])
            in_word = quoted = True
            i = end + 1
        elif char == '"':
            i += 1
            in_word = quoted = True
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n and text[i + 1] in '$`"\\':
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if text[i] in "$`":
                    dynamic = True
                buf.append(text[i])
                i += 1
            i += 1
        elif char == "\\":
            if i + 1 < n:
                buf.append(text[i + 1])
                in_word = True
            i += 2
        elif (match := _OPERATOR.match(text, i)) is not None:
            op = match.group()
            if op[0] in "<>" and in_word and not quoted and "".join(buf).isdigit():
                buf.clear()  # `2>&1`: the digit names a file descriptor, not an argument
                in_word = False
            flush()
            kind = "sep" if op in _SEPARATORS else "stop" if op in _STOPPERS else "redir"
            tokens.append(_Op(kind))
            i = match.end()
        else:
            if char in "$`*?[{" or (char == "~" and not in_word):
                dynamic = True
            buf.append(char)
            in_word = True
            i += 1
    flush()
    return tokens


def _legacy_summary(command: str) -> str | None:
    """The pre-segmentation reading: the first line's program, for when the lexer itself fails."""
    words = _first_segment(command)
    while words and _ENV_ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words:
        return None
    program = os.path.basename(words[0]) or words[0]
    if program in SUBCOMMAND_PROGRAMS and len(words) > 1 and _SUBCOMMAND.match(words[1]):
        return f"{program} {words[1]}"
    return program


def _first_segment(command: str) -> list[str]:
    """Words up to the first `|`, `&`, `;` or redirection of the command's first line."""
    words: list[str] = []
    for word in command.strip().split("\n", 1)[0].split():
        if set(word) & _OPERATORS:
            break
        words.append(word)
    return words
