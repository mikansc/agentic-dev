"""Mede o peso de cada parte do primeiro turno de um agente no Claude (épico 1cc2aba3, D1/D14 etapa 1).

Roda o `claude -p` real com um prompt mínimo numa worktree descartável, com as flags que o runner usa
(`read_only_tool_flags`/`write_tool_flags`), em variantes que desligam uma parte de cada vez:

    full              como o runner roda hoje
    no_actions        + `mcp__agentic-dev__*` em --disallowedTools (sem as ferramentas MCP de ações)
    no_skills         + --disable-slash-commands
    no_instructions   CLAUDE.md e AGENTS.md removidos só na cópia
    bare              as três coisas juntas (a base do Claude)

e as variantes que validam mecanismos do épico: `skill_overrides` (D7), `append_prompt_file`,
`exclude_dynamic` e `system_prompt_file` (D10), com a saída registrada ("suportado" ou "não suportado/inválido").

O primeiro passo da saída é lido com o `AgentOutputParser` do
runner; o peso de cada variante é a mediana de `input + cache_read + cache_write` desse passo.

Uso, a partir de `runner/`:

    uv run python scripts/measure_first_turn.py --repo /caminho/do/repo --access read --model claude-sonnet-5-5

Nunca lê `~/.claude`: a CLI roda com `--setting-sources project,local` e sem as variáveis do Claude Code
aninhado. A saída é Markdown em stdout; publique-a no PR (ver docs/runbooks/first-turn-measurement.md).
Códigos de saída: 0 ok; 2 uso inválido (repo, `claude` ausente) ou nenhuma execução válida.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from agentic_runner.harnesses.claude import model_flags, read_only_tool_flags, write_tool_flags
from agentic_runner.tools.agent_output import AgentOutputParser

PROMPT = "Responda apenas com a palavra OK, sem usar nenhuma ferramenta."
MCP_ACTIONS_WILDCARD = "mcp__agentic-dev__*"
INSTRUCTION_FILES = ("CLAUDE.md", "AGENTS.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
# O Claude Code aninhado herda estas variáveis e muda de comportamento: o experimento roda sem elas.
STRIPPED_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
MINIMAL_SYSTEM_PROMPT = "Você é um assistente. Responda apenas OK."
EXPERIMENT_TIMEOUT_SECONDS = 300


class UsageError(Exception):
    """Uso inválido: vira mensagem em stderr e código de saída 2."""


@dataclass(frozen=True)
class Variant:
    name: str
    title: str
    deny_actions: bool = False
    disable_skills: bool = False
    strip_instructions: bool = False
    extra_flags: tuple[str, ...] = ()
    needs_skill_names: bool = False
    needs_prompt_file: str | None = None  # flag que recebe o arquivo de prompt


CORE_VARIANTS = (
    Variant("full", "completa (como o runner)"),
    Variant("no_actions", "sem ações (MCP)", deny_actions=True),
    Variant("no_skills", "sem skills", disable_skills=True),
    Variant("no_instructions", "sem instruções permanentes", strip_instructions=True),
    Variant("bare", "base do Claude", deny_actions=True, disable_skills=True, strip_instructions=True),
)
MECHANISM_VARIANTS = (
    Variant("skill_overrides", "D7: skillOverrides desliga as skills", needs_skill_names=True),
    Variant("append_prompt_file", "D10: --append-system-prompt-file", needs_prompt_file="--append-system-prompt-file"),
    Variant("exclude_dynamic", "D10: --exclude-dynamic-system-prompt-sections", extra_flags=("--exclude-dynamic-system-prompt-sections",)),
    Variant("system_prompt_file", "D10: --system-prompt-file", needs_prompt_file="--system-prompt-file"),
)


@dataclass
class RunResult:
    variant: str
    ok: bool
    exit_code: int
    first_step: tuple[int, int, int] | None = None  # (input, cache_read, cache_write)
    model: str | None = None
    init: dict[str, Any] = field(default_factory=dict)
    stderr: str = ""

    @property
    def total(self) -> int | None:
        return sum(self.first_step) if self.first_step else None


def tool_flag_tokens(access: str) -> list[str]:
    """As flags de ferramentas do runner para o acesso pedido (`read` ou `write`)."""
    flags = write_tool_flags() if access == "write" else read_only_tool_flags()
    return shlex.split(flags)


def with_denied(tokens: list[str], extra: str) -> list[str]:
    """`extra` dentro do `--disallowedTools` existente: uma segunda flag soltaria a negação do runner."""
    if "--disallowedTools" not in tokens:
        return [*tokens, "--disallowedTools", extra]
    index = tokens.index("--disallowedTools") + 1
    return [*tokens[:index], extra, *tokens[index:]]


def build_argv(
    claude_bin: str,
    variant: Variant,
    *,
    access: str,
    model: str | None,
    skill_names: Sequence[str] = (),
    prompt_file: Path | None = None,
) -> list[str]:
    tokens = tool_flag_tokens(access)
    if variant.deny_actions:
        tokens = with_denied(tokens, MCP_ACTIONS_WILDCARD)
    extra = list(variant.extra_flags)
    if variant.disable_skills:
        extra.append("--disable-slash-commands")
    if variant.needs_skill_names:
        extra += ["--settings", json.dumps({"skillOverrides": {name: "off" for name in skill_names}})]
    if variant.needs_prompt_file and prompt_file is not None:
        extra += [variant.needs_prompt_file, str(prompt_file)]
    return [
        claude_bin,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-turns",
        "1",
        *shlex.split(model_flags(model)),
        *tokens,
        *extra,
        "--",
        PROMPT,
    ]


def clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key not in STRIPPED_ENV}


def parse_run(variant: str, exit_code: int, stdout: str, stderr: str, cwd: Path) -> RunResult:
    parser = AgentOutputParser(cwd)
    init: dict[str, Any] = {}
    for line in stdout.splitlines():
        parser.feed(line)
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "system" and event.get("subtype") == "init":
            init = event
    steps = (parser.usage or {}).get("steps") or []
    first = next((s for s in steps if s.get("position") == 1), None)
    ok = exit_code == 0 and first is not None and not parser.is_error
    return RunResult(
        variant=variant,
        ok=ok,
        exit_code=exit_code,
        first_step=(first["input_tokens"], first["cache_read_tokens"], first["cache_write_tokens"]) if first else None,
        model=(first or {}).get("model") or init.get("model"),
        init=init,
        stderr=stderr.strip()[:400],
    )


def run_once(argv: Sequence[str], variant: str, cwd: Path) -> RunResult:
    try:
        proc = subprocess.run(
            list(argv), cwd=cwd, env=clean_env(), capture_output=True, text=True, timeout=EXPERIMENT_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        return RunResult(variant, False, -1, stderr="tempo esgotado")
    return parse_run(variant, proc.returncode, proc.stdout, proc.stderr, cwd)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def make_worktree(repo: Path, target: Path, *, strip_instructions: bool) -> Path:
    """Worktree destacada do HEAD, fora do repositório; as instruções saem só desta cópia."""
    git(repo, "worktree", "add", "--detach", str(target), "HEAD")
    if strip_instructions:
        for name in INSTRUCTION_FILES:
            (target / name).unlink(missing_ok=True)
    return target


def remove_worktree(repo: Path, target: Path) -> None:
    try:
        git(repo, "worktree", "remove", "--force", str(target))
    except subprocess.CalledProcessError:
        shutil.rmtree(target, ignore_errors=True)
        subprocess.run(["git", "-C", str(repo), "worktree", "prune"], check=False, capture_output=True)


def skill_names_of(worktree: Path, init: dict[str, Any]) -> list[str]:
    """Os nomes do evento `init` e de `.claude/skills` da worktree; nunca lê `~/.claude`."""
    names: list[str] = []
    for key in ("skills", "slash_commands"):
        value = init.get(key)
        if isinstance(value, list):
            names += [str(item) for item in value if isinstance(item, str)]
    skills_dir = worktree / ".claude" / "skills"
    if skills_dir.is_dir():
        names += [p.name for p in skills_dir.iterdir() if p.is_dir()]
    return sorted(set(names))


def med(values: Sequence[int]) -> int | None:
    return round(median(values)) if values else None


def totals(results: Sequence[RunResult], variant: str) -> list[int]:
    return [r.total for r in results if r.variant == variant and r.ok and r.total is not None]


def cli_version(claude_bin: str) -> str:
    try:
        proc = subprocess.run([claude_bin, "--version"], capture_output=True, text=True, timeout=30, check=False, env=clean_env())
    except (OSError, subprocess.TimeoutExpired):
        return "desconhecida"
    return proc.stdout.strip() or "desconhecida"


def _fmt(value: int | None) -> str:
    return "—" if value is None else f"{value:,}".replace(",", ".")


def _delta(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a - b


def render(
    results: Sequence[RunResult],
    *,
    version: str,
    access: str,
    requested_model: str | None,
    repeat: int,
    skill_names: Sequence[str],
) -> str:
    models = sorted({r.model for r in results if r.model})
    mid = {v.name: med(totals(results, v.name)) for v in (*CORE_VARIANTS, *MECHANISM_VARIANTS)}
    full, bare = mid["full"], mid["bare"]
    parts = {
        "Ações (MCP)": _delta(full, mid["no_actions"]),
        "Skills": _delta(full, mid["no_skills"]),
        "Instruções permanentes (CLAUDE.md/AGENTS.md)": _delta(full, mid["no_instructions"]),
    }
    known = [v for v in parts.values() if v is not None]
    lines = [
        "# Peso do primeiro turno",
        "",
        f"- CLI: `claude {version}`",
        f"- Modelo: {', '.join(f'`{m}`' for m in models) or 'desconhecido'}"
        + (f" (pedido: `{requested_model}`)" if requested_model else " (padrão da CLI)"),
        f"- Acesso das flags: `{access}`; repetições por variante: {repeat} (mediana, execuções intercaladas)",
        f"- Peso = mediana de entrada + leitura de cache + gravação de cache do passo 1",
        "",
        "## Peso por parte",
        "",
        "| Parte | Tokens | % da completa |",
        "|---|---|---|",
    ]
    for label, value in parts.items():
        pct = f"{value / full * 100:.1f}%" if value is not None and full else "—"
        lines.append(f"| {label} | {_fmt(value)} | {pct} |")
    lines.append(f"| Base do Claude (variante `bare`) | {_fmt(bare)} | {f'{bare / full * 100:.1f}%' if bare and full else '—'} |")
    residual = _delta(full, bare)
    if residual is not None and known:
        lines.append(f"| Interação entre as partes | {_fmt(residual - sum(known))} | — |")
    lines += [f"| **Completa** | {_fmt(full)} | 100% |", "", "## Variantes", "", "| Variante | Execuções válidas | Mediana | Entrada | Leitura | Gravação |", "|---|---|---|---|---|---|"]
    for v in (*CORE_VARIANTS, *MECHANISM_VARIANTS):
        ok = [r for r in results if r.variant == v.name and r.ok and r.first_step]
        steps = [r.first_step for r in ok if r.first_step]
        lines.append(
            f"| `{v.name}` — {v.title} | {len(ok)}/{sum(1 for r in results if r.variant == v.name)} | {_fmt(mid[v.name])} | "
            f"{_fmt(med([s[0] for s in steps]))} | {_fmt(med([s[1] for s in steps]))} | {_fmt(med([s[2] for s in steps]))} |"
        )
    if MECHANISM_VARIANTS:
        lines += ["", "## Mecanismos do épico (D7 e D10)", ""]
        lines += mechanism_lines(results, mid, skill_names)
    return "\n".join(lines) + "\n"


def mechanism_lines(results: Sequence[RunResult], mid: dict[str, int | None], skill_names: Sequence[str]) -> list[str]:
    lines: list[str] = []
    for v in MECHANISM_VARIANTS:
        runs = [r for r in results if r.variant == v.name]
        ok = [r for r in runs if r.ok]
        if not runs:
            continue
        if not ok:
            reason = next((r.stderr for r in runs if r.stderr), "sem saída")
            lines.append(f"- `{v.name}`: **não suportado/inválido** (código {runs[0].exit_code}): {reason}")
            continue
        if v.needs_skill_names and not skill_names:
            lines.append(
                f"- `{v.name}`: **não validado**: nenhuma skill foi descoberta, então a variante rodou sem override"
                " e a medição não vale para o mecanismo"
            )
            continue
        delta = _delta(mid[v.name], mid["full"])
        detail = f"mediana {_fmt(mid[v.name])} ({'+' if (delta or 0) > 0 else ''}{_fmt(delta)} vs completa)"
        if v.needs_skill_names:
            listed = ok[0].init.get("skills")
            if not isinstance(listed, list):
                verdict = "indeterminado (o evento init não traz `skills`)"
            else:
                still = sorted(set(map(str, listed)) & set(skill_names))
                verdict = "validado (nenhuma skill listada)" if not still else f"não validado (ainda listadas: {', '.join(still)})"
            detail += f"; skills no init: {verdict}"
        lines.append(f"- `{v.name}`: suportado, {detail}")
    return lines or ["- Sem variantes de mecanismo executadas."]


def measure(
    repo: Path,
    *,
    claude_bin: str,
    access: str,
    model: str | None,
    repeat: int,
    work_dir: Path,
    include_mechanisms: bool = True,
    log: Callable[[str], None] = lambda message: None,
) -> tuple[list[RunResult], list[str]]:
    """Roda as variantes intercaladas (repetição por repetição) em duas worktrees: intacta e sem instruções."""
    intact = make_worktree(repo, work_dir / "intact", strip_instructions=False)
    stripped = make_worktree(repo, work_dir / "stripped", strip_instructions=True)
    prompt_file = work_dir / "prompt.txt"
    prompt_file.write_text(MINIMAL_SYSTEM_PROMPT, encoding="utf-8")
    results: list[RunResult] = []
    skill_names: list[str] = []
    variants = (*CORE_VARIANTS, *(MECHANISM_VARIANTS if include_mechanisms else ()))
    try:
        for index in range(repeat):
            for variant in variants:
                cwd = stripped if variant.strip_instructions else intact
                argv = build_argv(claude_bin, variant, access=access, model=model, skill_names=skill_names, prompt_file=prompt_file)
                log(f"[{index + 1}/{repeat}] {variant.name}")
                result = run_once(argv, variant.name, cwd)
                results.append(result)
                if variant.name == "full" and result.ok and not skill_names:
                    skill_names = skill_names_of(intact, result.init)
    finally:
        remove_worktree(repo, intact)
        remove_worktree(repo, stripped)
    return results, skill_names


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mede o peso de cada parte do primeiro turno no Claude.")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="repositório git de onde sai a worktree (padrão: cwd)")
    parser.add_argument("--access", choices=("read", "write"), default="read", help="flags de agente de leitura ou escrita")
    parser.add_argument("--model", help="modelo do agente medido (padrão da CLI)")
    parser.add_argument("--repeat", type=int, default=3, help="repetições por variante (padrão 3)")
    parser.add_argument("--claude-bin", default="claude")
    parser.add_argument("--work-dir", type=Path, help="onde ficam as worktrees descartáveis (padrão: diretório temporário)")
    parser.add_argument("--skip-mechanisms", action="store_true", help="não roda as variantes de D7 e D10")
    args = parser.parse_args(argv)
    try:
        repo = args.repo.resolve()
        if args.repeat < 1:
            raise UsageError("--repeat deve ser pelo menos 1")
        if not (repo / ".git").exists():
            raise UsageError(f"{repo} não é a raiz de um repositório git")
        if shutil.which(args.claude_bin) is None:
            raise UsageError(f"`{args.claude_bin}` não está no PATH")
        if args.work_dir is not None:
            args.work_dir.mkdir(parents=True, exist_ok=True)
            base = args.work_dir.resolve()
            if any(base.iterdir()):
                raise UsageError(f"--work-dir {base} não está vazio")
            owned = False
        else:
            base = Path(tempfile.mkdtemp(prefix="measure-first-turn-"))
            owned = True
        try:
            results, names = measure(
                repo,
                claude_bin=args.claude_bin,
                access=args.access,
                model=args.model,
                repeat=args.repeat,
                work_dir=base,
                include_mechanisms=not args.skip_mechanisms,
                log=lambda message: print(message, file=sys.stderr),
            )
        finally:
            if owned:
                shutil.rmtree(base, ignore_errors=True)
        if not any(r.ok for r in results):
            reason = next((r.stderr for r in results if r.stderr), "sem saída")
            raise UsageError(f"nenhuma execução válida; última mensagem: {reason}")
    except (UsageError, subprocess.CalledProcessError) as error:
        print(f"measure_first_turn: {error}", file=sys.stderr)
        return 2
    print(
        render(
            results,
            version=cli_version(args.claude_bin),
            access=args.access,
            requested_model=args.model,
            repeat=args.repeat,
            skill_names=names,
        ),
        end="",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
