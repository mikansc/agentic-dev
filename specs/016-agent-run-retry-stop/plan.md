# Implementation Plan: Reiniciar e Parar a Execução de um Agente no Card

**Branch**: `feature/9dd3cd6a-possibilidade-de-disparar-uma-run-dentro` | **Date**: 2026-10-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/016-agent-run-retry-stop/spec.md`

## Summary

Permitir parar o agente em execução num card e reiniciar a cadeia da coluna a partir de um agente específico, sem reexecutar os anteriores, com o artefato do agente anterior como entrada e a configuração atual dos agentes. A interface mostra, no detalhe do card, a cadeia da coluna com o status de cada agente e um ícone "parar" ou "reiniciar" conforme o estado. O MCP ganha as mesmas operações.

**Abordagem técnica** (ver [research.md](research.md)):

- Reiniciar o passo `N` = **novo job** só com os passos `N..fim` da cadeia atual, mantendo o `step_index` original. Os runs anteriores ficam intactos (R1).
- `JOB_DISPATCH.previous_output` leva a saída do último run com sucesso do passo `N-1`; o runner começa a cadeia com ela. O protocolo do runner sobe para v3 (R2, R3).
- `task_cards.resume_step_index` (migração `0009`) guarda o ponto de retomada quando o reinício fica na fila; `on_runner_online` respeita e revalida (R4).
- Novo `services/card_chain.py`: visão da cadeia (run mais recente por passo) e regras `can_restart` / `can_stop`, num lugar só para a UI e o MCP (R5).
- API: `GET /cards/{id}/chain`, `POST /cards/{id}/steps/{i}/restart|stop` com o `agent_id` esperado, para detectar cadeia alterada (R6). Parar = mesmo caminho de `cancel_card` (R7). Compare-and-set contra pedidos duplicados (R8).
- A versão mais recente do agente já vem de `step_specs` no despacho (R9). Erros de conflito novos com código (R10).
- UI: componente `CardChain` no detalhe do card, atualizado pelos eventos WS já existentes (R11). MCP: `get_card_chain`, `restart_card_agent`, `stop_card_agent` (R12). Governança: ADR-0011 (R13).

## Technical Context

**Language/Version**: Python ≥ 3.12 no backend, runner e MCP; TypeScript 5.9 (strict) com React 19 no frontend.

**Primary Dependencies**: as que já existem. Backend: FastAPI, SQLAlchemy 2 async, Alembic, Pydantic v2. Runner: websockets, asyncio. Frontend: @tanstack/react-query 5, styled-components 6, lucide-react. MCP: SDK `mcp` e o `ApiClient` próprio. Nenhuma dependência nova.

**Storage**: PostgreSQL em produção, SQLite nos testes. Uma migração (`0009_card_resume_step`): `task_cards.resume_step_index INTEGER NULL`.

**Testing**: backend `uv run pytest` + `uv run mypy app`; runner `uv run pytest`; frontend `npm run typecheck` + `npm test` (Vitest + Testing Library); MCP `uv run pytest` (contrato e integração).

**Target Platform**: API em Linux (Render), SPA em navegadores desktop modernos, runner local (atualização obrigatória para o protocolo v3).

**Project Type**: aplicação web (SPA React + API FastAPI), com servidor MCP e runner local.

**Performance Goals**: SC-003 (status/ícone em ≤ 2 s): a visão da cadeia é refeita por evento WS do card aberto, uma consulta por passos + uma por runs do card. SC-004 (parar em ≤ 5 s): reusa `JOB_CANCEL`, que cancela a task e o subprocess no runner.

**Constraints**:
- Ações de card existentes ("Cancelar", "Tentar novamente") inalteradas (FR-015).
- Nenhuma execução anterior alterada (FR-010).
- Um único job ativo por card; pedidos concorrentes não geram jobs duplicados.
- Sem Tailwind (constituição IV).

**Scale/Scope**: no backend, 1 serviço novo (`services/card_chain.py`), 3 rotas novas, 3 alteradas no comportamento (retry/cancel/move zeram `resume_step_index`), 1 migração, 1 campo de protocolo + versão 3, 5 códigos de erro. No runner, ~3 linhas (`previous_output`, versão). No frontend, 1 componente novo (`CardChain`) e ajustes em `LogViewer`, `AgentRunList`, `useWebSocket`, `api.ts`, `types/api.ts`. No MCP, 3 tools novas e 1 descrição alterada. Cerca de 10 arquivos de teste novos ou alterados. Mais ADR-0011.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Execução continua só no runner; o cloud só envia `JOB_DISPATCH`/`JOB_CANCEL` pela conexão reversa já aberta. Nenhuma porta ou conexão de entrada nova. | ✅ |
| **II. Event-Driven Reactive Kanban** | O reinício segue a cadeia da coluna, as ações da coluna e o `auto_advance` exatamente como o gatilho de entrada na coluna; parar é o cancelamento existente. Nenhum novo gatilho fora do modelo de colunas. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Pipelines de fases da Entrega fora do escopo (spec, Assumptions). Fluxo de Entrega inalterado. | ✅ |
| **IV. Strict Technology Stack** | Mesma stack, nenhuma dependência nova, styled-components, Alembic. Mudança de esquema e de protocolo → **ADR-0011** escrito. | ✅ |
| **V. Test-First & Real-Time Observability** | Rotas novas, `JOB_DISPATCH.previous_output`, recusa do protocolo v2 e migração com pytest (R14). Logs do job de reinício chegam em tempo real como os demais. TS strict e mypy mantidos. | ✅ |

**Gate**: passa, sem violações.

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Nenhuma violação nova. A subida do protocolo para v3 está documentada no ADR-0011 e usa o mecanismo de recusa já existente (close 4426).

## Project Structure

### Documentation (this feature)

```text
specs/016-agent-run-retry-stop/
├── spec.md
├── plan.md                          # este arquivo
├── research.md                      # R1–R14
├── data-model.md                    # resume_step_index, visão da cadeia, regras, transições, JOB_DISPATCH v3, tipos TS
├── quickstart.md
├── adr-0011-agent-step-restart.md
├── contracts/
│   ├── card-steps-api.md            # GET chain, POST restart/stop, protocolo do runner v3
│   ├── mcp-tools.md                 # get_card_chain / restart_card_agent / stop_card_agent
│   └── ui-card-chain.md             # CardChain, api.ts, useWebSocket, testes Vitest
├── checklists/requirements.md
└── tasks.md                         # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0009_card_resume_step.py    # novo
├── app/
│   ├── models/task_card.py                      # resume_step_index
│   ├── schemas/task_card.py                     # TaskCardRead.resume_step_index; StepActionRequest (agent_id)
│   ├── schemas/card_chain.py                    # novo: CardChainRead, ChainStepRead
│   ├── schemas/ws_messages.py                   # JobDispatch.previous_output; RUNNER_PROTOCOL_VERSION = 3
│   ├── services/errors.py                       # ChainChangedError, PreviousStepNotDoneError, CardBusyError, AgentNotRunningError, CardNotRestartableError
│   ├── services/card_chain.py                   # novo: visão da cadeia + regras + previous_output
│   ├── services/orchestrator.py                 # restart_step / stop_step; _dispatch_card_job(start_index, previous_output); trigger_column com resume_step_index; CAS
│   └── api/v1/cards.py                          # GET /chain, POST /steps/{i}/restart|stop
└── tests/
    ├── test_card_chain.py                       # novo
    ├── test_card_step_actions.py                # novo
    ├── test_websocket_protocol.py
    └── test_migrations.py

runner/
├── agentic_runner/executor.py                   # _run_steps começa com job.get("previous_output")
├── agentic_runner/client.py                     # PROTOCOL_VERSION = 3
└── tests/test_executor.py, tests/test_client.py

frontend/src/
├── types/api.ts                                 # CardChain, ChainStep; TaskCard.resume_step_index
├── services/api.ts                              # getCardChain, restartCardStep, stopCardStep
├── hooks/useWebSocket.ts (+ .test.ts)           # queryKeys.cardChain + invalidações
├── components/runs/CardChain.tsx (+ .test.tsx)  # novo
├── components/runs/AgentRunList.tsx (+ .test)   # rótulo "retomada a partir do passo n"
└── components/terminal/LogViewer.tsx            # monta CardChain acima de CardRuns

mcp-server/
├── agentic_mcp/tools/kanban.py                  # restart_card_agent, stop_card_agent; descrição de retry_card
├── agentic_mcp/tools/read.py                    # get_card_chain
├── agentic_mcp/server.py (instructions)         # menciona o fluxo por agente
└── tests/contract/test_tools.py, tests/integration/test_flows.py

README.md                                        # seção do Kanban: reiniciar/parar agente; runner v3
```

**Structure Decision**: aplicação web existente (`backend/`, `frontend/`, `mcp-server/`, `runner/`). A feature toca os quatro; no runner, só a entrada inicial da cadeia e a versão do protocolo.

## Complexity Tracking

Nenhuma violação da constituição a justificar.
