# Implementation Plan: Fluxo de Discover de produto

**Branch**: `019-product-discover-flow` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/019-product-discover-flow/spec.md`

## Summary

A aba **Discover** do projeto recebe uma ideia e abre um chat de refinamento com um agente executado no runner local, que lê o repositório em modo somente leitura. O agente responde em texto ou com perguntas estruturadas no estilo AskUserQuestion. O usuário responde, pode interromper e pode retomar a conversa depois. Ao fechar a ideia, o agente gera um PRD que o usuário revisa e transforma numa Entrega, com o PRD como rascunho da primeira fase.

**Abordagem técnica** (ver [research.md](research.md)):

- **Dados.** Três tabelas novas: `discover_ideas`, `discover_messages` e `discover_turns` (migração `0010_discover`). Os turnos não usam `AgentRun` (R1).
- **Protocolo v4** (R2, ADR-0012):
  - `DISCOVER_DISPATCH` / `DISCOVER_FINISHED`;
  - `LOG_STREAM.idea_id`;
  - `JOB_CANCEL.task_id` opcional.
- **Conversa.** Cada turno roda `claude -p --resume <session_id>`, com o `session_id` lido do evento `system/init` e guardado na ideia. Se a sessão local não existir, o runner faz fallback com o transcript enviado pelo cloud (R3, R11).
- **Isolamento.** Worktree dedicada por projeto, em checkout destacado do branch padrão, atualizada antes do turno e fora do `_repo_lock` (R4).
- **Perguntas estruturadas.** Envelope JSON definido no prompt do agente e interpretado no backend, com fallback para texto (R5). Um turno por ideia, garantido no servidor (R6). Sem fila quando o runner está offline (R7). As respostas são renderizadas em texto para o agente (R8).
- **Fechamento.** O turno `close` gera um rascunho do PRD; `confirm` cria a Entrega de forma atômica (R9).
- **Agente.** Novo escopo de pipeline `discover`, com agente padrão semeado no projeto e via migração (R10).
- **Tempo real.** Eventos `DISCOVER_UPDATED` (invalidação) e `DISCOVER_LOG` (atividade) (R12). Markdown com `react-markdown` e `remark-gfm` (R13).
- **Interromper.** Usa `JOB_CANCEL` e libera o chat na hora (R14). O MCP espelha as operações (R15).

## Technical Context

**Language/Version**: Python ≥ 3.12 (backend, runner e MCP). TypeScript 5.9 em modo strict com React 19 (frontend).

**Primary Dependencies**:
- **Já existentes:** FastAPI, SQLAlchemy 2 async, Alembic, Pydantic v2, websockets, @tanstack/react-query 5, styled-components 6, lucide-react, SDK `mcp`.
- **Novas no frontend:** `react-markdown@9` e `remark-gfm@4` (R13).
- **Novas no runner:** nenhuma. A worktree é criada com `git worktree` via subprocess.
- **Externa:** Claude Code CLI com `--resume`, já exigido pelo runner.

**Storage**: PostgreSQL em produção e SQLite nos testes. Migração `0010_discover` com esquema e dados (ver [data-model.md](data-model.md)). No runner, a worktree fica em `<dados do runner>/worktrees/<project_id>/discover`.

**Testing**:
- **backend:** `uv run pytest` + `uv run mypy app`;
- **runner:** `uv run pytest`, com repositório git temporário para a worktree;
- **frontend:** `npm run typecheck` + `npm test` (Vitest + Testing Library);
- **MCP:** `uv run pytest`.

**Target Platform**: API em Linux (Render), SPA em navegadores desktop modernos e runner local em macOS/Linux com `git` ≥ 2.20 e o CLI `claude`.

**Project Type**: aplicação web (SPA React + API FastAPI), com servidor MCP e runner local.

**Performance Goals**:
- **SC-001 (chat com espera em até 2 s):** a criação da ideia e o dispatch acontecem na mesma requisição, e a UI deriva "Pensando…" de `active_turn`.
- **SC-006 (discover não espera cards):** a worktree fica fora do `_repo_lock`.
- **Transcript:** até 200 mil caracteres por dispatch.

**Constraints**:
- O agente é somente leitura, com zero alterações no repositório do usuário (SC-007).
- Um turno por ideia (FR-019).
- Sem fila com o runner offline (FR-020).
- Fluxos de card e de fase inalterados.
- Sem Tailwind (constituição IV).
- O cloud nunca acessa o disco do usuário (constituição I).

**Scale/Scope**:
- **Backend:** 3 modelos, 1 migração (esquema e dados) e os serviços `discover.py`, `discover_envelope.py` e `discover_defaults.py`. São 10 rotas novas e 2 alteradas (`pipeline`, `DeliveryRead`), 2 mensagens de protocolo e 2 eventos de navegador.
- **Runner:** handler de discover, worktree, captura de `session_id` e fallback.
- **Frontend:** 3 páginas, cerca de 10 componentes, o hook de log e a aba Discover em Pipelines.
- **MCP:** 9 tools.
- **Testes e ADR:** cerca de 15 arquivos de teste novos ou alterados, mais o ADR-0012.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | O agente roda só no runner. O cloud envia `DISCOVER_DISPATCH` e `JOB_CANCEL` pela conexão reversa já aberta. A worktree e as sessões do CLI ficam no disco do usuário; o cloud só guarda o transcript, que o próprio usuário digitou no app. Nenhuma porta nem conexão de entrada nova. | ✅ |
| **II. Event-Driven Reactive Kanban** | Não altera colunas, gatilhos nem `auto_advance`. Os turnos de discover não usam o lock dos cards nem interferem nos jobs de card. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | A ideia não é uma Entrega. Ao confirmar, nasce uma Entrega normal na **primeira fase configurada**, em rascunho, e segue a aprovação fase a fase. Discover é um escopo de pipeline configurável por projeto, como pede o último item do princípio. A configuração de fases não muda. | ✅ |
| **IV. Strict Technology Stack** | Mesma stack. As dependências novas (`react-markdown`, `remark-gfm`) são de renderização e não têm estilo próprio; styled-components continua sendo a única forma de estilização. Mudanças de esquema e protocolo estão registradas no **ADR-0012**. | ✅ |
| **V. Test-First & Real-Time Observability** | Rotas REST, o protocolo v4 (`DISCOVER_*`, recusa da v3), o envelope e a migração têm testes pytest (R17). A atividade do agente chega em tempo real por `DISCOVER_LOG`. TypeScript strict e mypy são mantidos. | ✅ |

**Gate**: passa, sem violações.

**Pós-design (Phase 1)**: reavaliado depois do data-model e dos contratos. Nenhuma violação nova. A subida do protocolo para v4 usa o mecanismo de recusa existente (close 4426) e está documentada no ADR-0012.

## Project Structure

### Documentation (this feature)

```text
specs/019-product-discover-flow/
├── spec.md
├── plan.md                         # este arquivo
├── research.md                     # R1–R17
├── data-model.md                   # tabelas, enums, transições, regras de turno/respostas/confirm
├── quickstart.md
├── adr-0012-discover-sessions.md
├── contracts/
│   ├── discover-api.md             # REST de ideias + alterações em pipeline e DeliveryRead
│   ├── runner-protocol.md          # protocolo v4: DISCOVER_DISPATCH/FINISHED, LOG_STREAM, JOB_CANCEL
│   ├── agent-envelope.md           # envelope text/questions/prd, validação, instruções do agente padrão
│   ├── ui-discover.md              # rotas, componentes, fluxos, testes Vitest
│   └── mcp-tools.md                # tools MCP de discover
├── checklists/requirements.md
└── tasks.md                        # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0010_discover.py             # novo: tabelas + enum scope + semente
├── app/
│   ├── models/enums.py                           # IdeaStatus, Discover*; PipelineScope.DISCOVER
│   ├── models/discover.py                        # novo: DiscoverIdea, DiscoverMessage, DiscoverTurn
│   ├── models/delivery.py                        # relação source_idea (viewonly)
│   ├── schemas/discover.py                       # novo: Idea*, Message, Turn, Answer, requests
│   ├── schemas/delivery.py                       # DeliveryRead.source_idea_id
│   ├── schemas/stage_config.py                   # PipelineUpdate.discover
│   ├── schemas/ws_messages.py                    # DiscoverDispatch/Finished, LogStream.idea_id, JobCancel.task_id opcional, eventos DISCOVER_*, v4
│   ├── services/discover.py                      # novo: criar/mensagem/respostas/retry/cancel/close/confirm/discard, transcript
│   ├── services/discover_envelope.py             # novo: parsing/validação do envelope
│   ├── services/discover_defaults.py             # novo: DEFAULT_DISCOVER_AGENT, DISCOVER_CLOSE_INSTRUCTION
│   ├── services/orchestrator.py                  # dispatch_discover_turn, handle_discover_finished, on_runner_lost
│   ├── services/projects.py                      # semente em create_project; validação do escopo discover
│   ├── services/deliveries.py                    # gravação de etapa sem broadcast reutilizável no confirm
│   ├── services/errors.py                        # códigos de conflito novos
│   ├── api/v1/discover.py                        # novo: rotas de ideias
│   ├── api/v1/projects.py                        # pipeline com discover
│   └── api/websocket.py                          # case DiscoverFinished; LOG_STREAM com idea_id
└── tests/
    ├── test_discover_envelope.py                 # novo
    ├── test_discover_api.py                      # novo
    ├── test_discover_orchestration.py            # novo
    ├── test_migration_0010_data.py               # novo
    ├── test_websocket_protocol.py
    ├── test_migrations.py
    └── test_pipelines.py (ou equivalente)        # escopo discover

runner/
├── agentic_runner/executor.py                    # submit por tipo; run_discover_job; build_discover_prompt; fallback
├── agentic_runner/discover_worktree.py           # novo: criar/atualizar worktree, contagem de turnos ativos
├── agentic_runner/tools/agent_output.py          # captura session_id do system/init
├── agentic_runner/client.py                      # PROTOCOL_VERSION = 4; roteia DISCOVER_DISPATCH
├── agentic_runner/cli.py                         # diretório de dados do runner (se ainda não existir)
└── tests/test_executor.py, test_agent_output.py, test_client.py, test_discover_worktree.py (novo)

frontend/
├── package.json                                  # react-markdown, remark-gfm
└── src/
    ├── routes/AppRoutes.tsx, routes/paths.ts     # rotas discover
    ├── components/layout/Sidebar.tsx             # item Discover
    ├── types/api.ts                              # Idea, IdeaMessage, DiscoverQuestion…; Delivery.source_idea_id
    ├── services/api.ts                           # chamadas de ideias; pipeline.discover
    ├── hooks/useWebSocket.ts (+ .test.ts)        # DISCOVER_UPDATED / DISCOVER_LOG; queryKeys
    ├── hooks/useDiscoverLog.ts                   # novo
    ├── pages/DiscoverPage.tsx, IdeaChatPage.tsx, IdeaReviewPage.tsx (+ testes)   # novos
    ├── components/discover/                      # novos: IdeaComposer, IdeaList, IdeaStatusBadge, IdeaHeader,
    │                                             #   ChatThread, MessageBubble, QuestionCard, ThinkingIndicator, ChatInput (+ testes)
    ├── components/common/Markdown.tsx            # novo
    ├── components/settings/PipelineSettings.tsx  # aba Discover (+ teste)
    └── components/delivery/…                     # link "Ver conversa de origem"

mcp-server/
├── agentic_mcp/tools/discover.py                 # novo
├── agentic_mcp/server.py                         # registra tools; instrução
└── tests/contract/, tests/integration/

README.md                                         # seção Discover; runner v4; requisito git worktree
```

**Structure Decision**: aplicação web existente (`backend/`, `frontend/`, `mcp-server/`, `runner/`). A feature toca os quatro. No runner, entram o handler novo e a worktree; os handlers de card e de fase não mudam, exceto `submit`, que passa a rotear por tipo.

## Complexity Tracking

Nenhuma violação da constituição a justificar.
