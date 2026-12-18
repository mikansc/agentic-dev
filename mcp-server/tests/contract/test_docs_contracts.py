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
