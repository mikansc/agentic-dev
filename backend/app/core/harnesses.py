"""Declarative registry of model/CLI execution harnesses (feature 035)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from app.models.enums import EffortLevel, ModelHarness, ProviderKind

# Canonical display and persistence order of the effort levels each CLI harness accepts (D1, D3).
CLAUDE_EFFORT_LEVELS: tuple[EffortLevel, ...] = (
    EffortLevel.LOW,
    EffortLevel.MEDIUM,
    EffortLevel.HIGH,
    EffortLevel.XHIGH,
    EffortLevel.MAX,
)
AGY_EFFORT_LEVELS: tuple[EffortLevel, ...] = CLAUDE_EFFORT_LEVELS
CODEX_EFFORT_LEVELS: tuple[EffortLevel, ...] = (
    EffortLevel.NONE,
    EffortLevel.MINIMAL,
    EffortLevel.LOW,
    EffortLevel.MEDIUM,
    EffortLevel.HIGH,
    EffortLevel.XHIGH,
)


@dataclass(frozen=True, slots=True)
class HarnessSpec:
    """Immutable specification of a platform-registered execution harness."""

    id: ModelHarness
    label: str
    description: str
    kind: Literal["cli", "api"]
    profile_policy: Literal["none", "optional", "required"]
    allowed_providers: frozenset[ProviderKind] | None
    env_mapping: Mapping[str, str]
    supports_structured_output: bool
    effort_levels: tuple[EffortLevel, ...]
    # Lowest runner protocol version that can run this harness (D13); 0 for platform-only harnesses.
    min_protocol: int = 0


HARNESS_REGISTRY: Mapping[str, HarnessSpec] = MappingProxyType(
    {
        ModelHarness.CLAUDE: HarnessSpec(
            id=ModelHarness.CLAUDE,
            label="CLI Claude + Plataforma",
            description=(
                "Compatível com agentes CLI no Runner (perfil Anthropic opcional ou login local) "
                "e com chamadas estruturadas da plataforma."
            ),
            kind="cli",
            profile_policy="optional",
            allowed_providers=frozenset({ProviderKind.ANTHROPIC}),
            env_mapping=MappingProxyType(
                {
                    "base_url": "ANTHROPIC_BASE_URL",
                    "token": "ANTHROPIC_AUTH_TOKEN",
                }
            ),
            supports_structured_output=True,
            effort_levels=CLAUDE_EFFORT_LEVELS,
            min_protocol=10,
        ),
        ModelHarness.AGY: HarnessSpec(
            id=ModelHarness.AGY,
            label="CLI Antigravity (agy)",
            description="Compatível com agentes CLI no Runner usando o login local da ferramenta agy.",
            kind="cli",
            profile_policy="none",
            allowed_providers=frozenset(),
            env_mapping=MappingProxyType({}),
            supports_structured_output=False,
            effort_levels=AGY_EFFORT_LEVELS,
            min_protocol=10,
        ),
        ModelHarness.CODEX: HarnessSpec(
            id=ModelHarness.CODEX,
            label="CLI Codex (codex)",
            description="Compatível com agentes CLI no Runner usando o login local da ferramenta codex.",
            kind="cli",
            profile_policy="none",
            allowed_providers=frozenset(),
            env_mapping=MappingProxyType({}),
            supports_structured_output=False,
            effort_levels=CODEX_EFFORT_LEVELS,
            min_protocol=23,
        ),
        ModelHarness.LITELLM: HarnessSpec(
            id=ModelHarness.LITELLM,
            label="Exclusivo da Plataforma (API)",
            description=(
                "Exclusivo para chamadas diretas da plataforma; exige perfil de provedor "
                "e não aparece nos agentes CLI."
            ),
            kind="api",
            profile_policy="required",
            allowed_providers=None,
            env_mapping=MappingProxyType({}),
            supports_structured_output=True,
            effort_levels=(),
        ),
    }
)


def list_harnesses() -> list[HarnessSpec]:
    """Return all registered harnesses in canonical display order."""
    return list(HARNESS_REGISTRY.values())


def get_harness(harness_id: str) -> HarnessSpec:
    """Return the `HarnessSpec` for `harness_id`, raising `ValueError` if unknown."""
    spec = HARNESS_REGISTRY.get(harness_id)
    if spec is None:
        raise ValueError(f"Unknown harness: {harness_id!r}")
    return spec


def cli_harnesses() -> frozenset[str]:
    """Return the IDs of all registered harnesses that run on a Local Runner CLI."""
    return frozenset(spec.id.value for spec in HARNESS_REGISTRY.values() if spec.kind == "cli")


def _step_field(step: Any, key: str) -> Any:
    return step.get(key) if isinstance(step, Mapping) else getattr(step, key, None)


def required_harnesses(steps: Iterable[Any]) -> frozenset[str]:
    """Return the CLI harness IDs required by `steps`, ignoring steps with an explicit `command`."""
    required: set[str] = set()
    for step in steps:
        command = _step_field(step, "command")
        if command and (not isinstance(command, str) or command.strip()):
            continue
        raw_harness = _step_field(step, "harness")
        required.add(str(raw_harness) if raw_harness else ModelHarness.CLAUDE.value)
    return frozenset(required)


def missing_harness_error(missing: Iterable[str]) -> str:
    """Format a user-facing PT-BR error explaining which CLI harnesses are missing across online runners."""
    names = sorted({str(name) for name in missing if name})
    if len(names) == 1:
        return (
            f"Nenhum runner online possui o harness CLI '{names[0]}'. "
            "Instale a ferramenta na sua máquina e clique em 'Verificar agora' (ou reinicie o runner)."
        )
    if len(names) > 1:
        joined = ", ".join(names)
        return (
            f"Nenhum runner online possui os harnesses CLI necessários: {joined}. "
            "Instale as ferramentas na sua máquina e clique em 'Verificar agora' (ou reinicie o runner)."
        )
    return "Nenhum runner online possui o harness CLI necessário."
