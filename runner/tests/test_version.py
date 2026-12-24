"""Version resolution from package metadata and CLI `version` command."""

from importlib.metadata import PackageNotFoundError
from pathlib import Path
import tomllib

import pytest
from typer.testing import CliRunner

import agentic_runner
from agentic_runner import __version__, _resolve_version
from agentic_runner.cli import app
from agentic_runner.client import PROTOCOL_VERSION


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert __version__ == data["project"]["version"]


def test_resolve_version_falls_back_to_pyproject(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_name: str) -> str:
        raise PackageNotFoundError(_name)

    monkeypatch.setattr(agentic_runner, "_dist_version", missing)
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert _resolve_version() == data["project"]["version"]


def test_cli_version_prints_package_version() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == __version__


def test_readme_documents_the_current_protocol_and_the_refusal() -> None:
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert f"O runner fala o protocolo {PROTOCOL_VERSION}" in readme
    assert "4426" in readme
    assert "Ordem de implantação" in readme
