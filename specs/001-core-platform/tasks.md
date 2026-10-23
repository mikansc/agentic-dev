# Tasks: Core Agentic Development Platform

**Input**: Design documents from `/specs/001-core-platform/` (`spec.md` and `plan.md`)  
**Prerequisites**: `constitution.md`, `plan.md`, `spec.md`

Organized by Phase and User Story for incremental, verifiable development.

---

## Phase 1: Setup & Monorepo Infrastructure

**Purpose**: Criação da estrutura base do monorepo, docker e pacotes.

- [X] T001 Criar `docker-compose.yml` na raiz com PostgreSQL 16 e volume persistente.
- [X] T002 Inicializar projeto Python do backend em `backend/pyproject.toml` com FastAPI, SQLAlchemy, Alembic, asyncpg, uvicorn e websockets via `uv`.
- [X] T003 Inicializar projeto React 19 + TypeScript + Vite em `frontend/` com Styled Components e `@dnd-kit`.
- [X] T004 Inicializar pacote Python do runner em `runner/pyproject.toml` com Typer, websockets e rich.

---

## Phase 2: Foundational Data & Hub Core

**Purpose**: Configuração de banco de dados, modelos e hub de WebSockets.

- [X] T005 [P] Implementar configurações centrais (`backend/app/core/config.py`) e conexão assíncrona SQLAlchemy (`backend/app/core/database.py`).
- [X] T006 Implementar modelos SQLAlchemy 2.0 em `backend/app/models/`:
  - `project.py` (`Project`, `RunnerToken`)
  - `stage_config.py` (`StageConfig`, `ColumnConfig`)
  - `delivery.py` (`Delivery`, `DeliveryStageData`)
  - `task_card.py` (`TaskCard`, `AgentRunLog`)
- [X] T007 Configurar Alembic (`backend/alembic.ini` e `backend/alembic/env.py`) e gerar a migração inicial `0001_initial_schema.py`.
- [X] T008 Implementar o `ConnectionManager` de WebSockets em `backend/app/services/connection_manager.py` (gerenciando canais `/ws/runners` e `/ws/clients`).

---

## Phase 3: User Story 1 - Gestão de Projetos e Pipelines (P1)

**Purpose**: Endpoints e regras de negócio para projetos, repositórios GitHub e configurações de pipeline.

- [X] T009 [P] [US1] Criar schemas Pydantic v2 em `backend/app/schemas/project.py` e `backend/app/schemas/stage_config.py`.
- [X] T010 [US1] Implementar rotas REST de Projetos (`POST /api/v1/projects`, `GET /api/v1/projects`, `GET /api/v1/projects/{id}`) em `backend/app/api/v1/projects.py`.
- [X] T011 [US1] Implementar configuração de agentes e skills por etapa e coluna (`PUT /api/v1/projects/{id}/pipeline`, `PUT /api/v1/projects/{id}/columns/{column_name}/auto-advance`).
- [X] T012 [P] [US1] Criar testes unitários e de integração para endpoints de projeto em `backend/tests/test_projects.py`.

---

## Phase 4: User Story 2 - Entregas e Fases Conceituais (P1)

**Purpose**: Ciclo de vida da entrega (Discovery -> Estudos -> Decisões -> Tarefas) e geração de cards.

- [X] T013 [P] [US2] Criar schemas Pydantic v2 em `backend/app/schemas/delivery.py` e `backend/app/schemas/task_card.py`.
- [X] T014 [US2] Implementar endpoints de Entregas (`POST /api/v1/projects/{id}/deliveries`, `GET /api/v1/projects/{id}/deliveries/{delivery_id}`) em `backend/app/api/v1/deliveries.py`.
- [X] T015 [US2] Implementar transição de fases conceituais e persistência de artefatos de cada fase (Discovery, Estudos, Decisões Técnicas/ADR).
- [X] T016 [US2] Implementar gerador de cards de tarefas a partir da fase de Lista de Tarefas, inserindo automaticamente os cards na coluna `Backlog`.

---

## Phase 5: User Story 3 - Local Runner & Conexão Reversa (P1)

**Purpose**: Daemon local do runner, protocolo de conexão reversa WebSocket e streaming de execução.

- [X] T017 [US3] Implementar o endpoint WebSocket `/ws/runners` em `backend/app/api/websocket.py` com validação de token do projeto e heartbeat.
- [X] T018 [US3] Implementar CLI do Runner (`runner/agentic_runner/cli.py`) com comando `start --token <TOKEN> --server-url <URL>`.
- [X] T019 [US3] Implementar cliente WebSocket resiliente no Runner (`runner/agentic_runner/client.py`) com reconexão automática.
- [X] T020 [US3] Implementar motor de execução local (`runner/agentic_runner/executor.py`) capaz de rodar comandos de terminal e fazer streaming contínuo de logs em tempo real via WebSocket.
- [X] T021 [US3] Integrar o disparo de jobs: ao mover card para coluna com agentes, backend envia `JOB_DISPATCH` para o runner conectado e despacha eventos de logs para o canal `/ws/clients`.
- [X] T022 [US3] Implementar lógica de `auto_advance`: se habilitado na coluna e o job concluir com status `success`, avançar automaticamente o card para a próxima coluna.

---

## Phase 6: User Story 4 - Frontend React + Styled Components (P2)

**Purpose**: Interface do usuário rica, quadro Kanban reativo, log viewer e visualização de entregas.

- [X] T023 [P] [US4] Configurar tema, paleta de cores (dark mode clean) e `GlobalStyles` via Styled Components em `frontend/src/styles/`.
- [X] T024 [US4] Implementar hook de WebSocket (`frontend/src/hooks/useWebSocket.ts`) para sincronização reativa em tempo real com o backend.
- [X] T025 [US4] Construir o quadro Kanban (`frontend/src/components/kanban/Board.tsx`, `Column.tsx`, `Card.tsx`) com `@dnd-kit` e colunas: Backlog, To Do, Doing, Review, Staging, Production.
- [X] T026 [US4] Implementar visualizador de streaming de logs em tempo real no card/modal (`frontend/src/components/terminal/LogViewer.tsx`).
- [X] T027 [US4] Implementar arquivamento de cards de Production e tela de histórico de entregas (`frontend/src/components/delivery/DeliveryHistory.tsx`).
- [X] T028 [US4] Implementar tela de configuração de pipeline de agentes por etapa com ordenação drag-and-drop e toggle de `auto_advance`.

---

## Phase 7: Validação e Demonstração End-to-End

- [X] T029 Testar fluxo completo: Iniciar backend + postgres local -> Conectar Local Runner CLI -> Criar Entrega -> Gerar tarefas no Backlog -> Mover para Doing -> Visualizar streaming de logs no Kanban -> Auto-advance para Review -> Deploy e Arquivamento.
