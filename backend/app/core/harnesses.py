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
    # Short product name used in user-facing routing errors (D13); falls back to `label` when empty.
    tool_name: str = ""

    @property
    def display_name(self) -> str:
        return self.tool_name or self.label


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
            tool_name="Claude",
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
            tool_name="Antigravity",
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
            min_protocol=24,
            tool_name="Codex",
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


@dataclass(frozen=True, slots=True)
class MissingHarnesses:
    """Why no online machine can run a job, by tool (D7, D11, D12).

    `absent`: tools no machine reports although some machine could run them; `outdated`: tools only a newer
    Runner (`HarnessSpec.min_protocol`) can run; `combined`: every tool exists somewhere but no single machine
    has them all, so the whole chain is listed."""

    absent: tuple[str, ...] = ()
    outdated: tuple[str, ...] = ()
    combined: tuple[str, ...] = ()

    def error(self) -> str:
        """The user-facing PT-BR error for this classification."""
        return missing_harness_error(self.absent, self.outdated, self.combined)


def harness_display_name(harness_id: str) -> str:
    """The user-facing tool name of `harness_id`; the raw ID for a harness the registry does not know."""
    spec = HARNESS_REGISTRY.get(harness_id)
    return spec.display_name if spec is not None else harness_id


def _names(ids: Iterable[str]) -> list[str]:
    return sorted({harness_display_name(str(i)) for i in ids if i})


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " e " + names[-1]


def missing_harness_error(
    absent: Iterable[str] = (), outdated: Iterable[str] = (), combined: Iterable[str] = ()
) -> str:
    """Format the user-facing PT-BR error explaining why no online runner can take the job (D7, D12)."""
    parts: list[str] = []
    absent_names = _names(absent)
    if len(absent_names) == 1:
        name = absent_names[0]
        parts.append(
            f"Nenhum Runner online tem o {name} instalado. "
            f"Instale o {name} na máquina e clique em 'Verificar agora'."
        )
    elif absent_names:
        parts.append(
            f"Nenhum Runner online tem as ferramentas {_join(absent_names)} instaladas. "
            "Instale-as na máquina e clique em 'Verificar agora'."
        )
    outdated_names = _names(outdated)
    if len(outdated_names) == 1:
        parts.append(
            "O Runner da sua máquina é de uma versão que ainda não reconhece o "
            f"{outdated_names[0]}. Atualize o Runner e reconecte."
        )
    elif outdated_names:
        parts.append(
            "O Runner da sua máquina é de uma versão que ainda não reconhece as ferramentas "
            f"{_join(outdated_names)}. Atualize o Runner e reconecte."
        )
    combined_names = _names(combined)
    if combined_names and not parts:
        parts.append(
            f"Nenhuma máquina online tem todas as ferramentas exigidas ({_join(combined_names)}) ao mesmo tempo. "
            "Instale as que faltam em uma única máquina e clique em 'Verificar agora'."
        )
    return " ".join(parts) or "Nenhum Runner online consegue executar este trabalho."
