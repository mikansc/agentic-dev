"""Daemon log: `<home>/runner.log`, rotated at 5 MB with 3 backups, never holding the token (D16).

The token is replaced by its display prefix (`mask_token`) in every record, whatever logger or
argument carries it: the filter runs on the formatted message, exceptions included.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE = "runner.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Personal access tokens start with this; the backend shows the first 6 characters after it (ADR-0007).
PAT_PREFIX = "agd_pat_"
PREFIX_CHARS = 6


def mask_token(token: str) -> str:
    """The token's display prefix, the same the UI shows (`agd_pat_abc123…`); never the secret part."""
    if token.startswith(PAT_PREFIX) and len(token) > len(PAT_PREFIX) + PREFIX_CHARS:
        return token[: len(PAT_PREFIX) + PREFIX_CHARS] + "…"
    return "***"


class RedactTokenFilter(logging.Filter):
    """Swaps the token for its prefix in the record's final message (arguments and traceback too)."""

    def __init__(self, token: str) -> None:
        super().__init__()
        self.token = token
        self.masked = mask_token(token)

    def filter(self, record: logging.LogRecord) -> bool:
        if not self.token:
            return True
        message = record.getMessage()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if self.token in message:
            record.msg, record.args = message.replace(self.token, self.masked), None
        if record.exc_text and self.token in record.exc_text:
            record.exc_text = record.exc_text.replace(self.token, self.masked)
        return True


def configure(home: Path, token: str, *, verbose: bool = False) -> Path:
    """Sends the root logger to `<home>/runner.log` with timestamps and the token filter; returns the path."""
    path = home / LOG_FILE
    handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    # On the handler, not the logger: records of child loggers skip the root logger's own filters.
    handler.addFilter(RedactTokenFilter(token))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    # websockets logs every frame at DEBUG, the RUNNER_REGISTER with the token included.
    logging.getLogger("websockets").setLevel(logging.INFO)
    return path
