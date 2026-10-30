# Implementation Plan: Múltiplos quadros Kanban e Propriedades do projeto

**Branch**: `026-multiple-kanban-boards` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/026-multiple-kanban-boards/spec.md`

## Summary

Hoje um projeto tem um único Kanban com 6 colunas fixas. Esta feature permite vários quadros por projeto, cada um com colunas configuráveis (chave imutável, nome, descrição, posição, auto-avanço e agentes). Backlog e a coluna final ficam fixas. Os cards ganham uma chave legível `PREFIXO-N`.

A configuração do projeto passa para uma área "Propriedades" com sidebar própria: Geral, Consumo, Pipelines e Quadros Kanban. O Kanban do dashboard ganha um seletor de quadro, guardado na query `?board=`. A ida à Execução passa a mostrar um modal com o quadro padrão de destino.

Abordagem técnica:

- **Banco**: tabelas `kanban_boards` e `board_columns` (substituem `column_configs`), e `board_id` nas referências de coluna.
- **Migração**: uma revisão Alembic que cria o quadro padrão de cada projeto.
- **Autosave**: reutiliza o padrão das fases (versão otimista e UI de `PhaseCardRow`).
- **MCP**: resolve prefixos e chaves na borda.
- **Protocolo do runner**: estendido de forma compatível com runners antigos.

Detalhes em [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 (backend, runner, mcp-server); TypeScript strict + React 19 (frontend)

**Primary Dependencies**: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2; React Router, TanStack Query, Styled Components, @dnd-kit; MCP Python SDK (mcp-server); Typer/websockets (runner)

**Storage**: PostgreSQL (produção), SQLite/aiosqlite (testes). Migração `0013_kanban_boards` com `batch_alter_table`

**Testing**: pytest (backend, mcp-server, runner); Vitest + Testing Library (frontend)

**Target Platform**: web app (cloud) + runner local (CLI) + servidor MCP

**Project Type**: web application (backend + frontend) com runner e servidor MCP

**Performance Goals**: trocar de quadro sem recarregar a página (cache por quadro no TanStack Query); a alocação de número de card não pode serializar o projeto inteiro (o lock é por quadro)

**Constraints**:

- A migração não pode perder dados (SC-003).
- O protocolo do runner continua compatível com runners antigos.
- Não há redirects de URLs antigas.
- Não há permissão nova.

**Scale/Scope**: dezenas de quadros por projeto no máximo, 12 colunas por quadro, milhares de cards por quadro. Cerca de 15 telas e componentes de frontend tocados, 10 serviços de backend e 12 tools do MCP.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud control plane & runner local | Nenhuma conexão nova. O runner continua conectando para fora. `JOB_DISPATCH` ganha campos opcionais. | ✅ |
| II. Kanban reativo e orientado a eventos | **Conflito**: o princípio fixa as 6 colunas. A feature torna as colunas configuráveis por quadro, mas preserva a semântica (mover dispara os agentes da coluna, auto-avanço por coluna, coluna final arquiva, cards avulsos). | ⚠️ Exige emenda 1.4.0 (R20), registrada em Complexity Tracking |
| III. Fases de entrega | Inalterado. Execução continua sendo "o Kanban", agora o quadro padrão. | ✅ |
| IV. Stack | Só a stack existente. Styled Components e @dnd-kit (reaproveitado de `PhaseCardRow`). Sem Tailwind. | ✅ |
| V. Test-first & observabilidade | Endpoints REST, eventos WS e mudanças no protocolo do runner com testes pytest. Logs continuam por WS, com `board_id`. Tipagem estrita. | ✅ |
| Governance: ADR para schema e protocolo | [adr-0016-multiple-kanban-boards.md](adr-0016-multiple-kanban-boards.md) | ✅ |

**Resultado**: o gate passa, condicionado a aplicar a emenda do Princípio II e aceitar o ADR-0016 antes do código (primeira tarefa).

**Re-check pós-Phase 1**: o data model, os contratos e o quickstart não introduzem outro desvio. O protocolo do runner continua compatível (R15). O gate se mantém.

## Project Structure

### Documentation (this feature)

```text
specs/026-multiple-kanban-boards/
├── spec.md
├── plan.md                              # este arquivo
├── research.md                          # R1–R21
├── data-model.md
├── quickstart.md
├── adr-0016-multiple-kanban-boards.md
├── contracts/
│   ├── rest-api.md
│   ├── mcp-tools.md
│   ├── runner-protocol.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md                             # /speckit-tasks
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0013_kanban_boards.py              # novo (R19)
├── app/models/
│   ├── board.py                                        # novo: KanbanBoard, BoardColumn
│   ├── enums.py                                        # KanbanColumn → DEFAULT_COLUMNS, ColumnRole, limites
│   ├── stage_config.py                                 # removido (ColumnConfig)
│   ├── task_card.py, agent.py, project.py              # board_id, number, column VARCHAR
├── app/schemas/
│   ├── board.py                                        # novo: BoardRead/Create/Update, BoardColumns*
│   ├── stage_config.py, task_card.py, card_chain.py, ws_messages.py, app_settings.py, delivery.py
├── app/services/
│   ├── boards.py                                       # novo: CRUD, set_default, columns, prefix, numeração
│   ├── projects.py                                     # create_project cria o quadro; pipeline sem columns
│   ├── orchestrator.py, cards.py, deliveries.py, card_chain.py, agents.py, delivery_report.py, errors.py
├── app/api/v1/
│   ├── boards.py                                       # novo
│   ├── projects.py, cards.py, deliveries.py
└── tests/                                              # test_boards*.py, test_migration_0013.py, atualizações

runner/agentic_runner/executor.py                       # column_name / board_name no prompt
runner/tests/

mcp-server/agentic_mcp/
├── tools/_common.py                                    # BoardRef, CardRef, ColumnParam str
├── tools/boards.py                                     # novo: list_boards + resolve_board/resolve_card
├── tools/kanban.py, read.py, config.py, deliveries.py
├── server.py (instruções)
└── tests/

frontend/src/
├── routes/paths.ts, AppRoutes.tsx                      # settings/* sub-rotas; remove section pipelines
├── components/layout/Sidebar.tsx, AppShell.tsx         # ProjectSettingsSidebar
├── pages/
│   ├── SettingsPage.tsx                                # vira Geral/Consumo sem RouteTabs
│   ├── PipelinesPage.tsx                               # movida para settings/pipelines, sem aba columns
│   ├── BoardsSettingsPage.tsx                          # novo (lista + modal Novo quadro)
│   ├── BoardEditPage.tsx                               # novo
│   └── BoardPage.tsx                                   # seletor + ?board
├── components/kanban/Board.tsx, Column.tsx, Card.tsx, BoardSelector.tsx (novo), CardFormDialog.tsx
├── components/boards/NewBoardDialog.tsx, BoardHeaderForm.tsx, BoardColumnsEditor.tsx  # novos
├── components/settings/PhaseCardRow.tsx, PhaseFormModal.tsx, PipelineSettings.tsx      # generalizados
├── components/delivery/StageEditor.tsx, ExecutionConfirmDialog.tsx (novo)
├── hooks/usePhaseAutosave.ts → núcleo compartilhado + useBoardColumnsAutosave.ts, useBoards.ts
├── utils/boardPrefix.ts                                # sugestão de prefixo (R7)
├── services/api.ts, types/api.ts
└── test/utils.tsx

.specify/memory/constitution.md                         # emenda 1.4.0 (R20)
```

**Structure Decision**: segue a estrutura web existente (`backend/`, `frontend/`), além de `runner/` e `mcp-server/`. A lógica de quadros fica em um módulo próprio (`services/boards.py`, `api/v1/boards.py`), e o resto são ajustes nos pontos que hoje dependem de `KanbanColumn`.

## Ordem sugerida de implementação

1. Governança: emenda da constituição e ADR-0016 aceito.
2. Backend: modelos, migração `0013` e testes de migração.
3. Backend: serviço e API de quadros e colunas; orquestrador, cards e entregas por quadro; numeração.
4. Runner: campos opcionais de `JOB_DISPATCH`.
5. MCP: `list_boards`, resolvers e tools atualizadas.
6. Frontend: rotas e sidebar de Propriedades (US3); seletor do Kanban e `?board` (US1); lista e edição de quadros (US2/US5); modal de Execução (US4); chip da chave.
7. Quickstart completo.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Princípio II fixa as 6 colunas `Backlog…Production` | O objetivo central da feature é ter quadros com colunas e agentes próprios por fluxo (manual × speckit) | Escolher só um subconjunto das 6 colunas fixas (Q1) não permite colunas como "Spec review", que é o caso de uso que motivou o pedido |
| Quebra de `PUT /projects/{id}/pipeline` (`columns`) e remoção de `/columns/{c}/auto-advance` | O pipeline de colunas passa a ser por quadro | Manter os endpoints antigos operando no quadro padrão criaria dois caminhos para a mesma escrita. Os únicos clientes (frontend e MCP) mudam juntos |
