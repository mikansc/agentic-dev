# Implementation Plan: Refatoração da tela de fases da entrega

**Branch**: `feature/5f5dd136-refatora-o-da-tela-de-fases-da-entrega` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md) | **ADR**: [adr-0014](adr-0014-phase-cards-autosave.md)

**Input**: Feature specification from `/specs/023-phase-cards-autosave/spec.md`

## Summary

A aba "Fases da entrega" troca a lista vertical com rascunho ("Descartar"/"Salvar fases") e o "Salvar pipeline" separado por:

- uma **linha horizontal de cards de fase**, com alça de arrastar, lápis que abre modal e menu ⋯ "Remover";
- a **grade de agentes** atual, que segue a ordem dos cards;
- **salvamento automático** em toda ação, com indicador "Salvando…/Salvo", rollback em erro e recarga em conflito.

Abordagem:

- **Backend**:
  - Nova coluna `delivery_phases.description` (≤ 80, nullable), criada pela migração `0012` com backfill das fases padrão.
  - `PUT /phases` passa a aceitar a reordenação das fases livres.
  - Com entregas ativas, `PUT /phases` só recusa mudanças **estruturais** (sequência de chaves diferente). Renomear e descrever são aceitos e atualizados no lugar.
  - O MCP expõe o campo `description`.
- **Frontend**:
  - Novo `DeliveryPhasesTab`, com `PhaseCardRow` (dnd-kit horizontal + `KeyboardSensor`), `PhaseFormModal`, a grade e `LockedPhaseBox` para Execução.
  - Hook `usePhaseAutosave` com uma fila serial de intenções. Cada job monta a requisição a partir do último estado confirmado, de modo que ações rápidas não conflitam e só a ação que falhou é desfeita.
  - `PipelineSettings` fica só com colunas + discover, e o "Salvar pipeline" deixa de enviar `phases`.
- **Constituição**: Princípio III emendado (bloqueio só estrutural), via ADR-0014.

## Technical Context

**Language/Version**: Python 3.12+ (backend, mcp-server), TypeScript strict (frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2.
- MCP: pacote `agentic_mcp` (stdio + endpoint remoto montado no backend).
- Frontend: React 19, styled-components, TanStack Query 5, `@dnd-kit/core` 6 + `@dnd-kit/sortable` 10 (já instalados), lucide-react. **Nenhuma dependência nova.**

**Storage**: PostgreSQL (produção) e SQLite nos testes. Uma coluna nova (`delivery_phases.description`), criada na migração `0012`.

**Testing**: pytest (backend, mcp-server), Vitest + Testing Library (frontend), mypy.

**Target Platform**: control plane web; o runner não é afetado.

**Project Type**: aplicação web (backend + frontend) com servidor MCP.

**Performance Goals**: "Salvo" ou erro em até 2 s em rede normal (SC-003). Cada ação gera uma requisição pequena (lista de ≤ 12 fases, ou os passos de uma fase).

**Constraints**:
- A ordem das gravações tem que ser a ordem das ações (FR-023).
- A UI nunca termina mostrando um estado diferente do salvo depois de erro ou conflito (SC-004).
- Clientes MCP/API antigos não podem apagar descrições sem querer.
- As abas Colunas e Discover não regridem.

**Scale/Scope**: 5 user stories, 29 FRs. Escopo da mudança:
- 1 migração;
- 1 endpoint alterado (`PUT /phases`) e 1 com campo novo (`GET /phases`);
- 1 ferramenta MCP alterada;
- 1 aba reescrita e 1 componente simplificado (`PipelineSettings`).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | Nada passa pelo runner. Nenhuma conexão nova. | ✅ |
| II. Kanban reativo | Colunas, `auto_advance` e pipelines de coluna sem mudança. O "Salvar pipeline" das colunas continua manual. | ✅ |
| III. Delivery Phasing | **Viola a redação atual**, que diz "The phase configuration MUST NOT change while the project has active Deliveries". A feature libera renomear e descrever com entregas ativas. Ciclo, fixas no fim e auditoria de arquivadas ficam como estão. A reordenação de refinamento não é proibida pelo texto, mas passa a ficar explícita. | ⚠️ justificado: emenda v1.3.0 (ver Complexity Tracking, ADR-0014, research R1/R10) |
| IV. Stack | Styled Components, sem Tailwind. Drag and drop com `@dnd-kit`, já usado. Pydantic v2 strict (`extra="forbid"` mantido). Alembic para a migração. | ✅ |
| V. Test-First & Observability | Contratos REST e MCP com pytest; UI com Vitest. `PHASES_UPDATED` continua em tempo real, agora também em gravações só de texto. Tipagem estrita mantida. | ✅ |
| Governança | Mudança de esquema documentada no [ADR-0014](adr-0014-phase-cards-autosave.md). | ✅ |

**Re-check pós-design**: o design (data-model, contracts) mantém a mesma avaliação. A única pendência é a emenda do Princípio III, que é a primeira tarefa da implementação (`/speckit-constitution`), antes de mudar o serviço. Não há outras violações. **Gate: PASS (com emenda).**

## Project Structure

### Documentation (this feature)

```text
specs/023-phase-cards-autosave/
├── plan.md                         # este arquivo
├── spec.md
├── research.md                     # Phase 0 (R1–R12)
├── data-model.md                   # Phase 1
├── quickstart.md                   # Phase 1
├── adr-0014-phase-cards-autosave.md
├── contracts/
│   ├── rest-api.md                 # GET/PUT /phases
│   ├── mcp-tools.md                # get_phases / update_phases
│   └── ui-phases-tab.md            # aba "Fases da entrega"
├── checklists/requirements.md
└── tasks.md                        # Phase 2 (/speckit-tasks — não criado aqui)
```

### Source Code (repository root)

```text
.specify/memory/constitution.md            # Princípio III emendado → v1.3.0

backend/
├── alembic/versions/0012_phase_description.py      # NOVO: coluna + backfill
├── app/models/enums.py                    # PHASE_DESCRIPTION_MAX; DEFAULT_PHASES com descrição
├── app/models/delivery_phase.py           # description: Mapped[str | None]
├── app/schemas/phases.py                  # PhaseRead/PhaseWrite.description
├── app/services/delivery_phases.py        # seed; _validate sem regra de ordem; bloqueio estrutural; update in-place
└── tests/
    ├── test_delivery_phases.py            # casos do contracts/rest-api.md
    ├── test_migration_0012_data.py        # NOVO
    └── test_migrations.py                 # head = 0012

mcp-server/
├── agentic_mcp/tools/config.py            # Phase.description; exclude_unset; descrição de update_phases
└── tests/{contract/test_tools.py, integration/test_flows.py}

frontend/src/
├── types/api.ts                           # ProjectPhase.description; PhaseConfigUpdate.description
├── hooks/usePhaseAutosave.ts              # NOVO: fila serial de intenções + estado otimista
├── hooks/usePhaseAutosave.test.ts         # NOVO
├── components/settings/
│   ├── DeliveryPhasesTab.tsx              # NOVO: cabeçalho, indicador, avisos, linha + grade
│   ├── DeliveryPhasesTab.test.tsx         # NOVO
│   ├── PhaseCardRow.tsx                   # NOVO: cards (dnd-kit horizontal, KeyboardSensor), menu ⋯
│   ├── PhaseFormModal.tsx                 # NOVO: adicionar/editar (título, descrição, contador)
│   ├── PhaseFormModal.test.tsx            # NOVO
│   ├── PipelineBox.tsx                    # extraído de PipelineSettings (reuso nas duas abas) + LockedPhaseBox
│   ├── phaseRules.ts                      # MAX_PHASES, MAX_PHASE_NAME, MAX_PHASE_DESCRIPTION, lockedMessage, validação
│   ├── PipelineSettings.tsx               # só colunas + discover; "Salvar pipeline" fora da aba de fases
│   ├── PipelineSettings.test.tsx          # ajustado
│   ├── PhaseListEditor.tsx                # REMOVIDO
│   └── PhaseListEditor.test.tsx           # REMOVIDO
└── pages/PipelinesPage.tsx                # aba phases → DeliveryPhasesTab
```

**Structure Decision**:
- Aplicação web existente: `backend/`, `frontend/` e `mcp-server/`.
- O runner não muda.
- A aba de fases vira um componente próprio, sem rascunho, porque mistura o autosave de dois recursos (`/phases` e `/pipeline`).
- `PipelineSettings` mantém o rascunho manual só onde ele continua existindo.

## Implementation Notes (ordem sugerida)

1. **Constituição + ADR**: emendar o Princípio III, depois de aprovado o ADR-0014.
2. **Backend** (US4, US5):
   - migração `0012`, modelo e schemas;
   - serviço: bloqueio estrutural, update in-place e reordenação;
   - testes.
3. **MCP** (US5): campo, serialização e descrição da ferramenta; testes.
4. **Frontend, base**:
   - tipos e `phaseRules`;
   - extrair `PipelineBox`;
   - `PipelineSettings` só com colunas e discover. Isso já corrige o bug de sobrescrita dos passos das fases.
5. **Frontend, autosave** (US3): `usePhaseAutosave` com testes unitários da fila (ordem, rebase de `version`, rollback parcial, `phases_changed`, `tempId` → `key`).
6. **Frontend, UI** (US1, US2): `PhaseFormModal`, `PhaseCardRow`, `DeliveryPhasesTab`, troca na `PipelinesPage` e remoção de `PhaseListEditor`.
7. **Validação**: [quickstart.md](quickstart.md).

**Riscos**:

- **Uids estáveis dos passos entre respostas do servidor.** Sem eles, o dnd-kit remonta os itens e perde o foco. Mitigação: mapear os uids por posição e agente, preservando os uids existentes ao aplicar a resposta.
- **Evento `PHASES_UPDATED` da própria gravação**, que invalida `phases`/`pipeline` durante a fila. A tela não pisca, porque o estado exibido é confirmado + pendentes. O refetch só atualiza o confirmado.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Princípio III: renomear/descrever fases com entregas ativas | PRD e FR-025: corrigir textos sem arquivar entregas. As entregas guardam a chave imutável, então renomear não muda em que fase elas estão, e arquivadas usam a auditoria. | Manter o bloqueio total contraria um requisito explícito do PRD. Criar fases "aliases" de exibição duplicaria o conceito de nome. |
