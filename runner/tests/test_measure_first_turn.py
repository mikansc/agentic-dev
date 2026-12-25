"""Script de medição do primeiro turno (épico 1cc2aba3, D1): variantes, flags e pesos, com um `claude` falso."""

import importlib.util
import json
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_first_turn.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("measure_first_turn", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["measure_first_turn"] = module
    spec.loader.exec_module(module)
    return module


mft = load_script()

# Um `claude` falso: o peso do passo 1 depende das flags e dos arquivos da worktree, como no real.
FAKE_CLAUDE = """#!{python}
import json, os, sys
argv = sys.argv[1:]
if argv == ["--version"]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)
open(os.environ["FAKE_LOG"], "a").write(json.dumps({{"argv": argv, "cwd": os.getcwd(), "env": sorted(k for k in os.environ if k.startswith("CLAUDE"))}}) + "\\n")
bad = os.environ.get("FAKE_UNSUPPORTED", "")
if bad and bad in argv:
    print("error: unknown option '" + bad + "'", file=sys.stderr)
    sys.exit(1)
weight = 1000
if "--disable-slash-commands" not in argv:
    weight += 500
if "mcp__agentic-dev__*" not in argv:
    weight += 300
if os.path.exists("CLAUDE.md") or os.path.exists("AGENTS.md"):
    weight += 200
skills = [] if any("skillOverrides" in a for a in argv) or "--disable-slash-commands" in argv else ["foo"]
print(json.dumps({{"type": "system", "subtype": "init", "session_id": "s", "model": "fake-model", "skills": skills}}))
usage = {{"input_tokens": 3, "output_tokens": 2, "cache_read_input_tokens": 10, "cache_creation_input_tokens": weight}}
print(json.dumps({{"type": "assistant", "message": {{"id": "m1", "model": "fake-model", "usage": usage, "content": [{{"type": "text", "text": "OK"}}]}}}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "OK", "usage": usage, "total_cost_usd": 0.01}}))
"""


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin" / "claude"
    path.parent.mkdir()
    path.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "fake.log"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    return path


def calls(tmp_path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (tmp_path / "fake.log").read_text().splitlines()]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".claude" / "skills" / "foo").mkdir(parents=True)
    (root / ".claude" / "skills" / "foo" / "SKILL.md").write_text("foo")
    (root / "CLAUDE.md").write_text("regras")
    (root / "AGENTS.md").write_text("regras")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return root


def test_read_flags_reproduce_the_runner_and_actions_denial_joins_its_disallowed_list() -> None:
    plain = mft.build_argv("claude", mft.CORE_VARIANTS[0], access="read", model=None)
    denied = mft.build_argv("claude", mft.CORE_VARIANTS[1], access="read", model=None)
    assert plain[:7] == ["claude", "-p", "--output-format", "stream-json", "--verbose", "--max-turns", "1"]
    assert plain[-2:] == ["--", mft.PROMPT]
    assert "mcp__agentic-dev__*" not in plain
    assert denied.count("--disallowedTools") == 1
    index = denied.index("--disallowedTools")
    assert denied[index + 1] == "mcp__agentic-dev__*" and "Edit,Write,NotebookEdit" in denied
    # As flags originais seguem todas presentes (a negação só acrescenta).
    assert [t for t in denied if t != "mcp__agentic-dev__*"] == plain


def test_write_access_and_model_flags() -> None:
    argv = mft.build_argv("claude", mft.CORE_VARIANTS[2], access="write", model="claude-x")
    assert "acceptEdits" in argv and "--disable-slash-commands" in argv
    assert argv[argv.index("--model") + 1] == "claude-x"
    assert "Edit,Write,NotebookEdit" not in argv


def test_parse_run_reads_the_first_step_with_the_runner_parser(tmp_path: Path) -> None:
    out = "\n".join(
        [
            json.dumps({"type": "system", "subtype": "init", "model": "m", "session_id": "s"}),
            json.dumps({"type": "assistant", "message": {"id": "a", "model": "m", "usage": {"input_tokens": 1, "cache_read_input_tokens": 2, "cache_creation_input_tokens": 4}, "content": []}}),
            json.dumps({"type": "assistant", "message": {"id": "b", "model": "m", "usage": {"input_tokens": 100, "cache_creation_input_tokens": 100}, "content": []}}),
            json.dumps({"type": "result", "subtype": "success", "result": "OK", "usage": {}}),
        ]
    )
    result = mft.parse_run("full", 0, out, "", tmp_path)
    assert result.ok and result.first_step == (1, 2, 4) and result.total == 7 and result.model == "m"


def test_parse_run_fails_without_a_step_or_with_a_bad_exit_code(tmp_path: Path) -> None:
    assert not mft.parse_run("full", 0, "", "", tmp_path).ok
    assert not mft.parse_run("full", 1, "", "error: boom", tmp_path).ok


def test_measure_isolates_each_part_and_never_touches_the_original_repo(
    fake_claude: Path, repo: Path, tmp_path: Path
) -> None:
    results, _ = mft.measure(repo, claude_bin=str(fake_claude), access="read", model=None, repeat=2, work_dir=tmp_path / "work", include_mechanisms=False)
    got = {name: mft.med(mft.totals(results, name)) for name in ("full", "no_actions", "no_skills", "no_instructions", "bare")}
    # Total = 3 + 10 + gravação: base 1000, +500 skills, +300 ações, +200 instruções.
    assert got == {"full": 2013, "no_actions": 1713, "no_skills": 1513, "no_instructions": 1813, "bare": 1013}
    assert all(r.ok for r in results) and len(results) == 10
    # As instruções saíram só da cópia: o repositório original segue com elas e sem worktrees pendentes.
    assert (repo / "CLAUDE.md").exists() and (repo / "AGENTS.md").exists()
    assert not (tmp_path / "work" / "intact").exists() and not (tmp_path / "work" / "stripped").exists()
    worktrees = subprocess.run(["git", "-C", str(repo), "worktree", "list"], capture_output=True, text=True).stdout
    assert worktrees.count("\n") == 1


def test_runs_are_interleaved_and_use_a_clean_environment(fake_claude: Path, repo: Path, tmp_path: Path) -> None:
    mft.measure(repo, claude_bin=str(fake_claude), access="read", model=None, repeat=2, work_dir=tmp_path / "work", include_mechanisms=False)
    logged = calls(tmp_path)
    order = []
    for call in logged:
        argv = call["argv"]
        assert isinstance(argv, list)
        order.append("bare" if "--disable-slash-commands" in argv and "mcp__agentic-dev__*" in argv else "other")
    assert order[:5] == order[5:10]  # cada repetição percorre as 5 variantes antes da seguinte
    assert all("CLAUDECODE" not in call["env"] and "CLAUDE_CODE_ENTRYPOINT" not in call["env"] for call in logged)  # type: ignore[operator]


def test_render_reports_weights_version_and_model(fake_claude: Path, repo: Path, tmp_path: Path) -> None:
    results, names = mft.measure(repo, claude_bin=str(fake_claude), access="read", model="fake-model", repeat=1, work_dir=tmp_path / "work")
    text = mft.render(results, version=mft.cli_version(str(fake_claude)), access="read", requested_model="fake-model", repeat=1, skill_names=names)
    assert "`claude 9.9.9 (Claude Code)`" in text
    assert "Modelo: `fake-model` (pedido: `fake-model`)" in text
    assert "| Ações (MCP) | 300 | 14.9% |" in text
    assert "| Skills | 500 | 24.8% |" in text
    assert "| Instruções permanentes (CLAUDE.md/AGENTS.md) | 200 | 9.9% |" in text
    assert "| Base do Claude (variante `bare`) | 1.013 | 50.3% |" in text
    assert "| **Completa** | 2.013 | 100% |" in text


def test_main_rejects_bad_usage_with_exit_code_2(
    fake_claude: Path, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert mft.main(["--repo", str(tmp_path)]) == 2
    assert mft.main(["--repo", str(repo), "--claude-bin", "claude-que-nao-existe"]) == 2
    assert mft.main(["--repo", str(repo), "--repeat", "0"]) == 2
    assert "measure_first_turn:" in capsys.readouterr().err


def test_main_prints_the_report_and_the_worktrees_are_gone(
    fake_claude: Path, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = mft.main(["--repo", str(repo), "--claude-bin", str(fake_claude), "--repeat", "1", "--work-dir", str(tmp_path / "w")])
    assert code == 0
    assert "# Peso do primeiro turno" in capsys.readouterr().out


def test_main_fails_when_no_run_is_valid(
    fake_claude: Path, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_UNSUPPORTED", "--verbose")
    assert mft.main(["--repo", str(repo), "--claude-bin", str(fake_claude), "--repeat", "1", "--work-dir", str(tmp_path / "w")]) == 2
    assert "nenhuma execução válida" in capsys.readouterr().err


# ---------- Variantes dos mecanismos (D7 e D10) ----------


def variant(name: str) -> object:
    return next(v for v in mft.MECHANISM_VARIANTS if v.name == name)


def test_mechanism_variants_build_the_experimental_flags(tmp_path: Path) -> None:
    prompt = tmp_path / "p.txt"
    overrides = mft.build_argv("claude", variant("skill_overrides"), access="read", model=None, skill_names=["a", "b"])
    settings = json.loads(overrides[overrides.index("--settings") + 1])
    assert settings == {"skillOverrides": {"a": "off", "b": "off"}}
    appended = mft.build_argv("claude", variant("append_prompt_file"), access="read", model=None, prompt_file=prompt)
    assert appended[appended.index("--append-system-prompt-file") + 1] == str(prompt)
    replaced = mft.build_argv("claude", variant("system_prompt_file"), access="read", model=None, prompt_file=prompt)
    assert replaced[replaced.index("--system-prompt-file") + 1] == str(prompt)
    dynamic = mft.build_argv("claude", variant("exclude_dynamic"), access="read", model=None)
    assert "--exclude-dynamic-system-prompt-sections" in dynamic


def test_report_records_the_mechanism_conclusions(fake_claude: Path, repo: Path, tmp_path: Path) -> None:
    results, names = mft.measure(repo, claude_bin=str(fake_claude), access="read", model=None, repeat=1, work_dir=tmp_path / "w")
    assert names == ["foo"]
    text = mft.render(results, version="9", access="read", requested_model=None, repeat=1, skill_names=names)
    section = text.split("## Mecanismos do épico (D7 e D10)")[1]
    assert "`skill_overrides`: suportado" in section and "validado (nenhuma skill listada)" in section
    assert "`append_prompt_file`: suportado" in section and "`exclude_dynamic`: suportado" in section
    assert "| `skill_overrides` — D7" in text


def test_unsupported_flag_is_reported_not_fatal(
    fake_claude: Path, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_UNSUPPORTED", "--exclude-dynamic-system-prompt-sections")
    results, names = mft.measure(repo, claude_bin=str(fake_claude), access="read", model=None, repeat=1, work_dir=tmp_path / "w")
    section = mft.render(results, version="9", access="read", requested_model=None, repeat=1, skill_names=names).split(
        "## Mecanismos do épico (D7 e D10)"
    )[1]
    assert "`exclude_dynamic`: **não suportado/inválido** (código 1): error: unknown option" in section
    assert "`append_prompt_file`: suportado" in section


def test_skill_overrides_without_a_skills_field_is_indeterminate(tmp_path: Path) -> None:
    ok = mft.RunResult("skill_overrides", True, 0, first_step=(1, 1, 1), init={})
    mid = {v.name: None for v in (*mft.CORE_VARIANTS, *mft.MECHANISM_VARIANTS)}
    lines = mft.mechanism_lines([ok], mid, ["foo"])
    assert "indeterminado" in lines[0]


def test_skill_overrides_that_leave_skills_listed_are_not_validated() -> None:
    ok = mft.RunResult("skill_overrides", True, 0, first_step=(1, 1, 1), init={"skills": ["foo"]})
    mid = {v.name: None for v in (*mft.CORE_VARIANTS, *mft.MECHANISM_VARIANTS)}
    assert "não validado (ainda listadas: foo)" in mft.mechanism_lines([ok], mid, ["foo"])[0]


def test_skill_overrides_without_discovered_skills_is_not_validated() -> None:
    ok = mft.RunResult("skill_overrides", True, 0, first_step=(1, 1, 1), init={"skills": []})
    mid = {v.name: None for v in (*mft.CORE_VARIANTS, *mft.MECHANISM_VARIANTS)}
    line = mft.mechanism_lines([ok], mid, [])[0]
    assert "não validado" in line and "suportado" not in line and "validado (nenhuma" not in line


def test_skip_mechanisms_runs_only_the_five_core_variants(fake_claude: Path, repo: Path, tmp_path: Path) -> None:
    results, _ = mft.measure(repo, claude_bin=str(fake_claude), access="read", model=None, repeat=1, work_dir=tmp_path / "w", include_mechanisms=False)
    assert {r.variant for r in results} == {v.name for v in mft.CORE_VARIANTS}
