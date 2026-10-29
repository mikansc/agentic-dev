---

description: "Task list for feature 020-claude-usage-dashboard"
---

# Tasks: Dashboard de Consumo do Claude

**Input**: Design documents from `/specs/020-claude-usage-dashboard/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md), [ADR-0013](adr-0013-usage-records.md)

**Tests**: Incluídos. A constituição (Princípio V) exige pytest para protocolo WebSocket e endpoints REST, e os contratos listam os testes de cada camada.

**Organization**: Tarefas agrupadas por user story. US1 e US2 (P1) formam o MVP; US3 (P2) é independente das duas.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: US1, US2, US3 (de [spec.md](spec.md))

### Convenções

- Backend: `backend/app/`, testes em `backend/tests/` (SQLite, fixtures em `backend/tests/conftest.py`).
- Runner: `runner/agentic_runner/`, testes em `runner/tests/`.
- Frontend: `frontend/src/`, testes Vitest ao lado do componente (`*.test.tsx`).
- Escreva os testes de cada fase antes da implementação e confirme que falham.

---

## Phase 1: Setup

**Purpose**: dependência nova e esqueleto dos módulos.

- [X] T001 Adicionar `recharts` (3.x, versão exata) a `frontend/package.json` com `npm install recharts@<3.x> --save-exact` em `frontend/`, e conferir que `npm run build` passa
- [X] T002 [P] Adicionar os enums `UsageState` (`complete`, `partial`, `none`) e `UsageSource` (`card`, `stage`, `discover`) em `backend/app/models/enums.py`, no mesmo padrão `StrEnum` dos enums existentes, e exportá-los em `backend/app/models/__init__.py`

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: capturar o consumo no runner, transportá-lo no protocolo e gravá-lo no backend. Sem isso nenhuma história tem dados.

**⚠️ CRITICAL**: nenhuma user story começa antes desta fase terminar.

### Tests (Foundational) ⚠️

- [X] T003 [P] Testes do acumulador em `runner/tests/test_agent_output.py`:
  - (a) stream com `result` → `parser.usage` com `state="complete"` e tokens, `cost_usd`, `duration_ms`, `num_turns` e `models` normalizados de `modelUsage` (camelCase → snake_case, dois modelos);
  - (b) só eventos `assistant` com o mesmo `message.id` repetido em 3 eventos → `state="partial"`, tokens contados uma vez, `cost_usd=None`, `models` por `message.model`;
  - (c) saída raw (não JSON) → `parser.usage is None`;
  - (d) JSON sem nenhum `usage` → `None`.

  Contrato: [contracts/runner-protocol.md](contracts/runner-protocol.md).
- [X] T004 [P] Testes do executor em `runner/tests/test_executor.py`:
  - (a) `AGENT_RUN_FINISHED` de uma run de sucesso leva `usage` completo;
  - (b) run cancelada no meio (após eventos `assistant`) emite `AGENT_RUN_FINISHED` com `status="cancelled"` e `usage.state="partial"`;
  - (c) agente com `command` customizado (saída raw) emite sem a chave `usage`;
  - (d) turno de Discover com `session_reset` soma as duas tentativas (`complete` só se ambas forem `complete`, senão `partial` com `cost_usd=None`).
- [X] T005 [P] Testes de gravação em `backend/tests/test_usage_recording.py`:
  - (a) `AGENT_RUN_FINISHED` com `usage` completo cria `UsageRecord` (`source=card` para run de card, `stage` para run de fase) com tokens, custo, `agent_name`/`agent_version` do snapshot, `run_status`, `occurred_at = started_at` e uma `UsageRecordModel` por modelo;
  - (b) sem `usage` → registro com `state=none` e tokens 0;
  - (c) `partial` → `cost_usd` nulo;
  - (d) valores inválidos (token negativo, custo negativo) não falham a run, e o registro sai saneado (data-model, Validações);
  - (e) segundo `AGENT_RUN_FINISHED` para a mesma run não duplica o registro;
  - (f) `DISCOVER_FINISHED` com `usage` cria registro `source=discover` com `discover_turn_id`;
  - (g) excluir o projeto remove os registros (cascade);
  - (h) excluir o agente mantém o registro com `agent_id` nulo.
- [X] T006 [P] Teste de migração em `backend/tests/test_migration_0011.py`, no padrão de `backend/tests/test_migration_0010_data.py`: `upgrade` cria `usage_records` e `usage_record_models` com as constraints `run_xor_turn` e `cost_only_when_complete`; `downgrade` remove as duas

### Implementation (Foundational)

- [X] T007 [P] Acumulador de consumo em `AgentOutputParser` (`runner/agentic_runner/tools/agent_output.py`), conforme research R1:
  - em `assistant`, guardar `message.usage` e `message.model` por `message.id` (o último vence);
  - em `result`, guardar `usage`, `total_cost_usd`, `modelUsage`, `duration_ms` e `num_turns`;
  - expor a property `usage -> dict | None` já no formato `RunUsage` do contrato (`state`, 4 tokens, `cost_usd`, `duration_ms`, `num_turns`, `models`);
  - atualizar a docstring do módulo.
- [X] T008 Mover a criação do parser para quem chama, em `runner/agentic_runner/executor.py` (research R2):
  - `_run_agent` passa a receber `parser: AgentOutputParser` como argumento;
  - `_run_step` cria o parser antes do `try` e, no `finally`, coloca `result["usage"] = parser.usage` quando não é `None`, inclusive em `cancelled`/`failed`;
  - ajustar `_discover_attempt` para receber o parser da mesma forma (depende de T007).
- [X] T009 Somar o consumo das tentativas do turno em `run_discover_job` (`runner/agentic_runner/executor.py`), conforme research R11, e incluir `usage` no `DISCOVER_FINISHED`. Criar a função pura `merge_usage(a, b)` em `runner/agentic_runner/tools/agent_output.py` (depende de T008).
- [X] T010 [P] Modelo de payload `RunUsage` (e `RunModelUsage`) em `backend/app/schemas/ws_messages.py`:
  - `state: Literal["complete","partial"]`;
  - tokens `int` com `ge=0` saneado via `field_validator` (inválido → 0);
  - `cost_usd: float | None`, `duration_ms`/`num_turns: int | None`;
  - `models: list[RunModelUsage]`;
  - adicionar `usage: RunUsage | None = None` a `AgentRunFinished` e `DiscoverFinished`;
  - **não** alterar `RUNNER_PROTOCOL_VERSION`.
- [X] T011 [P] Modelos `UsageRecord` e `UsageRecordModel` em `backend/app/models/usage.py`, conforme [data-model.md](data-model.md):
  - FKs com `ondelete`, unique em `agent_run_id`/`discover_turn_id`;
  - `CheckConstraint`s `run_xor_turn` e `cost_only_when_complete`;
  - índice `(occurred_at, project_id)`, `Numeric(14, 6)` para custo, `BigInteger` para tokens;
  - relationship `models`;
  - adicionar `usage` (`relationship(uselist=False, viewonly=True)`) em `AgentRun` (`backend/app/models/agent.py`) e `DiscoverTurn` (`backend/app/models/discover.py`);
  - exportar em `backend/app/models/__init__.py`.
- [X] T012 Migração `backend/alembic/versions/0011_usage_records.py` (`down_revision` = revisão da `0010_discover`): cria as duas tabelas com constraints e índices, compatível com SQLite (`batch_alter_table` se necessário), sem backfill. Depende de T011.
- [X] T013 Serviço `record_usage(session, *, run=None, turn=None, usage: RunUsage | None, status: str)` em `backend/app/services/usage.py` (depende de T010–T012):
  - deriva `source`, `project_id`, `agent_id`, `agent_name`, `agent_version` e `occurred_at` (`started_at` → `finished_at`);
  - sem `usage` → `state=none`;
  - custo negativo → nulo + `partial`;
  - não cria registro se já existe um para a execução;
  - cria as `UsageRecordModel`.
- [X] T014 Chamar `record_usage` em `handle_agent_run_finished` e no handler de `DISCOVER_FINISHED` em `backend/app/services/orchestrator.py`, na mesma sessão e antes do `commit`. Qualquer exceção do registro é logada e engolida (FR-005). Depende de T013.

**Checkpoint**: T003–T006 passam; executar um card grava `usage_records`.

---

## Phase 3: User Story 1 - Ver o consumo total de um período (Priority: P1) 🎯 MVP

**Goal**: página global **Consumo** com filtros de período, projeto, origem e status, aviso de cobertura e os 4 cartões de topo.

**Independent Test**: executar agentes em dois projetos, abrir `/usage` e conferir que os cartões batem com a soma das runs, também filtrando por projeto e intervalo (quickstart cenários 2, 3, 11).

### Tests for User Story 1 ⚠️

- [X] T015 [P] [US1] Testes de `GET /api/v1/usage/summary` (totais) em `backend/tests/test_usage_summary.py`:
  - `totals` (custo, tokens por tipo, `runs` só `complete`+`partial`, `runs_with_cost`, `avg_cost_per_run` só sobre `complete`, `no_data_runs`);
  - fuso (execução às 01:30 UTC entra no dia anterior em `America/Sao_Paulo`);
  - filtros `project_id`, `source` e `status` (repetível);
  - `data_since` ignora filtros e é `null` sem dados;
  - 422 para `from > to`, intervalo > 731 dias e `tz` inválido;
  - 401 sem autenticação.

  Contrato: [contracts/usage-api.md](contracts/usage-api.md).
- [X] T016 [P] [US1] Testes em `frontend/src/pages/UsagePage.test.tsx`:
  - os filtros leem e escrevem a query string (`period`, `from`, `to`, `project`, `source`, `status`), com padrão `30d`;
  - os 4 cartões formatam USD em `pt-BR` (`US$ 12,84`, `< US$ 0,01`) e tokens compactos;
  - o tooltip "custo estimado (preço de API)" está presente;
  - aparecem o aviso "Dados disponíveis desde", o aviso de execuções sem dados, o estado "Nenhuma execução neste período", o estado de nenhum dado jamais e o estado de erro com "Tentar de novo".

  Contrato: [contracts/ui-usage-page.md](contracts/ui-usage-page.md).

### Implementation for User Story 1

- [X] T017 [US1] Em `backend/app/services/usage.py`, criar `summarize(session, *, date_from, date_to, tz, project_id, agent_key, source, statuses)`:
  - converte o intervalo local para UTC com `zoneinfo`;
  - busca linhas enxutas de `usage_records` + `usage_record_models`;
  - devolve `data_since`, `range` (com `granularity`) e `totals`, conforme research R5/R7;
  - deixa ganchos para `series`, `agents` e `models` (preenchidos em US2).
- [X] T018 [US1] Schemas de leitura em `backend/app/schemas/usage.py`: `TokenTotals`, `UsageTotals`, `UsageRange` e `UsageSummaryRead`. Os campos `series`, `agents` e `models` ficam já declarados, com listas vazias por padrão.
- [X] T019 [US1] Router `backend/app/api/v1/usage.py` com `GET /usage/summary` (validação de query, `tz` via `zoneinfo.ZoneInfo`, erros 422 no formato do projeto, dependência de usuário autenticado, como nas outras rotas), e registrar o router em `backend/app/main.py`.
- [X] T020 [P] [US1] Tipos `UsageSummary`, `UsageTotals` e `TokenTotals` em `frontend/src/types/api.ts`, e `api.getUsageSummary(params)` em `frontend/src/services/api.ts`
- [X] T021 [P] [US1] Formatadores `formatUsd` (pt-BR, USD, `< US$ 0,01`) e `formatTokens` (compacto `mil`/`mi`) em `frontend/src/utils/formatUsage.ts`, com testes em `frontend/src/utils/formatUsage.test.ts`
- [X] T022 [US1] Rota e layout:
  - `USAGE_PATH = '/usage'` e `USAGE_LABEL = 'Consumo'` em `frontend/src/routes/paths.ts`;
  - `UsageLayout` em `frontend/src/components/layout/UsageLayout.tsx` (mesmo padrão de `SettingsLayout`);
  - a rota em `frontend/src/routes/AppRoutes.tsx`;
  - item "Consumo" (ícone `Gauge`) no `ProjectSidebar`, que leva a `/usage?project=<projectId>`, e `UsageSidebar` (Voltar + Consumo) em `frontend/src/components/layout/Sidebar.tsx`;
  - atualizar `frontend/src/components/layout/Sidebar.test.tsx`.
- [X] T023 [US1] `UsageFilters` em `frontend/src/components/usage/UsageFilters.tsx`:
  - período (7d/30d/mês/custom com dois `input type="date"`), projeto ("Todos os projetos" + lista de projetos existentes), origem e status (multi);
  - estado na URL via `useSearchParams`;
  - o hook `useUsageFilters` em `frontend/src/hooks/useUsageFilters.ts` converte o estado em `{from, to, tz}`, com o fuso de `Intl.DateTimeFormat().resolvedOptions().timeZone`.
- [X] T024 [US1] `UsageCards` em `frontend/src/components/usage/UsageCards.tsx`: os 4 cartões, a quebra de tokens e o tooltip de estimativa (ícone `Info`)
- [X] T025 [US1] `UsagePage` em `frontend/src/pages/UsagePage.tsx`:
  - `useQuery` com a chave `['usage', 'summary', params]`;
  - `useDocumentTitle('Consumo')`;
  - avisos de cobertura e de execuções sem dados;
  - skeleton, estados vazio e de erro;
  - composição de `UsageFilters` + `UsageCards`.

**Checkpoint**: US1 funciona sozinha, com página, filtros e cartões corretos.

---

## Phase 4: User Story 2 - Encontrar os agentes mais caros (Priority: P1)

**Goal**: gráfico empilhado (top 5 agentes + outros, custo ⇄ tokens), tabela por agente com versões, quebra por modelo e filtro de agente.

**Independent Test**: dois agentes com custos diferentes, um deles editado e reexecutado. A tabela fica ordenada por custo, a linha expandida mostra as duas versões, a quebra por modelo aparece e o filtro de agente funciona (quickstart cenários 4, 8, 9, 10).

### Tests for User Story 2 ⚠️

- [X] T026 [P] [US2] Testes em `backend/tests/test_usage_summary.py` para `series`, `agents`, `models` e `GET /usage/agents`:
  - top 5 + `others` em `series_keys`;
  - granularidade nos limites 90/91 (dia → semana) e 366/367 (semana → mês), com buckets vazios presentes e semana começando na segunda;
  - `agents` ordenado por custo desc, `versions` por versão desc;
  - agente excluído com chave `deleted:<project_id>:<nome>` e `deleted: true`;
  - homônimos em projetos diferentes em linhas separadas;
  - filtro `agent` (UUID e `deleted:`), 422 para `agent` mal formado;
  - `models` somando a parte de cada modelo de uma run com dois modelos;
  - `GET /usage/agents` filtrado por `project_id` e ordenado.
- [X] T027 [P] [US2] Testes em `frontend/src/components/usage/UsageAgentTable.test.tsx`, `UsageModelTable.test.tsx` e `UsageChart.test.tsx`:
  - a linha expande (`aria-expanded`) e mostra as versões;
  - "(excluído)" e o rótulo "Agente · Projeto";
  - a coluna "Sem dados";
  - a quebra por modelo tem barra proporcional;
  - o gráfico monta com a legenda e alterna custo ⇄ tokens (Recharts mockado com `vi.mock('recharts')`);
  - o filtro de agente limpa um agente que não pertence ao projeto selecionado.

### Implementation for User Story 2

- [X] T028 [US2] Completar `summarize` em `backend/app/services/usage.py` com `series`, `agents` e `models`:
  - `series`: buckets contínuos por granularidade, top 5 por custo (por tokens se ninguém tiver custo) + `others`;
  - `agents`: chave R6, `avg_duration_ms`, `avg_num_turns`, `no_data_runs`, `versions`;
  - `models`: a partir de `usage_record_models`;
  - aplicar o filtro `agent`;
  - criar `list_agent_options(session, project_id)` para `GET /usage/agents`.
- [X] T029 [US2] Schemas `UsageSeries`, `UsageAgentRow`, `UsageAgentVersion`, `UsageModelRow` e `UsageAgentOption` em `backend/app/schemas/usage.py`, e a rota `GET /usage/agents` em `backend/app/api/v1/usage.py`
- [X] T030 [P] [US2] Tipos de `series`, `agents`, `models` e `UsageAgentOption` em `frontend/src/types/api.ts`, e `api.getUsageAgents(projectId?)` em `frontend/src/services/api.ts`
- [X] T031 [US2] Filtro de agente em `frontend/src/components/usage/UsageFilters.tsx` (opções de `getUsageAgents`, rótulo "Agente · Projeto", "(excluído)"); trocar de projeto limpa `agent` se ele não pertencer ao projeto (`frontend/src/hooks/useUsageFilters.ts`)
- [X] T032 [P] [US2] `UsageChart` em `frontend/src/components/usage/UsageChart.tsx`:
  - `BarChart` empilhado do Recharts com uma `Bar` por `series_keys` e cores do tema;
  - legenda "Agente · Projeto" / "Outros", tooltip com o valor de cada série e o total;
  - toggle Custo ⇄ Tokens;
  - eixo X formatado por granularidade;
  - exportar como default para `React.lazy`.
- [X] T033 [P] [US2] `UsageAgentTable` em `frontend/src/components/usage/UsageAgentTable.tsx`, com as colunas do contrato, as linhas expansíveis com a subtabela de versões e a etiqueta "(excluído)"
- [X] T034 [P] [US2] `UsageModelTable` em `frontend/src/components/usage/UsageModelTable.tsx` (Modelo, Custo, Tokens, barra proporcional em styled-component)
- [X] T035 [US2] Compor em `frontend/src/pages/UsagePage.tsx`: `React.lazy(() => import('../components/usage/UsageChart'))` com `Suspense` (skeleton), mais `UsageAgentTable` e `UsageModelTable`, todos escondidos no estado "Nenhuma execução neste período". Depende de T032–T034.

**Checkpoint**: US1 + US2 entregam o MVP completo do dashboard.

---

## Phase 5: User Story 3 - Ver o consumo no card (Priority: P2)

**Goal**: cada run no detalhe do card mostra tokens e custo, com as etiquetas parcial e sem dados, e o card mostra o total (inclusive reexecuções).

**Independent Test**: executar a cadeia de um card, reiniciar um passo e conferir o consumo por run e o total (quickstart cenários 1, 5, 6). Depende só da Phase 2.

### Tests for User Story 3 ⚠️

- [X] T036 [P] [US3] Testes em `backend/tests/test_usage_recording.py`:
  - `GET /api/v1/cards/{id}/runs` traz `usage` (com `models`) em runs com registro e `usage: null` nas sem registro;
  - o broadcast de runs (`_broadcast_runs`) inclui `usage`.
- [X] T037 [P] [US3] Testes em `frontend/src/components/runs/AgentRunList.test.tsx`:
  - a linha `US$ 0,42 · 9,8 mil tokens` e o tooltip com a quebra;
  - as etiquetas "consumo parcial" e "sem dados de uso";
  - o total do card somando todas as runs, com a nota "inclui consumo parcial";
  - nada aparece com `usage: null`.

### Implementation for User Story 3

- [X] T038 [US3] Schema `RunUsageRead` (com `models: [{model, cost_usd, …}]`) em `backend/app/schemas/usage.py`, e o campo `usage: RunUsageRead | None = None` em `AgentRunRead` (`backend/app/schemas/agents.py`)
- [X] T039 [US3] Carregar `selectinload(AgentRun.usage).selectinload(UsageRecord.models)` em `list_runs` (`backend/app/services/agents.py`) e nas runs difundidas por `_broadcast_runs` (`backend/app/services/orchestrator.py`), garantindo que o `usage` recém-gravado esteja carregado no broadcast após `handle_agent_run_finished`
- [X] T040 [P] [US3] Tipo `RunUsage` e o campo `usage` em `AgentRun`, em `frontend/src/types/api.ts`
- [X] T041 [US3] Em `frontend/src/components/runs/AgentRunList.tsx`, mostrar o consumo por run (com `formatUsd`/`formatTokens` de T021, ou criar `frontend/src/utils/formatUsage.ts` se US1 ainda não estiver pronta), as etiquetas e o total do card no topo

**Checkpoint**: as três histórias funcionam de forma independente.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T042 [P] Documentar a página Consumo e o significado de "custo estimado" no `README.md` (seção de funcionalidades) e citar o ADR-0013
- [X] T043 [P] Rodar `uv run mypy` em `backend/` e `runner/` e `npm run typecheck` (ou `tsc --noEmit`) em `frontend/`, e corrigir os tipos
- [ ] T044 Rodar as suítes completas (`runner`, `backend`, `frontend`) e o roteiro manual de [quickstart.md](quickstart.md), cenários 1–12. Registrar o resultado do SC-004 (resposta de `/usage/summary` com ~1 ano de registros sintéticos < 2 s).
  - Suítes completas: runner 85, backend 569 (+1 skip), frontend 383 passando; mypy e tsc limpos; build ok.
  - SC-004: 50 mil registros em 1 ano → `/usage/summary` em 0,83 s (SQLite).
  - **Pendente**: roteiro manual do quickstart (cenários 1–12) com runner e Claude Code reais.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup (T002) e bloqueia todas as histórias.
- **US1 (Phase 3)**: depende da Phase 2.
- **US2 (Phase 4)**: depende da Phase 2 e de T017–T019 e T022–T025 (estende o mesmo serviço, schema e página).
- **US3 (Phase 5)**: depende só da Phase 2. Pode rodar em paralelo com US1/US2.
- **Polish (Phase 6)**: depois das histórias desejadas.

### Within Phase 2

- Runner: T007 → T008 → T009.
- Backend: T010 ∥ T011 → T012 → T013 → T014.
- As trilhas runner e backend são independentes entre si.

### Within Each User Story

- Testes primeiro (devem falhar), depois serviço → schema → rota → tipos/API do front → componentes → página.

## Parallel Example: Phase 2

```text
Trilha runner:  T003, T004 (testes)  →  T007 → T008 → T009
Trilha backend: T005, T006 (testes)  →  T010 ∥ T011 → T012 → T013 → T014
```

## Parallel Example: User Story 2

```text
T026 ∥ T027 (testes)
T028 → T029 (backend)    ∥    T030, T032, T033, T034 (frontend)  →  T031, T035
```

## Implementation Strategy

### MVP First (US1 + US2)

1. Phase 1 + Phase 2: a captura e a gravação já funcionam, mesmo sem interface.
2. US1: página com cartões e filtros. **Validar** com os cenários 2, 3 e 11.
3. US2: gráfico, tabelas e filtro de agente. **Validar** com os cenários 4, 8, 9 e 10.
4. Entregar o MVP.

### Incremental Delivery

- US3 pode ser entregue antes ou depois do MVP, porque só depende da Phase 2.
- Runner e backend podem ser lançados em qualquer ordem: o protocolo é compatível nos dois sentidos (ADR-0013).

### Notes

- Runs anteriores ao deploy não têm registro. Não criar backfill (Q8).
- Nunca calcular custo na plataforma: só o `total_cost_usd` e o `costUSD` do CLI (FR-004).
- Falha ao registrar consumo nunca pode falhar nem alterar uma run (FR-005).
