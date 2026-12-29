"""Every RunWarning code the runner emits is in contracts/run-warning-codes.json (issue #541).

The scan reads the runner's source with `ast`: dict literals with a `"code"` key and the code argument of
`_handoff_warning(...)`. Names are resolved through module-level string constants of the runner package."""

import ast
import json
from pathlib import Path

import agentic_runner

PACKAGE = Path(agentic_runner.__file__).resolve().parent
FIXTURE = Path(__file__).resolve().parents[2] / "contracts" / "run-warning-codes.json"


def _fixture_codes() -> set[str]:
    return set(json.loads(FIXTURE.read_text(encoding="utf-8"))["codes"])


def _module_constants(tree: ast.Module) -> dict[str, str]:
    consts: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    consts[target.id] = node.value.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            consts[node.target.id] = node.value.value
    return consts


def _emitted_codes(trees: dict[Path, ast.Module]) -> set[str]:
    constants: dict[str, str] = {}
    for tree in trees.values():
        constants.update(_module_constants(tree))

    def resolve(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id)
        return None

    codes: set[str] = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value == "code" and (code := resolve(value)):
                        codes.add(code)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute | ast.Name):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                if name == "_handoff_warning":
                    if len(node.args) >= 2 and (code := resolve(node.args[1])):
                        codes.add(code)
                    else:
                        codes.update(code for kw in node.keywords if kw.arg == "code" and (code := resolve(kw.value)))
    return codes


def _runner_trees() -> dict[Path, ast.Module]:
    return {path: ast.parse(path.read_text(encoding="utf-8")) for path in sorted(PACKAGE.rglob("*.py"))}


def test_the_runner_emits_only_codes_in_the_fixture() -> None:
    assert _emitted_codes(_runner_trees()) - _fixture_codes() == set()


def test_the_scan_finds_the_known_emitters() -> None:
    emitted = _emitted_codes(_runner_trees())
    assert {
        "agent_status_invalid",
        "handoff_extra_truncated",
        "handoff_note_truncated",
        "handoff_retried",
        "tool_flags_missing",
        "write_attempt",
    } <= emitted


def test_an_unknown_code_is_caught_by_the_scan() -> None:
    tree = ast.parse(
        'CODE: Final = "codigo_anotado"\n'
        "def f(w):\n"
        '    w.append({"code": "novo_codigo", "detail": ""})\n'
        '    _handoff_warning(w, code=CODE, detail="")\n'
    )
    assert _emitted_codes({Path("x.py"): tree}) - _fixture_codes() == {"novo_codigo", "codigo_anotado"}
