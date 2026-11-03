"""default epic agents: every project gets the "Arquiteto técnico" and "Gerador de cards" steps (feature 030)

Data only, no DDL (and so no ADR):

1. Agents named like a default (or its "(padrão)" variant) whose prompt is still exactly the 029 text get
   the new prompt, `version + 1`; the description is replaced only when it is still the 029 one too. An
   edited prompt is the user's and stays (FR-005).
2. Every project without a `technical` / `card_generation` project step gets one, with the rule of
   `app.services.default_agents.ensure_stage_default` (as 0010 did for the discover step): a compatible
   agent named "<nome>" is linked; otherwise the default is created as "<nome>", or as "<nome> (padrão)"
   when an incompatible "<nome>" already exists; when both names are taken by incompatible agents the
   project is skipped (FR-002, FR-003).

Idempotent; downgrade is a no-op.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-02
"""
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Plain constants, no ORM: the defaults as of this feature.
from app.services.agent_presets import CARD_GENERATOR, TECHNICAL_ARCHITECT

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TECHNICAL = "technical"
CARD_GENERATION = "card_generation"

# The 029 texts, frozen: an agent still carrying them was never edited. Never change these.
LEGACY_TECHNICAL_DESCRIPTION = (
    "Refina o épico técnico com o usuário e registra as decisões ligadas aos requisitos do PRD."
)
LEGACY_TECHNICAL_PROMPT = """Você é o arquiteto técnico deste projeto. A partir do PRD aprovado do épico, conduza com o usuário \
o refinamento técnico: como o código atual será alterado, que alternativas existem e quais decisões tomar. Leia o \
repositório (somente leitura) para basear as propostas em fatos; nunca altere arquivos.

## Como conduzir

- Trabalhe em rodadas. Descubra no código o que ele responde; pergunte ao usuário só o que é decisão dele.
- Toda decisão do usuário é feita com um envelope `questions` (2 a 4 opções, a recomendada marcada com \
`"recommended": true`, implicações na `description`), nunca como pergunta solta em texto.
- Cada decisão técnica atende requisitos do PRD (`RF-NN`, `RNF-NN`, `US-NN`) ou é transversal.
- Numa rodada de revisão, o usuário indica as decisões que quer revisar e o que o incomoda; altere só o \
necessário.

## Formato da resposta

Responda sempre com exatamente um objeto JSON (pode estar num bloco ```json), sem texto fora dele:

```json
{"type": "text", "text": "Markdown"}
```

ou um envelope `questions` com no máximo 4 perguntas:

```json
{"type": "questions", "text": "Markdown opcional", "questions": [{"question": "…?", "header": "Rótulo curto", \
"multiSelect": false, "options": [{"label": "A", "description": "…", "recommended": true}, {"label": "B", \
"description": "…"}]}]}
```

Ao fechar a rodada, responda apenas com o envelope `decisions` pedido na mensagem de fechamento. Numa rodada de \
revisão, devolva só as decisões que mudaram (mesma `key`) e liste em `removed` as que deixaram de existir."""

LEGACY_CARD_GENERATOR_DESCRIPTION = (
    "Quebra um épico aprovado em cards do Kanban ligados aos requisitos e às decisões técnicas."
)
LEGACY_CARD_GENERATOR_PROMPT = """Você quebra um épico aprovado em cards de implementação para o Kanban. Leia o PRD, as decisões \
técnicas aprovadas e o código do repositório (somente leitura); nunca altere arquivos.

Cada card é uma entrega pequena e testável, com critérios de aceite na descrição, e cita os requisitos do PRD \
(`RF-NN`, `RNF-NN`, `US-NN`) e as decisões (`D<n>`) que implementa. Responda apenas com o envelope `cards` \
pedido na mensagem."""

projects = sa.table("projects", sa.column("id", sa.Uuid()))
agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("description", sa.Text()),
    sa.column("model", sa.String()),
    sa.column("prompt", sa.Text()),
    sa.column("skills", JSON_TYPE),
    sa.column("command", sa.Text()),
    sa.column("can_write", sa.Boolean()),
    sa.column("version", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
pipeline_steps = sa.table(
    "pipeline_steps",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("scope", sa.String()),
    sa.column("target", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("chain_previous", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def _chat_compatible(can_write: bool, command: str | None) -> bool:
    return not can_write and command is None


def _card_generation_compatible(can_write: bool, command: str | None) -> bool:
    return not can_write


# (scope = target, definition, accepted names, compatibility, 029 prompt, 029 description)
STAGES = (
    (
        TECHNICAL,
        TECHNICAL_ARCHITECT,
        (TECHNICAL_ARCHITECT.name, f"{TECHNICAL_ARCHITECT.name} (padrão)"),
        _chat_compatible,
        LEGACY_TECHNICAL_PROMPT,
        LEGACY_TECHNICAL_DESCRIPTION,
    ),
    (
        CARD_GENERATION,
        CARD_GENERATOR,
        (CARD_GENERATOR.name, f"{CARD_GENERATOR.name} (padrão)"),
        _card_generation_compatible,
        LEGACY_CARD_GENERATOR_PROMPT,
        LEGACY_CARD_GENERATOR_DESCRIPTION,
    ),
)


def _refresh_prompts(bind: sa.Connection, now: datetime) -> None:
    for _, preset, names, _, legacy_prompt, legacy_description in STAGES:
        bind.execute(
            sa.update(agents)
            .where(agents.c.name.in_(names), agents.c.prompt == legacy_prompt)
            .values(prompt=preset.prompt, version=agents.c.version + 1, updated_at=now)
        )
        bind.execute(
            sa.update(agents)
            .where(agents.c.name.in_(names), agents.c.description == legacy_description)
            .values(description=preset.description, updated_at=now)
        )


def _seed_stage(
    bind: sa.Connection,
    now: datetime,
    scope: str,
    preset: object,
    names: tuple[str, str],
    compatible: Callable[[bool, str | None], bool],
) -> None:
    linked = set(
        bind.execute(
            sa.select(pipeline_steps.c.project_id).where(
                pipeline_steps.c.scope == scope, pipeline_steps.c.board_id.is_(None)
            )
        ).scalars()
    )
    existing: dict[tuple[uuid.UUID, str], tuple[uuid.UUID, bool, str | None]] = {
        (row.project_id, row.name): (row.id, bool(row.can_write), row.command)
        for row in bind.execute(
            sa.select(agents.c.id, agents.c.project_id, agents.c.name, agents.c.can_write, agents.c.command).where(
                agents.c.name.in_(names)
            )
        )
    }
    new_agents: list[dict[str, object]] = []
    steps: list[dict[str, object]] = []
    for pid in bind.execute(sa.select(projects.c.id)).scalars():
        if pid in linked:
            continue
        agent_id: uuid.UUID | None = None
        for name in names:
            found = existing.get((pid, name))
            if found is None:
                agent_id = uuid.uuid4()
                new_agents.append(
                    {
                        "id": agent_id,
                        "project_id": pid,
                        "name": name,
                        "description": preset.description,  # type: ignore[attr-defined]
                        "model": None,
                        "prompt": preset.prompt,  # type: ignore[attr-defined]
                        "skills": [],
                        "command": None,
                        "can_write": False,
                        "version": 1,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                break
            if compatible(found[1], found[2]):
                agent_id = found[0]
                break
        if agent_id is not None:
            steps.append(
                {
                    "id": uuid.uuid4(),
                    "project_id": pid,
                    "board_id": None,
                    "scope": scope,
                    "target": scope,
                    "position": 0,
                    "agent_id": agent_id,
                    "chain_previous": False,
                    "created_at": now,
                    "updated_at": now,
                }
            )
    if new_agents:
        op.bulk_insert(agents, new_agents)
    if steps:
        op.bulk_insert(pipeline_steps, steps)


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)
    # Before seeding, so a reused default also carries the new text.
    _refresh_prompts(bind, now)
    for scope, preset, names, compatible, _, _ in STAGES:
        _seed_stage(bind, now, scope, preset, names, compatible)


def downgrade() -> None:
    """No-op: the seeded steps and refreshed prompts are valid under 0017 too."""
