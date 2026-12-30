"""RunWarning codes against contracts/run-warning-codes.json (issue #541).

The schema's `Literal` lists exactly the fixture's codes, and the codes the platform emits are a subset of it."""

import ast
import json
import typing
from pathlib import Path

from app.schemas.agents import RunWarning
from app.services import handoffs

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
FIXTURE = ROOT / "contracts" / "run-warning-codes.json"
EMITTERS = (
    APP / "services" / "orchestrator.py",
    APP / "services" / "handoffs.py",
    APP / "services" / "epic_execution.py",
)


def _fixture_codes() -> set[str]:
    return set(json.loads(FIXTURE.read_text(encoding="utf-8"))["codes"])


def _literal_codes() -> set[str]:
    code_type = RunWarning.model_fields["code"].annotation
    literal = next(arg for arg in typing.get_args(code_type) if typing.get_origin(arg) is typing.Literal)
    return set(typing.get_args(literal))


def _module_constants(tree: ast.Module) -> dict[str, str]:
    consts: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            consts.update({t.id: node.value.value for t in node.targets if isinstance(t, ast.Name)})
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            consts[node.target.id] = node.value.value
    return consts


def _constants() -> dict[str, str]:
    consts: dict[str, str] = {}
    for path in APP.rglob("*.py"):
        consts.update(_module_constants(ast.parse(path.read_text(encoding="utf-8"))))
    return consts


def _emitted_codes(trees: list[ast.Module], constants: dict[str, str]) -> set[str]:
    def resolve(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id)
        return None

    codes: set[str] = set()
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value == "code" and (code := resolve(value)):
                        codes.add(code)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute | ast.Name):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                if name == "RunWarning":
                    codes.update(code for kw in node.keywords if kw.arg == "code" and (code := resolve(kw.value)))
    return codes


def test_the_literal_matches_the_fixture() -> None:
    assert _literal_codes() == _fixture_codes()


def test_the_platform_emits_only_codes_in_the_fixture() -> None:
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in EMITTERS]
    emitted = _emitted_codes(trees, _constants())
    assert {"effort_ignored", "handoff_normalized", "handoff_refs_discarded", "envelope_normalized"} <= emitted
    assert emitted - _fixture_codes() == set()
    assert set(handoffs._EXTRA_WARNING_DETAIL) - _fixture_codes() == set()


def test_an_unknown_code_is_caught_by_the_scan() -> None:
    tree = ast.parse(
        'CODE: Final = "codigo_anotado"\n'
        'w = RunWarning(code="novo_codigo")\n'
        'q = agents.RunWarning(code=CODE)\n'
        'd = {"code": "outro_novo"}\n'
    )
    assert _emitted_codes([tree], _module_constants(tree)) == {"novo_codigo", "codigo_anotado", "outro_novo"}
