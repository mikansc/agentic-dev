"""The daemon log never holds the runner token, only its prefix (D16)."""

import logging
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from agentic_runner import logging_setup
from agentic_runner.logging_setup import mask_token

TOKEN = "agd_pat_abc123SECRETpartThatMustNeverLeak"


@pytest.fixture(autouse=True)
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)


def test_mask_token_keeps_only_the_display_prefix() -> None:
    assert mask_token(TOKEN) == "agd_pat_abc123…"
    assert "SECRET" not in mask_token(TOKEN)
    assert mask_token("short") == "***"
    assert mask_token("agd_pat_abc") == "***"


def test_log_file_rotates_at_5_mb_with_3_backups(tmp_path: Path) -> None:
    path = logging_setup.configure(tmp_path, TOKEN)
    assert path == tmp_path / "runner.log"
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, RotatingFileHandler)
    assert (handler.maxBytes, handler.backupCount) == (5 * 1024 * 1024, 3)


def test_token_is_replaced_by_its_prefix_in_messages_args_and_tracebacks(tmp_path: Path) -> None:
    path = logging_setup.configure(tmp_path, TOKEN)
    log = logging.getLogger("agentic_runner.client")
    log.info("connecting with %s", TOKEN)
    log.warning(f"inline {TOKEN}")
    try:
        raise RuntimeError(f"rejected {TOKEN}")
    except RuntimeError:
        log.exception("failure")
    logging.getLogger("websockets.client").debug("> TEXT %s", TOKEN)
    for handler in logging.getLogger().handlers:
        handler.flush()
    text = path.read_text()
    assert TOKEN not in text
    assert "SECRET" not in text
    assert text.count("agd_pat_abc123…") == 3
    # Timestamped lines.
    assert text.splitlines()[0][:4].isdigit()
