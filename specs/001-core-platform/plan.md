# Implementation Plan: Core Agentic Development Platform

**Branch**: `001-core-platform` | **Date**: 2026-10-23 | **Spec**: [specs/001-core-platform/spec.md](spec.md)

**Input**: Feature specification from `/specs/001-core-platform/spec.md`

## Summary

Construção da plataforma completa de desenvolvimento agêntico dividida em 3 subsistemas principais:
1. **Cloud Backend (`backend/`):** API REST e Hub WebSocket em Python/FastAPI com persistência PostgreSQL gerenciada por SQLAlchemy 2.0 (Async) e Alembic. Responsável por autenticação de runners, orquestração de entregas/tarefas, gerenciamento de estado do Kanban e broadcast de eventos.
2. **Local Runner Daemon (`runner/`):** CLI independente em Python que conecta via WSS reversa com o Cloud Backend, recebe jobs de execução de agentes para o repositório local, orquestra ferramentas locais e transmite logs/resultados em tempo real.
3. **Frontend SPA (`frontend/`):** Aplicação React 19 + TypeScript desenvolvida exclusivamente com **Styled Components** (sem Tailwind), contendo quadro Kanban reativo (`@dnd-kit`), painel de configuração de agentes/skills por etapa e visualizador de streaming de logs.

---

## Technical Context

**Language/Version**: Python 3.12+ (Backend & Runner), TypeScript 5.5+ / Node 22+ (Frontend)  
**Primary Dependencies**:
- *Backend:* FastAPI, Uvicorn, SQLAlchemy 2.0, Asyncpg, Alembic, Pydantic v2, WebSockets
- *Frontend:* React 19, Styled Components, `@dnd-kit/core`, `@dnd-kit/sortable`, Lucide-React, Axios / TanStack Query
- *Runner:* Typer, WebSockets, Rich, Subprocess, GitPython
**Storage**: PostgreSQL 16 (relacional com campos JSONB para esquemas de agentes)  
**Testing**: Pytest + pytest-asyncio (Backend & Runner), Vitest + React Testing Library (Frontend)  
**Target Platform**: Cloud Web Server (Backend/Frontend) + macOS/Linux/Windows CLI (Runner)  
**Project Type**: Monorepo Web Application & CLI Daemon  
**Constraints**:
- Conexão reversa do Runner obrigatória (nada de portas abertas locais).
- Tailwind CSS estritamente proibido no frontend.
- Kanban reativo com suporte a `auto_advance` habilitável/desabilitável por coluna.

---

## Constitution Check

| Princípio Constitucional | Status | Validação no Plano |
| :--- | :--- | :--- |
| **I. Cloud Control Plane & Local Runner Security** | ✅ PASS | Runner faz conexão WSS outbound com token de projeto. Nenhuma porta aberta localmente. |
| **II. Event-Driven Reactive Kanban & Auto-Advance** | ✅ PASS | Eventos de drag-and-drop e transições acionam o Runner; flag `auto_advance` controla avanço automático. |
| **III. Delivery Phasing & Spec-Driven Workflow** | ✅ PASS | Modelo relacional suporta as 5 fases com pipelines ordenados de agentes em JSONB. |
| **IV. Strict Tech Stack (No Tailwind, Styled Components)** | ✅ PASS | Frontend configurado exclusivamente com Styled Components e temas CSS-in-JS. |
| **V. Test-First & Real-Time Observability** | ✅ PASS | Pytest assíncrono para WebSocket e API; streaming de logs via canal WSS dedicado. |

---

## Project Structure & Monorepo Layout

```text
/Users/michael/Workspace/agentic-dev/
├── docker-compose.yml              # PostgreSQL 16 local para desenvolvimento
├── backend/
│   ├── pyproject.toml              # Gerenciado via uv / pip
│   ├── alembic.ini
│   ├── alembic/                    # Migrations do banco de dados
│   │   └── versions/
│   ├── app/
│   │   ├── main.py                 # Ponto de entrada FastAPI e WebSocket hub
│   │   ├── core/                   # Configurações, segurança, database engine
│   │   │   ├── config.py
│   │   │   └── database.py
│   │   ├── models/                 # SQLAlchemy 2.0 Async Models
│   │   │   ├── project.py
│   │   │   ├── delivery.py
│   │   │   ├── task_card.py
│   │   │   ├── stage_config.py
│   │   │   └── runner.py
│   │   ├── schemas/                # Pydantic v2 schemas
│   │   │   ├── project.py
│   │   │   ├── delivery.py
│   │   │   ├── task_card.py
│   │   │   └── ws_messages.py
│   │   ├── api/                    # Rotas REST
│   │   │   ├── v1/
│   │   │   │   ├── projects.py
│   │   │   │   ├── deliveries.py
│   │   │   │   └── cards.py
│   │   │   └── websocket.py        # Endpoints WS: /ws/runners e /ws/clients
│   │   └── services/               # Orquestração e regras de negócio
│   │       ├── orchestrator.py
│   │       └── connection_manager.py
│   └── tests/
│       ├── conftest.py
│       ├── test_projects.py
│       └── test_websocket_protocol.py
│
├── runner/
│   ├── pyproject.toml
│   └── agentic_runner/
│       ├── cli.py                  # CLI typer (agentic-runner start --token <X>)
│       ├── client.py               # WebSocket client & reconnect logic
│       ├── executor.py             # Execução de jobs de agentes e streaming de logs
│       └── tools/                  # Skills locais (git, linter, tests, subprocess)
│
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── index.html
    └── src/
        ├── App.tsx
        ├── main.tsx
        ├── styles/                 # Styled Components GlobalStyles e Theme
        │   ├── theme.ts
        │   └── GlobalStyles.ts
        ├── components/
        │   ├── layout/
        │   ├── kanban/             # Board, Column, Card, Drag-and-drop
        │   ├── delivery/           # Visualizador das 5 fases
        │   ├── terminal/           # Streaming de logs em tempo real
        │   └── settings/           # Configurador de Pipelines de Agentes
        ├── hooks/
        │   └── useWebSocket.ts     # Sincronização em tempo real do Kanban
        └── services/
            └── api.ts
```

---

## Contratos WebSocket (Runner <-> Cloud Backend)

### 1. Autenticação do Runner (`/ws/runners`)
```json
// Envio pelo Runner logo após o handshake
{
  "type": "RUNNER_REGISTER",
  "token": "proj_tok_abcdef123456",
  "runner_name": "Michael-MacBook-Pro",
  "system_info": { "os": "darwin", "arch": "arm64", "git_version": "2.56.0" }
}
```

### 2. Despacho de Tarefa (Cloud -> Runner)
```json
{
  "type": "JOB_DISPATCH",
  "task_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "delivery_id": "e2a14e9f-9721-412e-a570-580749a2a7e1",
  "column": "doing",
  "branch_name": "feature/001-setup-auth",
  "agents": [
    {
      "name": "Backend Senior Developer",
      "model": "claude-3-5-sonnet",
      "prompt": "Implement the authentication service according to spec...",
      "skills": ["git", "bash", "pytest"]
    }
  ]
}
```

### 3. Streaming de Logs (Runner -> Cloud -> Frontend)
```json
{
  "type": "LOG_STREAM",
  "task_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "stream": "stdout",
  "chunk": "Running pytest tests/test_auth.py... [PASSED]\n"
}
```

### 4. Conclusão do Job (Runner -> Cloud)
```json
{
  "type": "JOB_FINISHED",
  "task_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "status": "success",
  "commit_hash": "a1b2c3d4",
  "summary": "Implementação concluída e todos os 12 testes passaram."
}
```

---

## Fases de Implementação

1. **Fase 1: Infraestrutura Monorepo & Docker PostgreSQL**
2. **Fase 2: Backend Core - Modelos SQLAlchemy, Migrations Alembic & REST CRUD**
3. **Fase 3: WebSocket Hub & Protocolo de Conexão Reversa do Runner**
4. **Fase 4: Local Runner CLI & Executor com Streaming de Logs**
5. **Fase 5: Frontend React + Styled Components - Kanban Reativo & Log Viewer**
6. **Fase 6: Integração de Pipelines de Agentes & Ciclo de Entregas**
