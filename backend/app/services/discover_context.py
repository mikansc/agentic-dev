"""The context of an `awaiting` idea: validation of the Markdown files attached to it (epic a3d8de89, D4/D5).

Pure functions, no database: the backend is the authority of the rules and the frontend mirrors them
(`frontend/src/components/discover/ideaContextFiles.ts`), locked by `contracts/idea-context-file-cases.json`.
A file is checked in this order and refused for the first reason that applies:

    1. extension (`.md` / `.markdown`), name length, and a name
       with control characters or isolated surrogates             -> file_format
    2. only whitespace (`[ \\t\\n\\r\\f]*`), after the BOM            -> file_empty
    3. control characters or isolated surrogates                  -> file_unreadable
    4. same name, ignoring case, as one already in the context    -> file_duplicate
    5. the context already has the maximum of files               -> idea_context_limit
    6. the file does not fit in the characters left               -> idea_context_limit

The files of a batch that were accepted count for the next ones, so a batch never exceeds a limit. The messages
never carry the name or the content of the file: they reach logs and other participants.
"""

import re
from dataclasses import dataclass, field

from app.models.discover import IDEA_CONTEXT_CHARS_MAX, IDEA_FILE_NAME_MAX, IDEA_FILES_MAX

FILE_EXTENSIONS = (".md", ".markdown")
BOM = "﻿"

CODE_FORMAT = "file_format"
CODE_EMPTY = "file_empty"
CODE_UNREADABLE = "file_unreadable"
CODE_DUPLICATE = "file_duplicate"
CODE_LIMIT = "idea_context_limit"

# Not text: C0 controls except tab, line feed, form feed and carriage return; DEL and the C1 controls; and
# surrogates (JSON can carry an isolated one, which no UTF-8 decoder would have produced).
_UNREADABLE = re.compile("[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
# A name takes no control character at all (tab and line feed included) and no surrogate: a NUL cannot be stored
# in Postgres text and an isolated surrogate cannot be encoded in the UTF-8 response.
_BAD_NAME = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
_SURROGATE = re.compile("[\ud800-\udfff]")
_BLANK = re.compile("[ \t\n\r\f]*")


@dataclass(frozen=True, slots=True)
class AcceptedFile:
    name: str
    name_key: str
    content: str
    char_count: int
    byte_size: int


@dataclass(frozen=True, slots=True)
class Rejection:
    name: str
    code: str
    message: str


@dataclass(slots=True)
class ContextUsage:
    """What the idea's context already holds: the keys of the names, the files and the characters."""

    name_keys: set[str] = field(default_factory=set)
    files: int = 0
    chars: int = 0

    def add(self, file: AcceptedFile) -> None:
        self.name_keys.add(file.name_key)
        self.files += 1
        self.chars += file.char_count

    def copy(self) -> "ContextUsage":
        return ContextUsage(set(self.name_keys), self.files, self.chars)


def name_key(name: str) -> str:
    return name.casefold()


def echoed_name(name: str) -> str:
    """The name as a refusal echoes it: isolated surrogates (only JSON can carry them) become U+FFFD."""
    return _SURROGATE.sub("\ufffd", name)


def strip_bom(content: str) -> str:
    return content.removeprefix(BOM)


def format_number(value: int) -> str:
    """`12345` as `12.345`, by hand: the same text in the browser, whatever its locale."""
    return f"{value:,}".replace(",", ".")


FORMAT_MESSAGE = (
    "Só arquivos Markdown (.md ou .markdown) com nome de até 255 caracteres, sem caracteres de controle, são aceitos"
)
EMPTY_MESSAGE = "O arquivo está vazio"
UNREADABLE_MESSAGE = "O arquivo não pôde ser lido como texto (UTF-8)"
DUPLICATE_MESSAGE = "Já existe um arquivo com esse nome no contexto, sem diferenciar maiúsculas de minúsculas"


def _limit_files_message() -> str:
    return f"O contexto já tem {IDEA_FILES_MAX} arquivos, o máximo: não cabe mais nenhum"


def _limit_chars_message(char_count: int, left: int) -> str:
    return (
        f"O arquivo tem {format_number(char_count)} caracteres e o contexto só comporta mais "
        f"{format_number(left)} (máximo de {format_number(IDEA_CONTEXT_CHARS_MAX)})"
    )


def validate_file(name: str, content: str, usage: ContextUsage) -> AcceptedFile | Rejection:
    """The file as it would be stored, or why it is refused; `usage` is read, not changed."""
    if not name.lower().endswith(FILE_EXTENSIONS) or len(name) > IDEA_FILE_NAME_MAX or _BAD_NAME.search(name):
        return Rejection(echoed_name(name), CODE_FORMAT, FORMAT_MESSAGE)
    text = strip_bom(content)
    if _BLANK.fullmatch(text):
        return Rejection(name, CODE_EMPTY, EMPTY_MESSAGE)
    if _UNREADABLE.search(text):
        return Rejection(name, CODE_UNREADABLE, UNREADABLE_MESSAGE)
    key = name_key(name)
    if key in usage.name_keys:
        return Rejection(name, CODE_DUPLICATE, DUPLICATE_MESSAGE)
    if usage.files >= IDEA_FILES_MAX:
        return Rejection(name, CODE_LIMIT, _limit_files_message())
    char_count = len(text)
    left = max(IDEA_CONTEXT_CHARS_MAX - usage.chars, 0)
    if char_count > left:
        return Rejection(name, CODE_LIMIT, _limit_chars_message(char_count, left))
    return AcceptedFile(name, key, text, char_count, len(text.encode("utf-8")))


def validate_files(
    files: list[tuple[str, str]], usage: ContextUsage
) -> tuple[list[AcceptedFile], list[Rejection]]:
    """Checks `(name, content)` pairs in order; each accepted one counts for the next. `usage` is not changed."""
    running = usage.copy()
    accepted: list[AcceptedFile] = []
    rejected: list[Rejection] = []
    for name, content in files:
        result = validate_file(name, content, running)
        if isinstance(result, Rejection):
            rejected.append(result)
        else:
            running.add(result)
            accepted.append(result)
    return accepted, rejected
