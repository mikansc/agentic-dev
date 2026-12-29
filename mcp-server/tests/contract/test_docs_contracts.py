"""Guardrails for UC/US contract accuracy (issue #387).

UCs and user stories must document the contracts implemented in the code. The guardrail proposed by
the issue is a rule referenced from AGENTS.md, a checklist item for contract accuracy, and a
deterministic gate that every code path listed in the "Arquivos de Referência no Código" /
"Referências no Código" lines exists in the repository.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
REFERENCE_LINE_RE = re.compile(
    r"^\s*-\s*\*\*(?:Arquivos de Referência no Código|Referências no Código):\*\*\s*(.+)$"
)
BACKTICK_RE = re.compile(r"`([^`]+)`")


def _documented_code_paths() -> list[tuple[str, int, str]]:
    references: list[tuple[str, int, str]] = []
    for folder in ("use-cases", "user-stories"):
        directory = REPO_ROOT / "docs" / folder
        for document in sorted(directory.glob("*.md")):
            if document.name == "README.md":
                continue
            for line_number, line in enumerate(document.read_text(encoding="utf-8").splitlines(), start=1):
                match = REFERENCE_LINE_RE.match(line)
                if match is None:
                    continue
                for token in BACKTICK_RE.findall(match.group(1)):
                    # Partial filenames (e.g. `read.py` inside a parenthesised list) and truncated ADR
                    # prefixes are not repo-relative paths; the gate covers harness code paths.
                    if "/" not in token or token.startswith("docs/adr/"):
                        continue
                    references.append((str(document.relative_to(REPO_ROOT)), line_number, token))
    return references


def test_docs_contract_rule_exists_and_is_referenced_by_agents() -> None:
    rule = REPO_ROOT / ".agents" / "rules" / "docs-contracts.md"
    assert rule.is_file(), "missing .agents/rules/docs-contracts.md"
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert ".agents/rules/docs-contracts.md" in agents, "AGENTS.md does not reference the docs-contracts rule"


def test_checklist_has_contract_accuracy_item() -> None:
    checklist = (REPO_ROOT / ".specify" / "templates" / "checklist-template.md").read_text(encoding="utf-8")
    documentation = checklist.split("## Documentation", 1)[1].split("## Notes", 1)[0]
    items = re.findall(r"^- \[ \] CHK\d+", documentation, re.MULTILINE)
    assert len(items) >= 3, (
        "Documentation checklist still only has CHK007/CHK008; missing explicit contract-accuracy item"
    )


def test_documented_code_reference_paths_exist() -> None:
    missing = [
        f"{document}:{line_number}: {path}"
        for document, line_number, path in _documented_code_paths()
        if not (REPO_ROOT / path).exists()
    ]
    assert missing == [], "UC/US reference code paths that do not exist:\n" + "\n".join(missing)


WS_MESSAGES_FILE = REPO_ROOT / "backend" / "app" / "schemas" / "ws_messages.py"
# Epic 1cc2aba3 (D2, D4, D5, D7, D8, D9, D10, D12): the decisions the product docs and UCs cite as ADRs.
EPIC_7F145A2B_ADR_DECISIONS = ("D1", "D2", "D3", "D4", "D8")
EPIC_1CC2ABA3_ADR_DECISIONS = ("D2", "D4", "D5", "D7", "D8", "D9", "D10", "D12")


def _protocol_constant(name: str) -> int:
    source = WS_MESSAGES_FILE.read_text(encoding="utf-8")
    match = re.search(rf"^{name}\s*=\s*(\d+)", source, re.MULTILINE)
    assert match is not None, f"{name} not found in ws_messages.py"
    return int(match.group(1))


def test_epic_1cc2aba3_adrs_exist() -> None:
    adr_dir = REPO_ROOT / "docs" / "adr"
    missing = [d for d in EPIC_1CC2ABA3_ADR_DECISIONS if not list(adr_dir.glob(f"1cc2aba3-{d}-*.md"))]
    assert missing == [], f"missing ADRs of epic 1cc2aba3 in docs/adr: {missing}"


def test_epic_7f145a2b_adrs_exist_with_implementation_notes() -> None:
    adr_dir = REPO_ROOT / "docs" / "adr"
    missing = [d for d in EPIC_7F145A2B_ADR_DECISIONS if not list(adr_dir.glob(f"7f145a2b-{d}-*.md"))]
    assert missing == [], f"missing ADRs of epic 7f145a2b in docs/adr: {missing}"
    without_notes = [
        path.name
        for d in EPIC_7F145A2B_ADR_DECISIONS
        for path in adr_dir.glob(f"7f145a2b-{d}-*.md")
        if "## Notas de implementação" not in path.read_text(encoding="utf-8")
    ]
    assert without_notes == [], f"ADRs of epic 7f145a2b without implementation notes: {without_notes}"


def test_title_release_note_and_docs_describe_the_detached_title() -> None:
    note = (REPO_ROOT / "docs" / "releases" / "titulo-da-ideia-no-discover.md").read_text(encoding="utf-8")
    mentions = ("PATCH /api/v1/ideas/{id}", "update_idea_text", "update_idea_title", "PUT /api/v1/ideas/{id}/title")
    for expected in mentions:
        assert expected in note, f"release note does not mention {expected}"
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "**Editar** troca só o texto" in readme, "README must say that editing the text keeps the title"
    contract = (REPO_ROOT / "specs" / "019-product-discover-flow" / "contracts" / "discover-api.md").read_text(
        encoding="utf-8"
    )
    assert "| `PUT /ideas/{id}/title` |" in contract, "discover-api contract lacks the PUT /ideas/{id}/title route"
    assert "recalcula `title`" not in contract, "contract still says editing the text recalculates the title"


def test_documented_runner_protocol_matches_code() -> None:
    card_actions_version = _protocol_constant("CARD_ACTIONS_PROTOCOL_VERSION")
    adr_comment_version = _protocol_constant("ADR_COMMENT_PROTOCOL_VERSION")
    version = _protocol_constant("RUNNER_PROTOCOL_VERSION")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"o runner fala o protocolo {version} " in readme, f"README does not state the runner protocol {version}"
    previous_note = (REPO_ROOT / "docs" / "releases" / "acoes-e-skills-dos-agentes.md").read_text(encoding="utf-8")
    assert f"protocolo {card_actions_version}" in previous_note, (
        f"release notes do not state the mandatory runner update to {card_actions_version}"
    )
    assert "obrigatório" in previous_note, "release notes do not mark the runner update as mandatory"
    note = (REPO_ROOT / "docs" / "releases" / "gravacao-opcional-de-adrs.md").read_text(encoding="utf-8")
    assert f"protocolo {adr_comment_version}" in note, (
        f"ADR release note does not state runner protocol {adr_comment_version}"
    )
    assert "não é obrigatório" in note, "ADR release note does not mark the runner update as optional"
