"""The PR writer rewrites the whole PR body, so the `## Verificação negativa` section the `PR evidence` gate requires
(issue #493) has to be written by it: the preset prompt asks for the section and its two shapes must agree with the
gate (`scripts/pr_evidence.py`, loaded by path because `scripts/` is not a package): an item per test passes, and the
`Pendente:` line written when a test has no evidence keeps the gate red instead of faking a pass."""

import importlib.util
from pathlib import Path
from types import ModuleType

from app.services.agent_presets import PR_WRITER

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pr_evidence.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pr_evidence", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pr_evidence = _load()


def test_pr_writer_prompt_writes_the_gate_section_without_inventing_it() -> None:
    prompt = PR_WRITER.prompt
    assert f'"## {pr_evidence.SECTION}"' in prompt
    assert "NUNCA invente verificação" in prompt
    assert "`Pendente: sem registro de verificação negativa para <arquivos>.`" in prompt


def test_the_item_the_prompt_asks_for_passes_the_gate() -> None:
    body = (
        "## Riscos\nNenhum.\n\n## Verificação negativa\n"
        "- frontend/src/a.test.tsx: removi o guarda de elegibilidade → o teste falhou (handoff do Desenvolvedor)\n"
    )
    assert pr_evidence.has_negative_verification(body) is True


def test_the_pending_line_alone_keeps_the_gate_red() -> None:
    body = (
        "## Riscos\nNenhum.\n\n## Verificação negativa\n"
        "Pendente: sem registro de verificação negativa para frontend/src/a.test.tsx.\n"
    )
    assert pr_evidence.has_negative_verification(body) is False


def test_pr_writer_prompt_consumes_extras_and_handles_create_or_edit() -> None:
    prompt = PR_WRITER.prompt
    assert "único autor" in prompt
    assert "`verificacao_negativa`" in prompt
    assert "`verificacao_negativa (<autor>)`" in prompt
    assert "`como_testar`" in prompt
    assert '"## Como testar"' in prompt
    assert 'escreva "Nenhum." se o extra não estiver presente' in prompt
    assert 'logo depois de "## Como testar"' in prompt
    assert 'logo depois de "## Riscos"' not in prompt

    ordered_sections = [
        '"## Resumo"',
        '"## Decisões"',
        '"## Pendências"',
        '"## Riscos"',
        '"## Como testar"',
        '"## Verificação negativa"',
    ]
    saida = prompt.split("## Saída", maxsplit=1)[1].split("## Como fazer", maxsplit=1)[0]
    saida_positions = [saida.index(section) for section in ordered_sections]
    assert saida_positions == sorted(saida_positions)

    como_fazer = prompt.split("## Como fazer", maxsplit=1)[1]
    step_positions = [como_fazer.index(section) for section in ordered_sections]
    assert step_positions == sorted(step_positions)

    assert "gh pr view" in prompt
    assert "gh repo view --json defaultBranchRef --jq .defaultBranchRef.name" in prompt
    assert "gh pr edit" in prompt
    assert 'gh pr create --base <baseRefName> --head <branch> --title "[<chave>] <título do card>" --body-file -' in prompt
