"""`agentic-runner setup`, and `start` / `status` without a configuration (D8, CA-01, CA-02)."""

import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agentic_runner import config, daemon
from agentic_runner.cli import app
from agentic_runner.config import RunnerConfig
from tests.conftest import FakeBackend

TOKEN = "agd_pat_abc123SECRETpartThatMustNeverLeak"
OTHER = "agd_pat_zyx987OTHERsecretValue"


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def answers(*lines: str) -> str:
    return "\n".join(lines) + "\n"


def test_setup_with_a_valid_token_writes_a_0600_config(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    result = runner.invoke(
        app, ["setup", "--home", str(home)], input=answers(backend.url, TOKEN, str(tmp_path), "laptop", "n")
    )
    assert result.exit_code == 0, result.output
    assert "Configuração gravada" in result.output and "permissão 600" in result.output
    assert "agd_pat_abc123…" in result.output and "alice" in result.output
    assert TOKEN not in result.output
    path = config.config_path(home)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert config.load_config(home) == RunnerConfig(backend.url, TOKEN, tmp_path.resolve(), "laptop")
    assert backend.requests == [("/api/v1/runner/whoami", f"Bearer {TOKEN}")]


def test_setup_with_a_refused_token_says_why_and_writes_nothing(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path
) -> None:
    backend.refuse(401, "token_revoked")
    home = tmp_path / "home"
    result = runner.invoke(app, ["setup", "--home", str(home)], input=answers(backend.url, TOKEN, str(tmp_path), "pc"))
    assert result.exit_code == 1
    assert "token revogado" in result.output and "Nada foi gravado" in result.output
    assert TOKEN not in result.output
    assert not config.config_path(home).exists()


def test_setup_with_an_unreachable_backend_writes_nothing(runner: CliRunner, tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["setup", "--home", str(tmp_path)], input=answers("http://127.0.0.1:9", TOKEN, str(tmp_path), "pc")
    )
    assert result.exit_code == 1
    assert "backend inacessível" in result.output
    assert not config.config_path(tmp_path).exists()


def test_setup_asks_again_for_a_bad_url_and_a_missing_folder(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path
) -> None:
    result = runner.invoke(
        app,
        ["setup", "--home", str(tmp_path / "h")],
        input=answers("agentic.test", backend.url, "", TOKEN, str(tmp_path / "missing"), str(tmp_path), "pc", "n"),
    )
    assert result.exit_code == 0, result.output
    assert "URL inválida" in result.output
    assert "Informe o token de runner" in result.output
    assert "não existe" in result.output


def test_setup_again_shows_the_current_values_and_keeps_the_token_on_enter(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTIC_RUNNER_HOME", str(tmp_path / "home"))
    config.save_config(tmp_path / "home", RunnerConfig(backend.url, TOKEN, tmp_path, "old-name"))
    result = runner.invoke(app, ["setup"], input=answers("", "", "", "new-name", "n"))
    assert result.exit_code == 0, result.output
    assert "Configuração atual" in result.output and "old-name" in result.output
    assert "Enter mantém agd_pat_abc123…" in result.output
    assert TOKEN not in result.output
    saved = config.load_config(tmp_path / "home")
    assert saved == RunnerConfig(backend.url, TOKEN, tmp_path.resolve(), "new-name")


def test_setup_again_replaces_the_token(runner: CliRunner, backend: FakeBackend, tmp_path: Path) -> None:
    config.save_config(tmp_path, RunnerConfig(backend.url, TOKEN, tmp_path, "pc"))
    result = runner.invoke(app, ["setup", "--home", str(tmp_path)], input=answers("", OTHER, "", "", "n"))
    assert result.exit_code == 0, result.output
    assert OTHER not in result.output
    saved = config.load_config(tmp_path)
    assert saved is not None and saved.token == OTHER


def test_setup_offers_to_start_the_runner(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Path] = []

    def spawn(home: Path, verbose: bool = False) -> int:
        started.append(home)
        return 4321

    monkeypatch.setattr(daemon, "spawn", spawn)
    result = runner.invoke(
        app, ["setup", "--home", str(tmp_path)], input=answers(backend.url, TOKEN, str(tmp_path), "pc", "s")
    )
    assert result.exit_code == 0, result.output
    assert "Iniciar o runner agora?" in result.output
    assert "Runner iniciado (PID 4321)" in result.output
    assert started == [tmp_path.resolve()]


def test_setup_offers_to_restart_a_running_runner(
    runner: CliRunner, backend: FakeBackend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def terminate(home: Path, pid: int) -> bool:
        calls.append(f"terminate {pid}")
        return True

    def spawn(home: Path, verbose: bool = False) -> int:
        calls.append("spawn")
        return 5678

    monkeypatch.setattr(daemon, "running_pid", lambda home: 1234)
    monkeypatch.setattr(daemon, "terminate", terminate)
    monkeypatch.setattr(daemon, "spawn", spawn)
    result = runner.invoke(
        app, ["setup", "--home", str(tmp_path)], input=answers(backend.url, TOKEN, str(tmp_path), "pc", "s")
    )
    assert result.exit_code == 0, result.output
    assert "O runner está rodando (PID 1234). Reiniciar" in result.output
    assert calls == ["terminate 1234", "spawn"]
    assert "Runner iniciado (PID 5678)" in result.output


def test_start_without_config_points_to_setup_and_starts_nothing(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "spawn", lambda *a, **k: pytest.fail("must not start"))
    result = runner.invoke(app, ["start", "--home", str(tmp_path)])
    assert result.exit_code == 1
    assert "agentic-runner setup" in result.output


def test_status_without_config_points_to_setup(runner: CliRunner, tmp_path: Path) -> None:
    result = runner.invoke(app, ["status", "--home", str(tmp_path)])
    assert result.exit_code == 3
    assert "agentic-runner setup" in result.output


@pytest.mark.parametrize("option", ["--token", "--repo", "--server-url", "--root"])
def test_start_no_longer_takes_the_old_options(runner: CliRunner, tmp_path: Path, option: str) -> None:
    result = runner.invoke(app, ["start", "--home", str(tmp_path), option, "x"])
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_start_on_windows_is_not_supported(runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daemon, "SUPPORTED", False)
    result = runner.invoke(app, ["start", "--home", str(tmp_path)])
    assert result.exit_code == 1
    assert "não é suportado no Windows" in result.output
