# Implementation Plan: Cards Avulsos no Kanban

**Branch**: `014-standalone-cards` | **Date**: 2026-10-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/014-standalone-cards/spec.md`

## Summary

Permitir criar cards direto no Kanban, com vínculo **opcional** a uma Entrega ativa, e editar, (des)vincular e excluir qualquer card enquanto ele estiver parado no Backlog. Cards avulsos percorrem o mesmo pipeline de agentes por coluna dos cards de Entrega. A interface ganha o botão "+ Novo card", ícone de Entrega com tooltip e as ações Editar/Excluir no detalhe do card. API e MCP ganham as mesmas operações.

**Abordagem técnica** (ver [research.md](research.md)):

- `task_cards.delivery_id` passa a ser nullable (migração `0008`), mantendo a FK com cascade (R1). A posição na coluna passa a ser calculada por projeto (R2).
- Novo `services/cards.py` concentra as regras: Entrega ativa, card editável, Entrega do mesmo projeto, além de criar, editar e excluir (R3).
- API: `POST /projects/{id}/cards`, `PATCH /cards/{id}`, `DELETE /cards/{id}` e filtros `standalone`/`include_archived` no Board. As rotas existentes de card passam a aceitar avulsos (R4, R11).
- Sem permissão nova: tokens `read` já são barrados pelo middleware em métodos de escrita (R5). A exclusão é definitiva e apaga runs e logs (R6).
- Protocolo: `JOB_DISPATCH.delivery_id` opcional (R7) e novo evento `CARD_DELETED`. O frontend trata troca de vínculo e exclusão no cache (R8).
- UI: `CardFormDialog` (criar e editar), `DeleteCardDialog`, ícone `Package` com o título da Entrega vindo do cache de Entregas (R9, R10).
- MCP: `create_card(project_id, delivery_id?)`, `update_card`, `delete_card(confirm)` e filtros no `get_kanban_board` (R12).
- Governança: ADR-0010 e emenda da constituição 1.2.0 (R13).

## Technical Context

**Language/Version**: Python ≥ 3.12 no backend e no MCP; TypeScript 5.9 (strict) com React 19 no frontend.

**Primary Dependencies**: as que já existem. Backend: FastAPI, SQLAlchemy 2 async, Alembic, Pydantic v2. Frontend: @tanstack/react-query 5, styled-components 6, @dnd-kit/core, lucide-react. MCP: SDK `mcp` e o `ApiClient` próprio. Nenhuma dependência nova.

**Storage**: PostgreSQL em produção, SQLite nos testes. Uma migração (`0008_standalone_cards`): `task_cards.delivery_id` passa a nullable via `batch_alter_table`.

**Testing**: backend `uv run pytest` + `uv run mypy app`; frontend `npm run typecheck` + `npm test` (Vitest + Testing Library); MCP `uv run pytest` (contrato e integração).

**Target Platform**: API em Linux (Render), SPA em navegadores desktop modernos e runner local (sem mudança de código).

**Project Type**: aplicação web (SPA React + API FastAPI), com servidor MCP e runner local.

**Performance Goals**: sem metas novas. Board com uma consulta (`OUTER JOIN` em vez de `JOIN`). Eventos em tempo real atualizam o cache sem refazer requisições (SC-004: ≤ 2 s).

**Constraints**:
- Nenhuma perda ou alteração de vínculo em cards existentes (SC-003).
- Fluxo de Entrega e relatório inalterados para cards vinculados (SC-006).
- Runners já instalados continuam funcionando sem atualização (R7).
- Sem Tailwind (constituição IV).

**Scale/Scope**: no backend, 1 serviço novo (`services/cards.py`), 3 rotas novas, 1 alterada (Board), 1 migração, 1 evento WS novo e 1 campo de protocolo opcional. No frontend, 2 componentes novos (`CardFormDialog`, `DeleteCardDialog`) e ajustes em `Card`, `LogViewer`, `BoardPage`, `useWebSocket`, `api.ts` e `types/api.ts`. No MCP, 2 tools novas e 2 alteradas. Cerca de 12 arquivos de teste novos ou alterados. Mais ADR-0010 e a emenda da constituição.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Runner, conexão reversa e tokens inalterados. O `JOB_DISPATCH` só passa a aceitar `delivery_id: null`. | ✅ |
| **II. Event-Driven Reactive Kanban** | Colunas, gatilhos e `auto_advance` inalterados e aplicados também a cards avulsos. **Conflito**: o texto diz que cards arquivados ficam "linked to their parent `Delivery`", o que pressupõe que todo card tem Entrega. | ⚠️ justificado: emenda 1.2.0 (R13) |
| **III. Delivery Phasing & Spec-Driven Workflow** | Fases e regras de Entrega inalteradas; a Lista de Tarefas continua gerando cards. O texto trata Task Breakdown como a origem dos cards; passa a ser uma das origens. Nada no fluxo de Entrega é contornado: um card vinculado manualmente não muda a fase da Entrega. | ⚠️ justificado: emenda 1.2.0 (R13) |
| **IV. Strict Technology Stack** | Mesma stack, nenhuma dependência nova, styled-components, Alembic para a migração. Mudança de esquema e de protocolo → **ADR-0010** escrito. | ✅ |
| **V. Test-First & Real-Time Observability** | Rotas novas e alteradas, mensagens WS (`JOB_DISPATCH` com `null`, `CARD_DELETED`) e migração com pytest (R14). Logs de cards avulsos chegam em tempo real como os demais. TS strict e mypy mantidos. | ✅ |

**Gate**: passa, com dois conflitos de texto justificados no Complexity Tracking e resolvidos pela emenda, que será a primeira tarefa da implementação.

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Nenhuma violação nova. O design não toca no runner nem nas fases e mantém o cascade de Entrega. O ADR-0010 cobre esquema, protocolo e permissão.

## Project Structure

### Documentation (this feature)

```text
specs/014-standalone-cards/
├── spec.md
├── plan.md                          # este arquivo
├── research.md                      # R1–R14
├── data-model.md                    # TaskCard.delivery_id opcional, regras, mensagens WS, tipos TS
├── quickstart.md
├── adr-0010-standalone-cards.md
├── contracts/
│   ├── cards-api.md                 # REST + WebSocket
│   ├── mcp-tools.md                 # create_card / update_card / delete_card / get_kanban_board
│   └── ui-cards.md                  # Board, CardFormDialog, detalhe, testes Vitest
├── checklists/requirements.md
└── tasks.md                         # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
.specify/memory/constitution.md                  # emenda 1.2.0 (Princípios II e III)

backend/
├── alembic/versions/0008_standalone_cards.py    # novo
├── app/
│   ├── models/task_card.py                      # delivery_id opcional
│   ├── schemas/task_card.py                     # TaskCardCreate (+delivery_id, strip), TaskCardUpdate (novo), TaskCardRead
│   ├── schemas/ws_messages.py                   # JobDispatch.delivery_id opcional, CardDeletedEvent
│   ├── services/cards.py                        # novo: regras + create/update/delete + active_card_filter
│   ├── services/orchestrator.py                 # _next_position por projeto; on_runner_online com avulsos
│   ├── services/deliveries.py                   # geração pela Lista de Tarefas usa a nova posição
│   └── api/v1/cards.py                          # rotas novas; Board com filtros; ensure_card_active
└── tests/
    ├── test_cards.py                            # novo
    ├── test_websocket_protocol.py
    └── test_migrations.py

frontend/src/
├── types/api.ts                                 # TaskCard.delivery_id: string | null; CARD_DELETED
├── services/api.ts                              # createProjectCard, updateCard, deleteCard
├── hooks/useWebSocket.ts (+ .test.ts)           # troca de vínculo, CARD_DELETED
├── pages/BoardPage.tsx (+ .test.tsx)            # cabeçalho com "+ Novo card"
├── components/kanban/
│   ├── Card.tsx (+ Card.test.tsx)               # ícone de Entrega + tooltip
│   ├── CardFormDialog.tsx (+ .test.tsx)         # novo
│   └── DeleteCardDialog.tsx                     # novo
└── components/terminal/LogViewer.tsx (+ .test)  # Editar / Excluir; fecha ao excluir

mcp-server/
├── agentic_mcp/tools/kanban.py                  # create_card (movida), update_card, delete_card
├── agentic_mcp/tools/deliveries.py              # remove create_card
├── agentic_mcp/tools/read.py                    # get_kanban_board: standalone, include_archived
├── agentic_mcp/server.py (instructions)         # menciona cards avulsos
└── tests/contract/test_tools.py, tests/integration/test_flows.py

runner/                                          # sem mudança de código
README.md                                        # seção do Kanban: cards avulsos
```

**Structure Decision**: aplicação web existente (`backend/`, `frontend/`, `mcp-server/`, `runner/`). A feature altera backend, frontend e MCP. O runner só recebe um campo que já ignora.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Princípio II pressupõe card sempre vinculado a uma Entrega | É o pedido da feature: registrar trabalho sem percorrer o fluxo de Entrega (spec, Contexto atual) | Entrega técnica oculta "Avulsos": mantém o texto da constituição, mas deixa todo projeto com uma Entrega ativa permanente, o que bloqueia para sempre a edição de fases (Princípio III: fases congeladas com Entregas ativas) e polui listas e relatórios |
| Princípio III trata Task Breakdown como origem dos cards | Idem; a Lista de Tarefas continua gerando cards, só deixa de ser a única origem | Exigir Entrega para todo card (status quo): é exatamente o atrito que a feature remove |
