# Implementation Plan: Dashboard de Consumo do Claude

**Branch**: `020-claude-usage-dashboard` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md) | **PRD**: [prd.md](prd.md)

**Input**: Feature specification from `/specs/020-claude-usage-dashboard/spec.md`

## Summary

Registrar o consumo de cada execução do Claude feita pelo runner (passos de agente em cards e fases, e turnos do Discover) e exibi-lo:

- numa página global **Consumo**, com indicadores, gráfico por agente, tabela por agente e versão, e quebra por modelo;
- no detalhe do card.

Abordagem:

- O `AgentOutputParser` do runner extrai `usage`, `total_cost_usd`, `modelUsage`, `duration_ms` e `num_turns` do evento `result`. Sem `result`, acumula o `usage` dos eventos `assistant` (estado parcial).
- O consumo vai como campo opcional `usage` em `AGENT_RUN_FINISHED` / `DISCOVER_FINISHED`, sem mudar a versão do protocolo.
- O backend grava o consumo em `usage_records` + `usage_record_models` (migração `0011`).
- `GET /usage/summary` agrega por período no fuso do navegador.
- O frontend ganha a rota `/usage` com Recharts, e a lista de runs do card mostra o consumo.

## Technical Context

**Language/Version**: Python 3.12+ (backend e runner), TypeScript strict (frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2.
- Runner: Typer + websockets.
- Frontend: React 19, styled-components, TanStack Query, react-router, lucide-react, e **Recharts 3.x** (nova).

**Storage**: PostgreSQL (produção), SQLite nos testes. Duas tabelas novas: `usage_records` e `usage_record_models`.

**Testing**: pytest (backend e runner), Vitest + Testing Library (frontend).

**Target Platform**: control plane web na nuvem e runner local (macOS/Linux).

**Project Type**: aplicação web (backend + frontend) com daemon local (runner).

**Performance Goals**: `/usage/summary` em até 2 s para 1 ano de dados (SC-004), com dezenas de milhares de execuções/ano.

**Constraints**:
- A captura de consumo nunca altera status nem falha uma run (FR-005).
- Compatível com runners da versão anterior.
- A agregação precisa ser correta em qualquer fuso IANA.

**Scale/Scope**: 3 user stories, 19 FRs; 1 migração, 2 endpoints novos e 1 endpoint alterado, 1 página nova e 1 componente alterado.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | O consumo trafega pela conexão WSS já aberta pelo runner. Nenhuma conexão de entrada nova. | ✅ |
| II. Kanban reativo | Fluxo de colunas, `auto_advance` e cadeias inalterados. A captura é passiva. | ✅ |
| III. Delivery Phasing | Fases inalteradas. O consumo de runs de fase só é registrado. | ✅ |
| IV. Stack | Styled Components (sem Tailwind). Recharts é uma biblioteca React sem CSS global. Backend e runner seguem a stack definida. | ✅ |
| V. Test-First & Observability | Contratos com testes pytest (protocolo e REST) e Vitest (UI). Os tipos estritos se mantêm. O consumo vai junto no broadcast de runs em tempo real. | ✅ |
| Governança | Mudança de esquema e de protocolo documentada no [ADR-0013](adr-0013-usage-records.md). | ✅ |

**Re-check pós-design**: sem violações. Não há itens em Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/020-claude-usage-dashboard/
├── prd.md                     # Decisões de produto (Q1–Q23)
├── spec.md
├── plan.md                    # Este arquivo
├── research.md                # R1–R12
├── data-model.md
├── quickstart.md
├── adr-0013-usage-records.md
├── contracts/
│   ├── runner-protocol.md
│   ├── usage-api.md
│   └── ui-usage-page.md
├── checklists/requirements.md
└── tasks.md                   # /speckit-tasks
```

### Source Code (repository root)

```text
runner/
├── agentic_runner/
│   ├── tools/agent_output.py      # acumulador de consumo (R1)
│   └── executor.py                # parser criado em _run_step/_discover_attempt; usage nos *_FINISHED (R2, R11)
└── tests/
    ├── test_agent_output.py       # complete / partial (dedup) / raw / multi-modelo
    └── test_executor.py           # cancelamento emite usage parcial; discover soma tentativas

backend/
├── alembic/versions/0011_usage_records.py
├── app/
│   ├── models/usage.py            # UsageRecord, UsageRecordModel (+ enums UsageState, UsageSource)
│   ├── schemas/ws_messages.py     # RunUsage em AgentRunFinished/DiscoverFinished
│   ├── schemas/usage.py           # UsageSummaryRead, UsageAgentOption, RunUsageRead
│   ├── schemas/agents.py          # AgentRunRead.usage
│   ├── services/usage.py          # record_usage(), summarize() (agregação com zoneinfo)
│   ├── services/orchestrator.py   # handle_agent_run_finished / discover finished → record_usage
│   ├── services/agents.py         # list_runs com selectinload(usage)
│   └── api/v1/usage.py            # GET /usage/summary, GET /usage/agents
└── tests/
    ├── test_usage_recording.py
    ├── test_usage_summary.py
    └── test_migration_0011.py

frontend/
├── package.json                   # + recharts
└── src/
    ├── routes/{AppRoutes.tsx,paths.ts}           # /usage
    ├── components/layout/{Sidebar.tsx,UsageLayout.tsx}
    ├── pages/UsagePage.tsx
    ├── components/usage/          # UsageFilters, UsageCards, UsageChart (lazy), UsageAgentTable, UsageModelTable
    ├── components/runs/AgentRunList.tsx          # consumo por run + total do card
    ├── services/api.ts            # getUsageSummary, getUsageAgents
    ├── types/api.ts               # tipos de usage
    └── utils/formatUsage.ts       # USD pt-BR, tokens compactos
```

**Structure Decision**: estrutura web existente (`backend/`, `frontend/`, `runner/`). O consumo ganha um módulo próprio em cada camada (`models/usage.py`, `services/usage.py`, `api/v1/usage.py`, `components/usage/`) e toca o mínimo dos módulos existentes: parser, executor, orchestrator, `AgentRunRead` e `AgentRunList`.

## Fases de entrega sugeridas (para /speckit-tasks)

1. **Fundação**: migração, modelos, `RunUsage` no protocolo e `record_usage` no orchestrator (runs e Discover).
2. **Runner**: acumulador no parser, parser sobrevivendo a cancelamento, `usage` nos payloads.
3. **US1 + US2 (MVP)**: `/usage/summary`, `/usage/agents`, a página `/usage` com filtros, cartões, gráfico, tabelas e o sidebar.
4. **US3**: `AgentRunRead.usage`, broadcast e `AgentRunList`.
5. **Polimento**: estados vazio e erro, quickstart manual.

## Complexity Tracking

Sem violações a justificar.
