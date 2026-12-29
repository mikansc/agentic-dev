"""Unit tests of scripts/pr_evidence.py (issue #493), loaded by path: `scripts/` is not a package."""

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pr_evidence.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pr_evidence", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pr_evidence = _load()


@pytest.mark.parametrize(
    "path",
    [
        "frontend/src/components/Foo.test.tsx",
        "frontend/src/hooks/useBar.spec.ts",
        "backend/tests/test_api.py",
        "backend/tests/sub/test_deep.py",
        "runner/tests/test_runner.py",
        "mcp-server/tests/contract/test_tools.py",
    ],
)
def test_test_files_are_recognised(path: str) -> None:
    assert pr_evidence.is_test_file(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "frontend/src/components/Foo.tsx",
        "frontend/src/test/utils.tsx",
        "backend/tests/conftest.py",
        "backend/tests/helpers.py",
        "backend/app/test_like.py",
        "README.md",
    ],
)
def test_other_files_are_not_test_files(path: str) -> None:
    assert pr_evidence.is_test_file(path) is False


@pytest.mark.parametrize(
    "body",
    [
        "## Verificação negativa\n- removi a guarda; test_x falhou",
        "## verificação negativa\n\n* removi a guarda",
        "## Verificacao negativa\n1. removi a guarda",
        "Texto\r\n## Verificação negativa\r\n- ok\r\n## Outra",
        "## Verificação negativa\nNão se aplica: só refatoração de testes",
        "## Verificação negativa\n- [x] test_x falhou sem a correção",
        "## Verificação negativa\n### test_x\n- removi a guarda; falhou\n## Outra",
        "## Verificação negativa\n- Não se aplica: só refatoração",
    ],
)
def test_filled_section_is_accepted(body: str) -> None:
    assert pr_evidence.has_negative_verification(body) is True


@pytest.mark.parametrize(
    "body",
    [
        None,
        "",
        "sem seção",
        "## Verificação negativa",
        "## Verificação negativa\n\n## Próxima",
        "## Verificação negativa\ntexto solto sem lista",
        "## Verificação negativa\n- \n- [ ]",
        "## Verificação negativa\nNão se aplica:",
        "## Verificação negativa\n- Não se aplica:",
        "## Verificação negativa\n### Subtítulo vazio\n## Outra\n- item",
        "### Verificação negativa\n- item",
        "# Verificação negativa\n- item",
        "## Outra\n- item\n## Verificação negativa\n## Fim\n- item",
        "<!--\n## Verificação negativa\n- item\n-->",
        "```\n## Verificação negativa\n- item\n```",
        "## Verificação negativa\n<!-- - item -->",
    ],
)
def test_missing_or_empty_section_is_rejected(body: str | None) -> None:
    assert pr_evidence.has_negative_verification(body) is False


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "backend/tests").mkdir(parents=True)
    (tmp_path / "backend/tests/test_old.py").write_text("x = 1\n")
    (tmp_path / "keep.txt").write_text("k\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "base")
    _git(tmp_path, "checkout", "-b", "feature")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _commit(repo: Path) -> None:
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "change")


def test_main_passes_without_changed_tests(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PR_BODY", raising=False)
    (repo / "keep.txt").write_text("changed\n")
    _commit(repo)
    assert pr_evidence.main(["x", "main"]) == 0


def test_main_fails_when_tests_change_without_section(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_BODY", "descrição sem a seção")
    (repo / "backend/tests/test_new.py").write_text("y = 2\n")
    _commit(repo)
    assert pr_evidence.main(["x", "main"]) == 1


def test_main_passes_when_tests_change_with_section(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_BODY", "## Verificação negativa\n- removi a guarda; test_new falhou")
    (repo / "backend/tests/test_new.py").write_text("y = 2\n")
    _commit(repo)
    assert pr_evidence.main(["x", "main"]) == 0


def test_deleting_a_test_does_not_require_the_section(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_BODY", "")
    (repo / "backend/tests/test_old.py").unlink()
    _commit(repo)
    assert pr_evidence.main(["x", "main"]) == 0


def test_non_ascii_test_path_requires_the_section(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_BODY", "sem seção")
    (repo / "backend/tests/test_ação.py").write_text("y = 2\n")
    _commit(repo)
    assert pr_evidence.main(["x", "main"]) == 1
