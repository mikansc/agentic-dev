"""Issue #601: the documented MCP tool-count gate must inspect every occurrence (case-insensitive),
not only the first lowercase match."""

import re
from pathlib import Path

import pytest
from mcp import Client

from tests.contract.test_tools import (  # noqa: F401 - `mcp` is a fixture
    mcp,
    test_documented_tool_count_and_breakdown_match_the_catalog as gate,
    tools,
)

pytestmark = pytest.mark.anyio

UC037 = "UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md"
US039 = "US039 - Operar Plataforma via Assistentes Externos com Servidor MCP.md"


def _patch_doc(monkeypatch: pytest.MonkeyPatch, filename: str, pattern: str, replacement: str) -> None:
    original = Path.read_text

    def fake_read_text(self: Path, *args: object, **kwargs: object) -> str:
        text = original(self, *args, **kwargs)  # type: ignore[arg-type]
        if self.name == filename:
            mutated, n = re.subn(pattern, replacement, text, count=1)
            assert n == 1, f"mutation target {pattern!r} not found in {filename}"
            return mutated
        return text

    monkeypatch.setattr(Path, "read_text", fake_read_text)


def _line_of(filename: str, needle: str) -> int:
    path = next(Path(__file__).resolve().parents[3].rglob(filename))
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return number
    raise AssertionError(f"{needle!r} not found in {filename}")


async def test_gate_rejects_stale_second_occurrence_in_uc037(mcp: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    stale = len(await tools(mcp)) - 1
    _patch_doc(monkeypatch, UC037, r"Execução das \d+ Tools", f"Execução das {stale} Tools")
    line = _line_of(UC037, "Execução das")
    with pytest.raises(AssertionError, match=rf"UC037.*\.md:{line}: {stale} != "):
        await gate(mcp)


async def test_gate_rejects_stale_capitalized_occurrence_in_us039(
    mcp: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = len(await tools(mcp)) - 1
    _patch_doc(monkeypatch, US039, r"\d+ Tools MCP", f"{stale} Tools MCP")
    line = _line_of(US039, "Tools MCP")
    with pytest.raises(AssertionError, match=rf"US039.*\.md:{line}: {stale} != "):
        await gate(mcp)


async def test_gate_ignores_subset_counts_in_uc037(mcp: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    # The document already carries "5 tools de agentes"; a different subset size must not trip the gate.
    _patch_doc(monkeypatch, UC037, r"5 tools de agentes", "7 tools de agentes")
    await gate(mcp)


async def test_gate_requires_a_total_mention_in_each_document(mcp: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.read_text

    def fake_read_text(self: Path, *args: object, **kwargs: object) -> str:
        text = original(self, *args, **kwargs)  # type: ignore[arg-type]
        if self.name == "PRODUCT.md":
            return re.sub(r"\d+ operações", "várias operações", text)
        return text

    monkeypatch.setattr(Path, "read_text", fake_read_text)
    with pytest.raises(AssertionError, match=r"PRODUCT\.md: no documented total"):
        await gate(mcp)
