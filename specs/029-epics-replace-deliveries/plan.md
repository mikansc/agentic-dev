# Implementation Plan: Épicos no lugar de Entregas

**Branch**: `029-epics-replace-deliveries` | **Date**: 2026-11-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/029-epics-replace-deliveries/spec.md`

## Summary

A Entrega com fases configuráveis vira o **Épico**, um contêiner com PRD, épico técnico, cards, progresso e relatório. A migração `0016_epics` renomeia tabelas e colunas, converte o conteúdo das fases e remove fases, conteúdo por fase e pipelines por fase.

O épico técnico nasce numa conversa do próprio Discover (`kind=technical`). O fechamento gera decisões versionadas ligadas a requisitos numerados do PRD. Cada decisão é aprovada ou enviada para revisão, e a revisão reabre o chat com escopo reduzido. Aprovar o épico despacha um **job de épico** no runner (protocolo **v7**), que:

1. cria a feature branch com as ADRs;
2. abre um PR draft para a base;
3. roda o agente gerador de cards no quadro escolhido.

Cards de épico executam a partir da feature branch. O PR do card aponta para ela, e a coluna final faz merge automático; um conflito devolve o card ao agente pelo handoff. Concluídos os cards, o PR de feature fica pronto com o relatório. O épico é concluído quando o runner detecta o merge na main.

A constituição sobe para **2.0.0** (Princípios II e III). Veja [research.md](research.md) e [ADR-0019](adr-0019-epics-replace-deliveries.md).

## Technical Context

**Language/Version**: Python 3.12+ (backend, runner, mcp-server) e TypeScript strict / React 19 (frontend).

**Primary Dependencies**:

- backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2;
- runner: Typer, websockets, asyncio subprocess, git, GitHub CLI `gh` (já usado por `ensure_pull_request`);
- frontend: Styled Components, react-router;
- mcp-server: FastMCP.

Nenhuma dependência nova: o diff de decisões é um util local.

**Storage**: PostgreSQL, migração `0016_epics`:

- renomeia `deliveries`, `delivery_archive_events`, `delivery_deletions`, `task_cards.delivery_id` e `discover_ideas.delivery_id`;
- cria `tech_rounds`, `tech_decisions` e `tech_decision_versions`;
- adiciona colunas em `epics`, `task_cards`, `discover_ideas` e `projects`;
- remove `delivery_stage_data`, `delivery_phase_configs` e os passos de pipeline de fase.

No runner, worktrees `<data_dir>/worktrees/<project>/epics/<epic>`.

**Testing**: pytest (backend, runner, mcp-server) e Vitest + Testing Library (frontend).

- Os testes do runner usam repositórios git reais temporários, com `gh` substituído por um stub em `PATH`.
- O protocolo é coberto em `backend/tests/test_ws_protocol_v7.py`.
- A migração é coberta em `backend/tests/test_migration_0016.py`, com dados de Entrega semeados.

**Target Platform**: control plane na nuvem (Linux) e runner na máquina do desenvolvedor (macOS/Linux).

**Project Type**: aplicação web com daemon local (backend + frontend + runner CLI + servidor MCP).

**Performance Goals**:

- conclusão do épico em até 1 min após o merge do PR de feature (poll de 30 s, SC-007);
- a lista de decisões renderiza 50 decisões sem paginação.

**Constraints**:

- git, push, PR e merge só no runner (Princípio I);
- agentes continuam sem permissão de push, e ADRs e merges são ações embutidas do runner;
- `finalize_pr` e `check_pr` não ocupam vaga;
- cards avulsos não mudam de comportamento (base = branch padrão).

**Scale/Scope**: dezenas de épicos ativos por projeto, até cerca de 30 decisões e 50 cards por épico.

Nenhum NEEDS CLARIFICATION: as incógnitas foram resolvidas em R1–R15.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner Security | Branch, ADRs, push, PR, merge e consulta de PR rodam no runner com `gh`, despachados pela WSS de saída. O backend não chama o GitHub para escrever nem abre conexão de entrada. | ✅ |
| II. Event-Driven Reactive Kanban | As colunas continuam disparando agentes e o `auto_advance` não muda. **Violação**: o texto atual prende cards de Entrega ao quadro padrão e não prevê a feature branch nem o merge na coluna final. | ⚠️ emenda |
| III. Delivery Phasing & Spec-Driven Workflow | **Violação**: o princípio exige fases configuráveis, aprovadas uma a uma, com Task Breakdown e Execution fixas, e a feature as remove. O fluxo continua spec-driven: PRD aprovado → decisões técnicas com ADRs aprovadas → cards. | ⚠️ emenda |
| IV. Strict Technology Stack | Stack inalterada, sem Tailwind e sem dependência nova. | ✅ |
| V. Test-First & Observability | Contratos REST, WS e protocolo v7 com pytest. Logs dos jobs de épico seguem por `LOG_STREAM` em tempo real. | ✅ |
| Governança | Mudança de esquema e de protocolo registrada na ADR-0019. | ✅ |

**Resolução**: a feature inclui a emenda **2.0.0** da constituição como primeira tarefa (R1).

- **Princípio III, reescrito como "Epic Lifecycle & Spec-Driven Workflow"**: PRD aprovado (Discover ou criação manual) → épico técnico com decisões ligadas a requisitos, cada uma aprovada ou revisada → aprovação do épico cria a feature branch com as ADRs e gera os cards → cards executam e mergeiam na feature branch → PR de feature para a main conclui o épico.
- **Princípio II**: cards vinculados a um épico podem estar em qualquer quadro. Cards de épico com feature branch partem dela e, na coluna final, mergeiam nela.

**Re-check pós-design**: com a emenda aplicada, todos os princípios ficam ✅. O design não introduz conexão de entrada nem stack nova.

## Project Structure

### Documentation (this feature)

```text
specs/029-epics-replace-deliveries/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── adr-0019-epics-replace-deliveries.md
├── contracts/
│   ├── rest-api.md
│   ├── runner-protocol.md
│   ├── agent-envelope.md
│   ├── mcp-tools.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
.specify/memory/constitution.md          # emenda 2.0.0

backend/
├── alembic/versions/0016_epics.py       # rename + conversão + remoção de fases
├── app/models/
│   ├── epic.py                          # ex-delivery.py (sem DeliveryStageData)
│   ├── epic_archive.py                  # ex-delivery_archive.py
│   ├── tech_decision.py                 # TechRound, TechDecision, TechDecisionVersion
│   ├── discover.py                      # kind, epic_id, TECH_CLOSE, REVIEW_SCOPE
│   ├── task_card.py                     # epic_id, requirement_refs, decision_keys, pr_url
│   ├── project.py                       # adr_dir
│   └── enums.py                         # EpicStatus; sai StageStatus/fases/JobKind.STAGE
│   (removidos: delivery_phase.py)
├── app/schemas/                         # epic.py, epic_report.py, tech_decision.py, ws_messages.py (v7)
├── app/services/
│   ├── epics.py                         # ex-deliveries.py: CRUD, estados, aprovação, progresso
│   ├── epic_technical.py                # start/close/review, aplicação do envelope de decisões
│   ├── epic_execution.py                # preparação, geração de cards, finalize/check do PR, poller
│   ├── epic_report.py · epic_archive.py # ex-delivery_*
│   ├── discover.py · discover_envelope.py  # kind technical, envelope `decisions`, prompt com RF-NN
│   ├── orchestrator.py                  # EPIC_DISPATCH, base_branch da feature, merge na coluna final, conflito
│   ├── boards.py · handoffs.py          # sem restrição de quadro; pendência de conflito
│   └── agent_presets.py                 # Arquiteto técnico, Gerador de cards
│   (removidos: delivery_phases.py, task_parser.py se sem uso)
├── app/api/v1/epics.py                  # ex-deliveries.py; sai phases.py
└── tests/                               # test_epics, test_epic_technical, test_epic_execution, test_migration_0016, test_ws_protocol_v7

runner/agentic_runner/
├── executor.py                          # run_epic_job, merge_pull_request, error_code; sai run_stage_job
├── job_worktrees.py                     # epics/<epic> com branch; sai deliveries/
├── client.py                            # v7
└── tools/github.py                      # merge_pull_request, ensure_draft_pr, pr_ready/edit, pr_state
runner/tests/                            # test_epic_jobs, test_merge_pull_request

mcp-server/agentic_mcp/tools/
├── epics.py                             # ex-deliveries.py
├── discover.py · kanban.py · config.py · read.py   # confirm_idea → epic_id, epic_id nos cards, escopos de pipeline
mcp-server/tests/test_epic_tools.py

frontend/src/
├── pages/EpicsPage.tsx · EpicPage.tsx   # ex-DeliveriesPage
├── components/epic/
│   ├── EpicsView.tsx · EpicHeader.tsx · EpicTabs.tsx
│   ├── ProductTab.tsx · TasksTab.tsx
│   ├── TechnicalTab.tsx · DecisionList.tsx · DecisionRow.tsx · DecisionDiff.tsx · ApprovalBar.tsx · ApproveDialog.tsx
│   └── ArchiveDialog.tsx · DeleteDialog.tsx
│   (removidos: components/delivery/*, settings/DeliveryPhasesTab, PhaseCardRow, PhaseFormModal, phaseRules)
├── components/discover/                 # reaproveitados pela aba Técnico
├── components/kanban/                   # filtro por épico, refs e PR no card
├── hooks/useEpic.ts · useApprovalDraft.ts
├── lib/lineDiff.ts
└── routes/paths.ts                      # epics
```

**Structure Decision**: aplicação web existente (backend + frontend + runner + mcp-server). Os arquivos de Entrega são renomeados para épico, e não duplicados. A camada técnica fica em serviços próprios (`epic_technical`, `epic_execution`), que reaproveitam o Discover e o orchestrator.

## Incrementos de entrega

Ordem sugerida para `/speckit-tasks`, cada um testável sozinho:

1. **Fundação (US1)**: emenda da constituição, migração 0016, rename para épico em backend, MCP e frontend, abas Produto e Tarefas, filtro do Kanban, remoção de fases. O protocolo v7 já sai sem `STAGE_*`.
2. **Técnico (US2 + US3)**: conversa técnica, envelope de decisões, versões e rodadas, lista com aprovação, revisão e diff.
3. **Execução (US4 + US5)**: job de épico (prepare, update_adrs, generate_cards, finalize_pr, check_pr), base da feature branch, merge na coluna final, conflito e conclusão.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Princípio III (fases) reescrito | O fluxo de fases é exatamente o que a feature remove: UI confusa, trabalho em dois lugares e gates demais | Manter fases como modo legado mantém dois modelos e o stepper como referência (rejeitado no grilling, Q8) |
| Princípio II (cards de entrega só no quadro padrão) relaxado | O usuário escolhe o quadro na aprovação (Q10) e os cards de épico precisam da feature branch | Fixar no quadro padrão contradiz a decisão do produto e não resolve a base do branch |
| Protocolo v7 incompatível com v6 | `STAGE_*` deixa de existir e o merge precisa de `error_code` | Manter v6 com campos opcionais deixaria mensagens de fase mortas no protocolo |
