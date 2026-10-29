# Implementation Plan: Cards unificados de fase e passos

**Branch**: `feature/5f5dd136-refatora-o-da-tela-de-fases-da-entrega` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/024-unified-phase-cards/spec.md`

## Summary

Hoje a aba "Fases da entrega" tem dois blocos:

- uma linha de cards de fase (`PhaseCardRow`);
- abaixo dela, uma grade de `PipelineBox` com os passos.

Cada fase passa a ser **um único card** dentro do painel "Fases da entrega". O card reúne:

- cabeçalho com alça ou cadeado, título, lápis e ⋯;
- descrição;
- lista de passos.

Os cards seguem numa linha horizontal com rolagem, com 320px de largura, alinhados pelo topo.

A mudança é **só no frontend** e reaproveita o que já existe:

- o hook `usePhaseAutosave` e suas intenções (`addPhase`, `editPhase`, `movePhase`, `removePhase`, `setSteps`);
- o `PhaseFormModal`;
- o `RemoveDialog`;
- o `StepEditor`.

O corpo de passos sai do `PipelineBox` para um componente reutilizável (`StepList`). Ele é usado dentro do card de fase e continua envolvido pelo `PipelineBox` na aba "Colunas do Kanban". O bloco de pipelines separado e o `LockedPhaseBox` deixam de existir na aba de fases.

## Technical Context

**Language/Version**: TypeScript strict (frontend). Backend, MCP e runner não mudam.

**Primary Dependencies**: React 19, styled-components, TanStack Query 5, `@dnd-kit/core` 6 + `@dnd-kit/sortable` 10 e lucide-react, todos já instalados. **Nenhuma dependência nova.**

**Storage**: N/A, sem mudança de esquema nem de API.

**Testing**: Vitest + Testing Library (`npm test`), `npm run typecheck`.

**Target Platform**: control plane web, rota `/projects/:id/pipelines/phases`.

**Project Type**: aplicação web (só a parte `frontend/` é afetada).

**Performance Goals**: sem nova requisição. Cada ação continua gerando um único `PUT /phases` ou `PUT /pipeline`, como na feature 023.

**Constraints**:
- **Arrastar sem conflito.** Arrastar uma fase e arrastar um passo não podem interferir um no outro (SC-003). Ver [research R2](research.md#r2-dnd-aninhado-fases-x-passos).
- **Abas de colunas e Discover sem regressão.**
- **Testes da feature 023 continuam válidos** (SC-004), adaptados à nova estrutura.

**Scale/Scope**: 4 user stories e 15 FRs.
- 2 componentes alterados: `PhaseCardRow` e `DeliveryPhasesTab`.
- 1 componente refatorado: `PipelineBox`, de onde é extraído o `StepList`.
- 1 conjunto de testes reescrito em parte.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | Nada passa pelo runner e não há conexão nova. | ✅ |
| II. Kanban reativo | Colunas, `auto_advance` e pipelines de coluna sem mudança. O `PipelineBox` das colunas continua com o mesmo comportamento. | ✅ |
| III. Delivery Phasing | Regras inalteradas: fixas no fim, bloqueio só estrutural com entregas ativas (v1.3.0), passos configuráveis e ordenáveis por fase. A feature muda apenas a apresentação. | ✅ |
| IV. Stack | Styled Components, sem Tailwind. `@dnd-kit` já em uso. Nada novo. | ✅ |
| V. Test-First & Observability | Testes de UI em Vitest atualizados antes ou junto com a mudança, tipagem estrita mantida. | ✅ |
| Governança | Sem mudança de esquema, API ou princípio, então não precisa de ADR. | ✅ |

**Re-check pós-design**: o design ([data-model](data-model.md), [contracts/ui-phases-tab.md](contracts/ui-phases-tab.md)) não introduz violações. **Gate: PASS.**

## Project Structure

### Documentation (this feature)

```text
specs/024-unified-phase-cards/
├── plan.md                    # este arquivo
├── spec.md
├── research.md                # Phase 0 (R1–R6)
├── data-model.md              # Phase 1 (sem mudança de dados; estado de UI)
├── quickstart.md              # Phase 1
├── contracts/
│   └── ui-phases-tab.md       # aba "Fases da entrega" unificada
├── checklists/requirements.md
└── tasks.md                   # Phase 2 (/speckit-tasks — não criado aqui)
```

### Source Code (repository root)

```text
frontend/src/components/settings/
├── PipelineBox.tsx              # extrai StepList (DndContext vertical + StepEditor + "+ Passo");
│                                #   PipelineBox = Panel + título + extra + StepList; remove LockedPhaseBox;
│                                #   "+ Passo" desabilitado com catálogo vazio
├── PhaseCardRow.tsx             # card unificado: cabeçalho + descrição + StepList (ou aviso da Execução);
│                                #   largura 320px, align-items flex-start; novas props de passos
├── DeliveryPhasesTab.tsx        # um painel só: texto unificado, avisos (travamento, sem agentes, erro),
│                                #   PhaseCardRow; remove o bloco Grid/PipelineBox/LockedPhaseBox
├── DeliveryPhasesTab.test.tsx   # testes migrados de "grid" para dentro dos cards + novos casos
├── PipelineSettings.tsx         # inalterado (continua importando Grid/PipelineBox)
└── StepEditor.tsx               # inalterado
```

**Structure Decision**:
- Continua a separação da feature 023: `DeliveryPhasesTab` com autosave e `PipelineSettings` com rascunho manual.
- O `StepList` é o único ponto em que a lógica de passos fica (normalização do primeiro passo, reordenação, adicionar e remover). As duas abas usam o mesmo componente, o que evita duplicar código.

## Implementation Notes (ordem sugerida)

1. **Extrair `StepList`** de `PipelineBox`, sem mudança visual nas colunas:
   - o `PipelineBox` passa a ser só um invólucro;
   - o "+ Passo" fica desabilitado quando `agents` está vazio (hoje quebraria em `agents[0]!`).
2. **Card unificado** em `PhaseCardRow`:
   - `FreeCard` e `FixedCard` ganham o `StepList`, e o card da Execução ganha o aviso com o botão "Colunas do Kanban";
   - largura 320px e `align-items: flex-start` na linha;
   - novas props: `stepsByKey`, `agents`, `onStepsChange`, `onOpenAgents`, `onGoToColumns`.
3. **`DeliveryPhasesTab`**:
   - texto unificado e aviso "Nenhum agente cadastrado" no topo do painel;
   - remover o bloco de grade, junto com o texto "Escolha os agentes…".
4. **Testes**:
   - migrar os casos de "agents grid" para dentro dos cards (`phase-card-<key>`);
   - novos casos: reordenar um passo não altera a ordem das fases; catálogo vazio com "+ Passo" desabilitado; ausência da grade separada.
5. **Validação**: [quickstart.md](quickstart.md).

**Riscos**:
- **DnD aninhado**: um gesto de passo pode disparar o arrasto da fase. Mitigação em [R2](research.md#r2-dnd-aninhado-fases-x-passos): contextos separados e ativador restrito à alça. Coberto por teste.
- **Transformação horizontal** do card durante o arrasto de fase, com passos dentro dele. O `translate3d` só no eixo x já existe e afeta o card inteiro, o que é o esperado.
- **Seletores de testes** baseados em `pipeline-<título>` deixam de existir na aba de fases. Os novos testes usam `phase-card-<key>`.

## Complexity Tracking

Sem violações da constituição a justificar.
