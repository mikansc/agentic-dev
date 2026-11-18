"""config.toml of the runner home and the token check against GET /api/v1/runner/whoami (D8)."""

import stat
from pathlib import Path

import pytest

from agentic_runner import config
from agentic_runner.config import ConfigError, RunnerConfig, TokenValidationError
from tests.conftest import FakeBackend

TOKEN = "agd_pat_abc123SECRETpartThatMustNeverLeak"


def sample(root: Path) -> RunnerConfig:
    return RunnerConfig("https://agentic.test", TOKEN, root, 'laptop "da Ana"')


def test_default_home_follows_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGENTIC_RUNNER_HOME", str(tmp_path / "h"))
    assert config.default_home() == tmp_path / "h"
    monkeypatch.delenv("AGENTIC_RUNNER_HOME")
    assert config.default_home() == Path.home() / ".agentic-runner"


def test_clones_dir_is_under_the_home(tmp_path: Path) -> None:
    # Markers of the clones in progress (D7) live in `<home>/clones`.
    assert config.clones_dir(tmp_path) == tmp_path / "clones"


def test_save_writes_0600_inside_a_0700_home_and_loads_back(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = config.save_config(home, sample(tmp_path))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert config.load_config(home) == sample(tmp_path)
    # No temporary file is left behind.
    assert sorted(p.name for p in home.iterdir()) == ["config.toml"]


def test_save_replaces_the_previous_file(tmp_path: Path) -> None:
    config.save_config(tmp_path, sample(tmp_path))
    config.save_config(tmp_path, RunnerConfig("http://other", TOKEN, tmp_path, "pc"))
    loaded = config.load_config(tmp_path)
    assert loaded is not None and (loaded.server_url, loaded.name) == ("http://other", "pc")


def test_missing_config_is_none_and_incomplete_is_an_error(tmp_path: Path) -> None:
    assert config.load_config(tmp_path) is None
    config.config_path(tmp_path).write_text('server_url = "http://x"\n')
    with pytest.raises(ConfigError, match="token"):
        config.load_config(tmp_path)
    config.config_path(tmp_path).write_text("not = = toml")
    with pytest.raises(ConfigError):
        config.load_config(tmp_path)


@pytest.mark.parametrize(
    ("server_url", "expected"),
    [
        ("ws://localhost:8000", "http://localhost:8000"),
        ("wss://agentic.test/ws/runners", "https://agentic.test"),
        ("https://agentic.test/base/", "https://agentic.test/base"),
    ],
)
def test_http_base_url(server_url: str, expected: str) -> None:
    assert config.http_base_url(server_url) == expected


def test_validate_server_url() -> None:
    assert config.validate_server_url(" https://agentic.test/ ") == "https://agentic.test"
    for bad in ("agentic.test", "ftp://x", "http://"):
        with pytest.raises(ValueError):
            config.validate_server_url(bad)


def test_valid_token_returns_the_owner(backend: FakeBackend) -> None:
    who = config.validate_token(backend.url, TOKEN)
    assert (who.github_login, who.token_name, who.token_prefix) == ("alice", "laptop", "agd_pat_abc123")
    assert backend.requests == [("/api/v1/runner/whoami", f"Bearer {TOKEN}")]


@pytest.mark.parametrize(
    ("status", "code", "reason"),
    [
        (401, "token_invalid", "token inválido"),
        (401, "token_revoked", "token revogado"),
        (401, "token_expired", "token expirado"),
        (403, "token_scope_not_runner", "escopo runner"),
        (401, "user_inactive", "desativado"),
        (404, "not_found", "atualize o backend"),
        (500, "boom", "HTTP 500"),
    ],
)
def test_refused_token_says_why_without_the_token(backend: FakeBackend, status: int, code: str, reason: str) -> None:
    backend.refuse(status, code)
    with pytest.raises(TokenValidationError) as caught:
        config.validate_token(backend.url, TOKEN)
    assert reason in str(caught.value)
    assert TOKEN not in str(caught.value)


def test_unreachable_backend(backend: FakeBackend) -> None:
    url = backend.url
    backend.close()
    with pytest.raises(TokenValidationError, match="backend inacessível"):
        config.validate_token(url, TOKEN, timeout=2)
