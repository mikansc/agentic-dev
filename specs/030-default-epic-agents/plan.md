# Implementation Plan: Agentes padrão de refinamento técnico e geração de cards

**Branch**: `feature/bed73fa5-agente-de-refinamento-t-cnico-e-gera-o-d` (feature `030-default-epic-agents`) | **Date**: 2026-11-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/030-default-epic-agents/spec.md`

## Summary

"Arquiteto técnico" e "Gerador de cards" viram **agentes padrão de etapa**, tratados como o Discover:

- **Regra única**: uma tabela `StageDefault` (`backend/app/services/default_agents.py`) generaliza `ensure_discover_defaults` para as três etapas do projeto. A regra de nome alternativo "(padrão)" e a compatibilidade ficam definidas por etapa.
- **Projetos novos**: `create_project` semeia as três etapas.
- **Primeiro uso**: `ensure_technical_step` e `card_generation_step` usam a mesma regra.
- **Projetos existentes**: a migração de dados `0018` semeia as etapas vazias e troca as instruções que ainda são idênticas às antigas.

As instruções dos dois agentes são reescritas com as regras de [contracts/agent-prompts.md](contracts/agent-prompts.md):

- o método do refinamento técnico;
- a quebra em cards como fatias verticais, com Objetivo, Escopo, Critérios de aceite e Dependências, sem sobreposição e em ordem de execução.

No runner, só o texto de exemplo do envelope `cards` muda. Não há mudança de schema, de endpoint nem de protocolo. Veja [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12+ (backend, runner). Não há mudança no frontend: `PipelineSettings.tsx` já exibe as etapas `technical` e `card_generation`.

**Primary Dependencies**: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2 (backend); runner Typer/websockets. Nenhuma dependência nova.

**Storage**: PostgreSQL. A migração `0018_default_epic_agents` é **só de dados**, sem DDL, e segue o padrão da `0010`:

- semeia `pipeline_steps` e `agents`;
- atualiza `agents.prompt` / `description` / `version` quando o prompt é igual ao antigo.

**Testing**: pytest no backend e no runner. Arquivos novos: `test_default_agents.py` e `test_migration_0018_data.py`. Arquivos alterados: `test_agent_presets.py`, `test_epic_execution.py` (ordem no Backlog), `test_epic_technical.py` (fallback "(padrão)" no lugar de 409) e `test_projects.py` (pipeline do projeto novo). No runner, `runner/tests/test_epic_jobs.py`.

**Target Platform**: control plane na nuvem (Linux) e runner local (macOS/Linux).

**Project Type**: aplicação web com daemon local (backend + frontend + runner + MCP).

**Performance Goals**: N/A. Criar um projeto passa a inserir 2 agentes e 2 passos a mais, um custo desprezível. A `0018` faz uma leitura por tabela e um bulk insert, igual à `0010`.

**Constraints**:

- Configuração do usuário nunca é trocada: etapa com passo não é tocada, e prompt editado não é sobrescrito (FR-002, FR-005).
- Os contratos de envelope (029) não mudam.
- Os agentes padrão são somente leitura (FR-004).

**Scale/Scope**: 3 etapas padrão por projeto e 2 prompts reescritos. Os épicos de referência E1 a E3 estão definidos em [quickstart.md](quickstart.md).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação |
|---|---|
| I. Cloud Control Plane & Local Runner | ✅ Os agentes continuam rodando no runner. A única mudança no runner é o texto do prompt montado, sem conexão nova. |
| II. Event-Driven Reactive Kanban | ✅ Os cards gerados continuam no Backlog do quadro escolhido. A ordem do envelope define a `position` (já implementado). |
| III. Epic Lifecycle & Spec-Driven Workflow | ✅ Reforça o princípio: "Agent pipelines for the Discover and technical conversations and for card generation must be configurable per project". As etapas passam a nascer configuradas e continuam editáveis. As decisões seguem citando requisitos ou `cross_cutting`, e a revisão segue limitada ao escopo, agora também nas instruções. |
| IV. Strict Technology Stack | ✅ Sem tecnologia nova; o frontend não muda. |
| V. Test-First & Observability | ✅ Os testes pytest cobrem a regra de seeding, a migração, o conteúdo dos prompts e a ordem dos cards. Nenhum contrato WebSocket/REST muda. |
| Governance (ADR para mudança de schema/protocolo/stack) | ✅ Não há mudança de schema, protocolo ou stack, então não é preciso ADR. A migração é só de dados. |

**Resultado**: passa, sem violações. **Pós-design**: reavaliado depois da Fase 1 e continua passando. O data model confirma que não há DDL, e os contratos confirmam que não há mudança de API.

## Project Structure

### Documentation (this feature)

```text
specs/030-default-epic-agents/
├── plan.md              # este arquivo
├── research.md          # Fase 0 (R1–R8)
├── data-model.md        # Fase 1
├── quickstart.md        # Fase 1 (inclui épicos de referência E1–E3)
├── contracts/
│   ├── default-agents.md   # estado observável de projeto/pipeline e migração 0018
│   └── agent-prompts.md    # regras obrigatórias das instruções (T1–T9, C1–C12)
├── checklists/requirements.md
└── tasks.md             # Fase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── app/services/
│   ├── default_agents.py      # NOVO: StageDefault, STAGE_DEFAULTS, ensure_stage_default, ensure_default_agents
│   ├── discover_defaults.py   # ensure_discover_defaults delega a default_agents (mantém nomes exportados)
│   ├── agent_presets.py       # TECHNICAL_ARCHITECT e CARD_GENERATOR com as instruções novas
│   ├── projects.py            # create_project chama ensure_default_agents
│   ├── epic_technical.py      # ensure_technical_step usa ensure_stage_default
│   └── epic_execution.py      # card_generation_step usa ensure_stage_default
├── alembic/versions/
│   └── 0018_default_epic_agents.py   # NOVO: seeding + atualização dos prompts antigos (LEGACY_* congelados)
└── tests/
    ├── test_default_agents.py        # NOVO
    ├── test_migration_0018_data.py   # NOVO
    ├── test_agent_presets.py
    ├── test_epic_execution.py
    ├── test_epic_technical.py
    └── test_projects.py

runner/
├── agentic_runner/executor.py   # CARDS_ENVELOPE.description + regra de ordem
└── tests/test_epic_jobs.py
```

**Structure Decision**: aplicação web existente (backend + runner). A lógica nova fica num módulo de serviço próprio, `default_agents.py`, porque deixou de ser específica do Discover. `discover_defaults.py` mantém as constantes e a função usadas pela migração `0010` e pelos testes existentes.

## Riscos

- **Prompts antigos divergentes**: se algum projeto tiver o prompt antigo com diferença de espaço ou quebra de linha, ele conta como editado e não é atualizado. É aceitável (FR-005) e fica coberto pelo teste da migração com o texto exato de `agent_presets.py` da 029.
- **Mudança de comportamento no primeiro uso**: hoje um "Arquiteto técnico" incompatível causa 409; agora o sistema cria "Arquiteto técnico (padrão)". É intencional (FR-003), e `test_epic_technical.py` é ajustado.
- **Qualidade do LLM**: as regras dos prompts não garantem o resultado. As SC-003 a SC-006 são medidas com os épicos de referência E1 a E3 (research R7).

## Complexity Tracking

Sem violações da constituição.
