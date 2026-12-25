"""One-line summaries of what a tool call targeted, for the per-step usage record (ADR D3, D4).

Never the raw input (RF-06): a shell command keeps only its program (plus the subcommand of well-known
CLIs), a file tool keeps a path relative to the repository, and any other tool keeps no target at all.
"""

import logging
import os
import re
from pathlib import Path
from dataclasses import dataclass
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
# Longest recorded target; a command that reads many files is cut at a whole path (ADR D1).
MAX_TOOL_TARGET_CHARS = 200

# Shell builtins that only set the stage for the real command (`cd x && pytest` is a `pytest` step).
PREFIX_PROGRAMS = frozenset({"cd", "export", "pushd"})

# Programs whose operands are files they read, keyed by how they appear (`rtk read` is two words).
READ_PROGRAMS = frozenset({"cat", "sed", "head", "tail", "nl", "rtk read"})


class _OptionSpec(NamedTuple):
    short_values: frozenset[str]  # short options that take a value, separate or attached (`-n 5`, `-n5`)
    long_values: frozenset[str]  # long options that take a separate value (`--lines 5`; `--lines=5` is one word)


# Options whose value must not be mistaken for a file. An unlisted value option would leak its argument (RNF-01).
_OPTION_SPECS: dict[str, _OptionSpec] = {
    "cat": _OptionSpec(frozenset(), frozenset()),
    "head": _OptionSpec(frozenset("nc"), frozenset({"lines", "bytes"})),
    "tail": _OptionSpec(
        frozenset("ncs"), frozenset({"lines", "bytes", "pid", "sleep-interval", "max-unchanged-stats"})
    ),
    "nl": _OptionSpec(
        frozenset("bdfhilnsvw"),
        frozenset(
            {
                "body-numbering",
                "section-delimiter",
                "footer-numbering",
                "header-numbering",
                "line-increment",
                "join-blank-lines",
                "number-format",
                "number-separator",
                "starting-line-number",
                "number-width",
            }
        ),
    ),
    "sed": _OptionSpec(frozenset("efl"), frozenset({"expression", "file", "line-length"})),
    "rtk read": _OptionSpec(frozenset("lm"), frozenset({"level", "max-lines", "head-lines", "tail-lines"})),
}
_BSD_SED_SUFFIX = re.compile(r"^\.[A-Za-z0-9_.~-]*$")

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUBCOMMAND = re.compile(r"^[a-z][a-z0-9-]*$")
_OPERATORS = set(";&|<>()")
# Shell operators, longest first. `&&`, `;` and the line break separate commands; the pipe, `||`, a lone `&`
# and parentheses end the analysis; anything else is a redirection whose target is never recorded.
_OPERATOR = re.compile(r"&&|\|\||\|&|\||;;|;|&>>|&>|&|<<<|<<-|<<|<&|<>|<|>>|>&|>\||>|\(|\)")
_SEPARATORS = frozenset({"&&", ";"})
_STOPPERS = frozenset({"||", "|&", "|", "&", ";;", "(", ")"})


class _UnknownDir:
    """The sentinel for a working directory that can't be known (a dynamic `cd`, a `cd -`)."""

    def __repr__(self) -> str:
        return "UNKNOWN_DIR"


UNKNOWN_DIR = _UnknownDir()
# Where a command starts: None is the repository root, a Path a known folder, UNKNOWN_DIR an unknown one.
CurrentDir = Path | _UnknownDir | None
_STACK_POSITION = re.compile(r"^[+-]\d+$")


@dataclass(frozen=True)
class TargetSummary:
    """What a tool call targeted; `truncated` when the summary had to leave something out to fit the cap."""

    text: str
    truncated: bool = False


def summarize_target(name: str, tool_input: Any, repo: Path | None, cwd: CurrentDir = None) -> str | None:
    """The target of a tool call, or None when only the tool's name is recorded."""
    summary = describe_target(name, tool_input, repo, cwd)
    return None if summary is None else summary.text


def describe_target(name: str, tool_input: Any, repo: Path | None, cwd: CurrentDir = None) -> TargetSummary | None:
    """`summarize_target` plus whether the summary was cut.

    `cwd` is where a shell command starts; agy's `run_command` carries its own `Cwd`, which wins.
    """
    if not isinstance(tool_input, dict):
        return None
    if name == "Bash":
        return describe_command(tool_input.get("command"), repo, cwd)
    if name == "run_command":
        own = tool_input.get("Cwd") or tool_input.get("cwd")
        return describe_command(
            tool_input.get("CommandLine") or tool_input.get("command"),
            repo,
            Path(own) if isinstance(own, str) and own else cwd,
        )
    if (fields := FILE_PATH_FIELDS.get(name)) is not None:
        for field in fields:
            if isinstance(path := tool_input.get(field), str) and path:
                return TargetSummary(relative_to_repo(path, repo))
    return None


def summarize_command(command: Any, repo: Path | None = None, cwd: CurrentDir = None) -> str | None:
    """`cd x && FOO=1 git commit -m "x" && git push` → `git commit`; `cat src/a.py` → `cat src/a.py`."""
    summary = describe_command(command, repo, cwd)
    return None if summary is None else summary.text


def describe_command(command: Any, repo: Path | None = None, cwd: CurrentDir = None) -> TargetSummary | None:
    """The first real command's program and, for known CLIs, subcommand; for reads, the files read.

    A static `cd`/`pushd` ahead of the command moves the folder its relative paths are read from.
    """
    if not isinstance(command, str):
        return None
    try:
        segments = _segments(command)
    except Exception:  # noqa: BLE001 - best effort (ADR D10): fall back to the first-line reading
        logger.warning("Could not segment a shell command; using its first line", exc_info=True)
        legacy = _legacy_summary(command)
        return None if legacy is None else TargetSummary(legacy)
    first_prefix: str | None = None
    base = _start_dir(repo, cwd)
    for words in segments:
        words = _without_assignments(words)
        if not words:
            continue
        program = os.path.basename(words[0].text) or words[0].text
        if program in PREFIX_PROGRAMS:
            first_prefix = first_prefix or program
            base = _after_prefix(program, words, base)
            continue
        return _describe_segment(program, words, repo, base)
    return None if first_prefix is None else TargetSummary(first_prefix)


# Programs that move the shell's folder; `popd` returns to a folder the parser never saw.
_FOLDER_PROGRAMS = frozenset({"cd", "pushd", "popd"})
# A command starting with one of these may run a `cd` conditionally, in a loop or in a block.
_SHELL_KEYWORDS = frozenset(
    {"if", "then", "else", "elif", "while", "until", "for", "do", "case", "time", "!", "{", "builtin", "command"}
)
# Reserved words that open and close a block: a `cd` anywhere between them may not run, or run many times.
_BLOCK_OPENERS = frozenset({"if", "while", "until", "for", "select", "case", "{"})
_BLOCK_CLOSERS = frozenset({"fi", "done", "esac", "}"})
_RESERVED_WORDS = _SHELL_KEYWORDS | _BLOCK_OPENERS | _BLOCK_CLOSERS
_FOLDER_WORD = re.compile(r"(?<![\w./-])(?:cd|pushd|popd)(?![\w./-])")
_HEREDOC = re.compile(r"(?<!<)<<(?!<)")


def folder_after(command: Any, repo: Path | None, cwd: CurrentDir = None) -> CurrentDir:
    """Where the shell stands after `command`, which started at `cwd` (None is the repository root).

    The answer is a path relative to the repository (None for the root itself, and for a folder outside it,
    where Claude Code resets the shell), or UNKNOWN_DIR when it can't be told: a dynamic `cd`, a `cd` that is
    conditional (even in its own line inside an `if`/`for`/`while`/`case` block), piped, grouped or in the
    body of a here-document. Only a static, absolute `cd` makes an
    unknown folder known again.
    """
    if not isinstance(command, str) or repo is None:
        return cwd
    try:
        return _folder_after(command, repo, cwd)
    except Exception:  # noqa: BLE001 - best effort (ADR D10): without the folder, the next command shows only its program
        logger.warning("Could not follow the folder of a shell command", exc_info=True)
        return UNKNOWN_DIR if _FOLDER_WORD.search(command) else cwd


def _folder_after(command: str, repo: Path, cwd: CurrentDir) -> CurrentDir:
    base = _start_dir(repo, cwd)
    conditional = False  # after a pipe, `||`, `&` or parenthesis, what runs may not change this shell's folder
    depth = 0  # how many `if`/`for`/`while`/`case`/`{` blocks the current command sits in
    for words, ender in _split(_tokenize(command)):
        words = _without_assignments(words)
        if words:
            depth = _block_depth(words, depth)
            program = os.path.basename(words[0].text) or words[0].text
            if program in _FOLDER_PROGRAMS:
                if conditional or depth > 0 or (ender is not None and ender.kind == "stop"):
                    return UNKNOWN_DIR
                base = UNKNOWN_DIR if program == "popd" else _after_prefix(program, words, base)
            elif program in _SHELL_KEYWORDS and any(word.text in _FOLDER_PROGRAMS for word in words):
                return UNKNOWN_DIR
        if ender is not None and ender.kind == "stop":
            conditional = True
    if (heredoc := _HEREDOC.search(command)) is not None and _FOLDER_WORD.search(command, heredoc.end()):
        return UNKNOWN_DIR  # the lexer reads a here-document's body as commands
    return _relative_to(repo, base)


def _block_depth(words: list["_Word"], depth: int) -> int:
    """The block depth after the reserved words leading a command (`then if`, `fi`, `done`...)."""
    for word in words:
        if word.text not in _RESERVED_WORDS:
            break
        if word.text in _BLOCK_OPENERS:
            depth += 1
        elif word.text in _BLOCK_CLOSERS:
            depth = max(depth - 1, 0)
    return depth


def _relative_to(repo: Path, folder: Path | _UnknownDir) -> CurrentDir:
    if isinstance(folder, _UnknownDir):
        return folder
    for root in (repo, repo.resolve()):
        if folder.is_relative_to(root):
            relative = folder.relative_to(root)
            return relative if relative != Path(".") else None
    return None


def _start_dir(repo: Path | None, cwd: CurrentDir) -> Path | _UnknownDir:
    if isinstance(cwd, _UnknownDir):
        return cwd
    if repo is None:
        return cwd or UNKNOWN_DIR
    return repo if cwd is None else Path(os.path.normpath(repo / cwd))


def _after_prefix(program: str, words: list["_Word"], base: Path | _UnknownDir) -> Path | _UnknownDir:
    """The folder after a `cd`/`pushd`; any failure to follow it leaves the folder unknown."""
    if program == "export":
        return base
    try:
        return _after_cd(program, words[1:], base)
    except Exception:  # noqa: BLE001 - best effort (ADR D10)
        logger.warning("Could not follow a %s", program, exc_info=True)
        return UNKNOWN_DIR


def _after_cd(program: str, args: list["_Word"], base: Path | _UnknownDir) -> Path | _UnknownDir:
    flags = {"-L", "-P", "-e", "-@"} if program == "cd" else {"-n"}
    target: _Word | None = None
    options_done = False
    for word in args:
        if not options_done and word.text == "--":
            options_done = True
        elif not options_done and word.text in flags:
            if word.text == "-n":  # `pushd -n` doesn't change the folder
                return base
        else:
            target = word
            break
    if target is None or target.dynamic or target.text == "-":
        return UNKNOWN_DIR  # no operand means $HOME (or the previous folder), which isn't known
    if program == "pushd" and _STACK_POSITION.match(target.text):
        return UNKNOWN_DIR
    if isinstance(base, _UnknownDir):
        return Path(os.path.normpath(target.text)) if os.path.isabs(target.text) else UNKNOWN_DIR
    return Path(os.path.normpath(base / target.text))


def _describe_segment(
    program: str, words: list["_Word"], repo: Path | None, base: Path | _UnknownDir
) -> TargetSummary:
    summary = _program_with_subcommand(program, words)
    if summary in READ_PROGRAMS:
        try:
            if (read := _describe_read(summary, words, repo, base)) is not None:
                return read
        except Exception:  # noqa: BLE001 - best effort (ADR D10): without the files, the program still tells
            logger.warning("Could not read the files of a %s command", summary, exc_info=True)
    return TargetSummary(summary)


def _describe_read(
    program: str, words: list["_Word"], repo: Path | None, base: Path | _UnknownDir
) -> TargetSummary | None:
    """`program path…` for a file-reading command; None (program only) when any operand can't be known."""
    if repo is None:
        return None
    args = words[2:] if program == "rtk read" else words[1:]
    operands = _read_operands(program, args)
    if not operands or any(word.dynamic for word in operands):
        return None
    if isinstance(base, _UnknownDir) and not all(os.path.isabs(word.text) for word in operands):
        return None  # a relative path from an unknown folder would name the wrong file
    folder = None if isinstance(base, _UnknownDir) else base
    paths = list(dict.fromkeys(relative_to_repo(word.text, repo, folder) for word in operands))
    return _fit(program, paths)


def _read_operands(program: str, args: list["_Word"]) -> list["_Word"]:
    """The files among a reader's arguments: no options, option values, `sed` script or stdin marker."""
    spec = _OPTION_SPECS[program]
    is_sed = program == "sed"
    operands: list[_Word] = []
    script_given = options_done = False
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        text = word.text
        if options_done or not text.startswith("-") or text == "-":
            if text != "-":  # a lone `-` is stdin
                operands.append(word)
        elif text == "--":
            options_done = True
        elif text.startswith("--"):
            name, equals, _ = text[2:].partition("=")
            if is_sed and name in ("expression", "file"):
                script_given = True
            if name in spec.long_values and not equals:
                i += 1
        else:
            cluster = text[1:]
            for j, option in enumerate(cluster):
                if is_sed and option in "iI":
                    # GNU keeps the backup suffix attached (`-i.bak`); BSD takes it as the next word,
                    # for both `-i` and its macOS twin `-I`.
                    if j == len(cluster) - 1 and i < len(args) and _is_bsd_sed_suffix(args[i]):
                        i += 1
                    break
                if option in spec.short_values:
                    script_given = script_given or (is_sed and option in "ef")
                    if j == len(cluster) - 1:
                        i += 1
                    break
    if is_sed and not script_given and operands:
        operands.pop(0)  # the first operand is the script
    return operands


def _is_bsd_sed_suffix(word: "_Word") -> bool:
    return word.text == "" or bool(_BSD_SED_SUFFIX.match(word.text))


def _fit(program: str, paths: list[str]) -> TargetSummary:
    """`program p1 p2 …` within the cap: whole paths only, the rest counted as ` (+N)`."""
    text = f"{program} {' '.join(paths)}"
    if len(text) <= MAX_TOOL_TARGET_CHARS:
        return TargetSummary(text)
    for kept in range(len(paths) - 1, 0, -1):
        text = f"{program} {' '.join(paths[:kept])} (+{len(paths) - kept})"
        if len(text) <= MAX_TOOL_TARGET_CHARS:
            return TargetSummary(text, truncated=True)
    return TargetSummary(f"{program} (+{len(paths)})", truncated=True)


def _program_with_subcommand(program: str, words: list["_Word"]) -> str:
    if program in SUBCOMMAND_PROGRAMS and len(words) > 1 and _SUBCOMMAND.match(words[1].text):
        return f"{program} {words[1].text}"
    return program


def _without_assignments(words: list["_Word"]) -> list["_Word"]:
    start = 0
    while start < len(words) and _ENV_ASSIGNMENT.match(words[start].text):
        start += 1
    return words[start:]


def relative_to_repo(path: str, repo: Path | None, base: Path | None = None) -> str:
    """The path relative to the repository, or `(fora do repo)` for anything outside it (or when unknown).

    A relative `path` is read from `base` (the repository itself when omitted).
    """
    if repo is None:
        return OUTSIDE_REPO
    normalized = Path(os.path.normpath(path if os.path.isabs(path) else os.path.join(base or repo, path)))
    for root in (repo, repo.resolve()):
        if normalized.is_relative_to(root):
            return str(normalized.relative_to(root)) or "."
    return OUTSIDE_REPO


class _Word(NamedTuple):
    text: str
    dynamic: bool  # carries a variable, substitution, glob or `~`: its value is only known to the shell


class _Op(NamedTuple):
    kind: str  # "sep" | "stop" | "redir"
    text: str = ""


def _segments(command: str) -> list[list[_Word]]:
    """The words of each command of a shell line, split at `&&`, `;` and line breaks.

    Stops at the first pipe, `||`, `&` or parenthesis. The target of every redirection is dropped.
    """
    segments: list[list[_Word]] = []
    for words, ender in _split(_tokenize(command)):
        segments.append(words)
        if ender is not None and ender.kind == "stop":
            break
    return segments


def _split(tokens: list[_Word | _Op]) -> list[tuple[list[_Word], _Op | None]]:
    """Each command's words with the operator that ended it (None for the last); redirection targets are dropped."""
    commands: list[tuple[list[_Word], _Op | None]] = []
    current: list[_Word] = []
    skip_target = False
    for token in tokens:
        if isinstance(token, _Word):
            if skip_target:
                skip_target = False
            else:
                current.append(token)
            continue
        skip_target = token.kind == "redir"
        if token.kind == "redir":
            continue
        commands.append((current, token))
        current = []
    commands.append((current, None))
    return commands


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
            tokens.append(_Op(kind, op))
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
