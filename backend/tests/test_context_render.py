"""The backend's rendering of the variable context, the text the Runner used to render and now only injects (epic 04edd5a0, D11)."""

from app.schemas.handoff import DispatchHandoff
from app.services.context_render import render_handoff

HANDOFF = {
    "column_key": "doing",
    "column_name": "Em andamento",
    "version": 2,
    "content": {
        "summary": "Implementei o login",
        "decisions": ["JWT"],
        "pending": [],
        "risks": ["Sem rate limit"],
        "extras": {"pontos_de_atencao": "Revisar o token"},
    },
    "refs": {
        "files": [
            {"path": "src/a.py", "access": "changed", "change": "modified", "note": "login"},
            {"path": "src/old.py", "access": "changed", "change": "deleted"},
            {"path": "src/b.py", "access": "read"},
        ],
        "commits": [{"sha": "0123456789abcdef", "note": "feat"}],
        "pr_url": "https://github.com/o/r/pull/1",
        "checks": [{"name": "pytest", "result": "passed"}],
    },
}

EXPECTED = """## Contexto recebido

### Resumo
Implementei o login

### Decisões
- JWT

### Pendências
(nenhum)

### Riscos
- Sem rate limit

### Pontos de atencao
Revisar o token

### Referências

Comece pelos arquivos listados; leia outros só se precisar.

#### Alterados
- src/a.py — login
- src/old.py (removido)

#### Lidos e relevantes
- src/b.py

#### Commits
- 0123456 — feat

#### Pull request
- https://github.com/o/r/pull/1

#### Testes e lint
- pytest: passou"""


def test_render_matches_the_expected_text() -> None:
    assert render_handoff(DispatchHandoff.model_validate(HANDOFF)) == EXPECTED


def test_render_without_refs_has_no_references_block() -> None:
    data = {**HANDOFF, "refs": None}
    assert "Referências" not in render_handoff(DispatchHandoff.model_validate(data))


def test_render_handoff_is_neutral_and_never_mentions_column_or_other_agent() -> None:
    text = render_handoff(DispatchHandoff.model_validate(HANDOFF)).lower()
    for forbidden in ("coluna", "column", "próxima coluna", "next column", "outro agente", "other agent"):
        assert forbidden not in text, f"Texto injetado cita '{forbidden}'"
    assert "em andamento" not in text
    assert "doing" not in text
