"""Text of the variable context a step receives, rendered by the backend (epic 04edd5a0, D5, D11).

Port of the Runner's `render_handoff` (`runner/agentic_runner/handoff.py`): the backend is the only composer, so the
text it records in `agent_run_contexts` is exactly the one the Runner injects, without cutting it. Both run the
cases of `backend/tests/test_context_render.py` against the same expected text.
"""

from typing import Any

from app.schemas.handoff import DispatchHandoff

SECTIONS = (("summary", "Resumo"), ("decisions", "Decisões"), ("pending", "Pendências"), ("risks", "Riscos"))
REFS_GUIDANCE = "Comece pelos arquivos listados; leia outros só se precisar."
_CHANGE_LABELS = {"created": "criado", "modified": "modificado", "deleted": "removido"}
_CHECK_LABELS = {"passed": "passou", "failed": "falhou", "not_run": "não executado"}


def extra_title(key: str) -> str:
    """Heading of an extra: its key as words (`pontos_de_atencao` -> `Pontos de atencao`)."""
    return key.replace("_", " ").capitalize()


def _with_note(line: str, ref: dict[str, Any]) -> str:
    note = ref.get("note")
    return f"{line} — {note}" if note else line


def _changed_line(ref: dict[str, Any]) -> str:
    if ref.get("change") == "renamed":
        return _with_note(f"- {ref['previous_path']} → {ref['path']} (renomeado)", ref)
    label = _CHANGE_LABELS.get(ref.get("change") or "")
    return _with_note(f"- {ref['path']}" + (f" ({label})" if label == "removido" else ""), ref)


def render_refs(refs: dict[str, Any] | None) -> str | None:
    """The "### Referências" block, or None when there is nothing to point at."""
    if not refs:
        return None
    files = refs.get("files") or []
    changed = [f for f in files if f.get("access") == "changed"]
    read = [f for f in files if f.get("access") != "changed"]
    commits = refs.get("commits") or []
    checks = refs.get("checks") or []
    groups: list[str] = []
    if changed:
        groups.append("#### Alterados\n" + "\n".join(_changed_line(f) for f in changed))
    if read:
        groups.append("#### Lidos e relevantes\n" + "\n".join(_with_note(f"- {f['path']}", f) for f in read))
    if commits:
        groups.append("#### Commits\n" + "\n".join(_with_note(f"- {c['sha'][:7]}", c) for c in commits))
    if refs.get("pr_url"):
        groups.append(f"#### Pull request\n- {refs['pr_url']}")
    if checks:
        lines = [_with_note(f"- {c['name']}: {_CHECK_LABELS.get(c['result'], c['result'])}", c) for c in checks]
        groups.append("#### Testes e lint\n" + "\n".join(lines))
    if not groups:
        return None
    return "\n\n".join(["### Referências", REFS_GUIDANCE, *groups])


def render_handoff(handoff: DispatchHandoff) -> str:
    """Prompt section of a consumed handoff: column name, composed content and optional references."""
    data = handoff.model_dump(mode="json", exclude_none=True)
    content = data["content"]
    parts = [f"## Handoff da coluna {data.get('column_name') or data['column_key']}"]
    for field, title in SECTIONS:
        if field == "summary":
            body = content.get("summary", "")
        else:
            body = "\n".join(f"- {item}" for item in content.get(field) or []) or "(nenhum)"
        parts.append(f"### {title}\n{body}")
    extras = content.get("extras") or {}
    for key in sorted(extras):
        parts.append(f"### {extra_title(key)}\n{extras[key]}")
    if refs := render_refs(data.get("refs")):
        parts.append(refs)
    return "\n\n".join(parts)
