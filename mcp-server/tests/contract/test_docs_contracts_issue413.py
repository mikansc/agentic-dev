"""Regression gate for issue #413: docs-contracts must also cover README/PRODUCT and
specs/**/contracts, and explicit MCP error codes cited in contracts must exist in the backend catalog."""

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ERRORS_FILE = REPO_ROOT / "backend" / "app" / "services" / "errors.py"
MCP_ERROR_TOKEN_RE = re.compile(r"\b(?:conflito|validacao|nao_encontrado|sem_permissao)/([a-z][a-z0-9_]*)")
# Specs of retired features may be rewritten or explicitly allowlisted; the current spec (016) is not.
HISTORICAL_SPEC_PREFIXES = ("004-", "014-")


def _backend_error_codes() -> set[str]:
    tree = ast.parse(ERRORS_FILE.read_text(encoding="utf-8"), filename=str(ERRORS_FILE))
    codes: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "code" for target in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            codes.add(node.value.value)
    return codes


def test_spec_contracts_do_not_cite_obsolete_error_codes() -> None:
    known = _backend_error_codes()
    obsolete: list[str] = []
    for contract in sorted((REPO_ROOT / "specs").glob("*/contracts/*.md")):
        if contract.parents[1].name.startswith(HISTORICAL_SPEC_PREFIXES):
            continue
        for line_number, line in enumerate(contract.read_text(encoding="utf-8").splitlines(), start=1):
            for code in MCP_ERROR_TOKEN_RE.findall(line):
                if code not in known:
                    obsolete.append(f"{contract.relative_to(REPO_ROOT)}:{line_number}: {code}")
    assert obsolete == [], "obsolete error codes in spec contracts:\n" + "\n".join(obsolete)


def test_spec_016_stops_citing_removed_delivery_archived_code() -> None:
    for relative in (
        "specs/016-agent-run-retry-stop/contracts/card-steps-api.md",
        "specs/016-agent-run-retry-stop/tasks.md",
    ):
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert "delivery_archived" not in text, f"{relative} still cites the removed delivery_archived code"


def test_docs_contracts_rule_covers_readme_product_and_spec_contracts() -> None:
    rule = (REPO_ROOT / ".agents" / "rules" / "docs-contracts.md").read_text(encoding="utf-8")
    for scope in ("README.md", "PRODUCT.md", "specs/**/contracts"):
        assert scope in rule, f"docs-contracts rule does not cover {scope}"
    checklist = rule.split("## Checklist de saída de PR de docs", 1)[1]
    assert "specs/**/contracts" in checklist, "docs PR checklist does not mention specs/**/contracts"


def test_ci_runs_docs_contract_gate_on_spec_changes() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    mcp_filter = workflow.split("            mcp-server:", 1)[1].split("            runner:", 1)[0]
    assert "specs/**" in mcp_filter, "mcp-server CI filter ignores changes under specs/**"
