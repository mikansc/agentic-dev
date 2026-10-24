# Implementation Plan: Catálogo de Agentes e Execuções Sem Escrita no Repositório

**Branch**: `002-agent-catalog` | **Date**: 2026-10-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-agent-catalog/spec.md`

## Summary

Hoje os agentes são definidos inline nos pipelines (JSON em `stage_configs`/`column_configs`) e rodam no repositório local sem restrição de escrita. Esta feature traz quatro mudanças:

1. **Catálogo de agentes por projeto**, com tabela `agents` e CRUD REST. Cada agente tem a opção `can_write`, desligada por padrão.
2. **Pipelines por referência**, com tabela `pipeline_steps` (FK `RESTRICT` para `agents`) e `chain_previous` por passo. A tela de pipelines usa um select no lugar do formulário de prompt.
3. **Execução sem escrita no runner**. Agentes sem `can_write` rodam com as ferramentas de edição bloqueadas e sob um `WorkspaceGuard`, que tira um snapshot do repositório antes e desfaz qualquer alteração depois.
4. **Registro por passo**. O runner coleta a resposta final e as skills chamadas (via `stream-json`) e emite `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED`. O backend persiste em `agent_runs` e repassa ao navegador.

Os dados atuais passam para o modelo novo na migração `0002`, sem ação manual. O protocolo do runner sobe para a v2, e runners antigos são recusados. O detalhe técnico das decisões está em [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12+ (backend e runner), TypeScript 5.5+ / React 19 (frontend)

**Primary Dependencies**: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2 (backend); Typer, websockets, git CLI, Claude Code CLI (runner); Styled Components, `@dnd-kit/sortable`, TanStack Query (frontend). Nenhuma dependência nova.

**Storage**: PostgreSQL 16 (SQLite nos testes). Tabelas novas: `agents`, `pipeline_steps` e `agent_runs`. `column_configs.agents` é removida, e a tabela `stage_configs` também.

**Testing**: pytest + pytest-asyncio (backend e runner), Vitest + React Testing Library (frontend), mypy/tsc strict.

**Target Platform**: backend e frontend na nuvem (Render + Neon); runner em macOS/Linux/Windows com git instalado.

**Project Type**: monorepo com web app, API e daemon CLI.

**Performance Goals**: resposta do agente visível no app em ≤ 2 s após o término (SC-006); snapshot e restauração do guard em < 1 s para repositórios com até 10 000 arquivos rastreados e até 500 caminhos alterados.

**Constraints**:
- Agente sem `can_write` não deixa alterações em arquivos rastreados ou não rastreados (não ignorados).
- O runner continua sem acesso REST e sem banco: tudo chega pelo dispatch.
- Nenhum pipeline existente pode quebrar na migração.

**Scale/Scope**: dezenas de agentes por projeto e até ~10 passos por pipeline; 3 telas afetadas (Agentes nova, Pipelines, detalhe do card/fase).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Status | Validação |
| :--- | :--- | :--- |
| **I. Cloud Control Plane & Local Runner Security** | ✅ PASS | A execução continua no runner. O cloud só despacha snapshots dos agentes pela conexão WSS reversa já existente. Não abre portas e não cria canal novo. O guard de escrita roda localmente. |
| **II. Event-Driven Reactive Kanban** | ✅ PASS | Colunas continuam disparando pipelines, e `auto_advance` não muda. A migração liga `can_write` nos agentes de coluna, então o fluxo `Doing → Review` continua igual. |
| **III. Delivery Phasing & Spec-Driven Workflow** | ✅ PASS | Os pipelines por fase e por coluna continuam configuráveis e ordenáveis por projeto. A resposta do último passo continua sendo o artefato da fase. |
| **IV. Strict Technology Stack** | ✅ PASS | Usa só a stack existente: Styled Components, FastAPI, SQLAlchemy async, Alembic, Pydantic v2, Typer. Nenhuma dependência nova e nada de Tailwind. |
| **V. Test-First & Real-Time Observability** | ✅ PASS | Mensagens novas (`AGENT_RUN_*`, `AGENT_RUN_UPDATED`, `AGENTS_CHANGED`) e endpoints novos com pytest (ver [quickstart.md](quickstart.md)). `LOG_STREAM` continua em tempo real. |
| **Governance: ADR para mudança de protocolo/schema** | ✅ PASS | Protocolo v2 e schema novo documentados em [adr-0001-agent-catalog-readonly-runs.md](adr-0001-agent-catalog-readonly-runs.md). |

**Re-check pós-design (Phase 1)**: ✅ todos os princípios seguem atendidos. Nenhuma violação, e a seção Complexity Tracking fica vazia.

## Project Structure

### Documentation (this feature)

```text
specs/002-agent-catalog/
├── plan.md                                  # Este arquivo
├── research.md                              # Phase 0: decisões R1–R10
├── data-model.md                            # Phase 1
├── quickstart.md                            # Phase 1: validação
├── adr-0001-agent-catalog-readonly-runs.md  # ADR exigido pela constituição
├── contracts/
│   ├── rest-api.md                          # Agentes, pipeline, execuções
│   └── ws-protocol.md                       # Protocolo v2
├── checklists/requirements.md
└── tasks.md                                 # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0002_agent_catalog.py       # novo: tabelas + migração de dados
├── app/
│   ├── models/
│   │   ├── agent.py                             # novo: Agent, PipelineStep, AgentRun
│   │   ├── enums.py                             # + PipelineScope, AgentRunStatus
│   │   ├── stage_config.py                      # remove StageConfig; ColumnConfig sem agents
│   │   └── project.py                           # relações agents / pipeline_steps
│   ├── schemas/
│   │   ├── agents.py                            # AgentCreate/Update/Read, StepSpec, AgentRunRead
│   │   ├── stage_config.py                      # PipelineRead/Update com steps
│   │   └── ws_messages.py                       # protocol v2, AGENT_RUN_*, AGENT_RUN_UPDATED, AGENTS_CHANGED
│   ├── services/
│   │   ├── agents.py                            # novo: CRUD, usages, versionamento
│   │   ├── projects.py                          # pipeline via pipeline_steps
│   │   └── orchestrator.py                      # resolve steps no dispatch, persiste agent_runs
│   └── api/
│       ├── websocket.py                         # checa protocol_version, roteia AGENT_RUN_*
│       └── v1/{agents.py (novo), projects.py, cards.py, deliveries.py}
└── tests/{test_agents.py (novo), test_migration_0002_data.py (novo), test_projects.py, test_websocket_protocol.py}

runner/
├── agentic_runner/
│   ├── client.py                                # protocol_version=2
│   ├── executor.py                              # steps, chain, guard, AGENT_RUN_*, repo lock em fases
│   └── tools/
│       ├── workspace_guard.py                   # novo: snapshot/restore
│       └── agent_output.py                      # novo: parse stream-json (result, skills)
└── tests/{test_workspace_guard.py (novo), test_agent_output.py (novo), test_executor.py}

frontend/src/
├── types/api.ts                                 # Agent, PipelineStep, AgentRun
├── services/api.ts                              # agents CRUD, runs
├── hooks/useWebSocket.ts                        # AGENT_RUN_UPDATED, AGENTS_CHANGED
└── components/
    ├── agents/{AgentCatalog.tsx, AgentForm.tsx, AgentCatalog.test.tsx}   # novo
    ├── settings/{PipelineSettings.tsx, StepEditor.tsx}                   # AgentEditor.tsx removido
    ├── runs/AgentRunList.tsx                                             # novo
    └── layout/AppShell.tsx                                               # aba "Agentes"
```

**Structure Decision**: Mantém o monorepo de três subsistemas (`backend/`, `runner/`, `frontend/`) da feature 001. A feature adiciona módulos dentro de cada um e não cria projeto novo.

## Implementation Order (para /speckit-tasks)

1. **Fundação do backend**: modelos, enums e migração `0002` com dados (bloqueia todo o resto).
2. **US1**: serviço e API de agentes, depois a aba Agentes no frontend.
3. **US2**: pipeline com `steps` na API, depois `StepEditor` com select e estado vazio.
4. **US3**: protocolo v2, `WorkspaceGuard`, parse de stream-json, `agent_runs` e `AgentRunList`.
5. **US4**: `chain_previous` no runner (truncamento) e o toggle na UI.
6. **US5**: testes de migração de dados e verificação manual (quickstart, cenário 7).
7. **Polish**: README (protocolo v2, comando padrão novo), limpeza de `AgentEditor`/`AgentSpec`.

## Complexity Tracking

Sem violações da constituição.
