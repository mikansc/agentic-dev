# Contract: UI — aba "Fases da entrega" unificada

Rota: `/projects/:id/pipelines/phases`. Componentes em `frontend/src/components/settings/`. Este contrato substitui a seção de estrutura de [ui-phases-tab da 023](../../023-phase-cards-autosave/contracts/ui-phases-tab.md). As intenções, o modal, o diálogo de remoção e o autosave continuam como lá.

## Estrutura

```text
DeliveryPhasesTab
└── Panel "Fases da entrega"
    ├── Cabeçalho
    │   ├── "Fases da entrega" + texto unificado (research R6)
    │   ├── SaveIndicator (aria-live=polite): "" | "Salvando…" | "Salvo"
    │   └── "Adicionar fase" (desabilitado: 12 fases | entregas ativas)
    ├── Limite de 12 fases (texto), quando cheio
    ├── Notice de entregas ativas, quando !editable
    ├── Notice de conflito / ErrorText role=alert, quando houver
    ├── Aviso "Nenhum agente cadastrado" + "Cadastrar agente", quando o catálogo está vazio
    └── PhaseCardRow (flex nowrap, overflow-x auto, align-items flex-start, aria-label="Fases da entrega")
        ├── SortableContext(horizontal) — card livre × N   (320px, data-testid="phase-card-<key>")
        │     [grip "Reordenar <nome>"] Título [✎ "Editar <nome>"] [⋯ "Mais ações de <nome>"]
        │     descrição (opcional, 2 linhas)
        │     StepList (DndContext vertical próprio): StepEditor × n | "Nenhum passo…" ; [+ Passo]
        ├── card fixo "Lista de Tarefas"
        │     [🔒 "Fase fixa"] Título [✎]  · descrição · StepList
        └── card fixo "Execução"
              [🔒 "Fase fixa"] Título [✎]  · descrição
              "Os agentes da Execução são configurados nas colunas do Kanban." [Colunas do Kanban]
```

**Removidos da aba**:
- o texto "Escolha os agentes de cada etapa…";
- o `Grid` de `PipelineBox`;
- o `LockedPhaseBox`;
- o estado vazio que substituía a grade.

## Estados de controle

| Situação | Alça / ⋯ | Lápis | StepList / "+ Passo" |
|---|---|---|---|
| Normal | habilitados | habilitado | habilitados |
| Entregas ativas | desabilitados | habilitado | habilitados |
| Fase pendente (sem chave do servidor) | desabilitados | desabilitado | desabilitados |
| Catálogo vazio | habilitados | habilitado | "Nenhum passo…"; "+ Passo" desabilitado |

## Testes (Vitest + Testing Library) — `DeliveryPhasesTab.test.tsx`

- O cabeçalho mostra o texto unificado. Não existem "Descartar", "Salvar fases", "Salvar pipeline" nem o texto "Escolha os agentes de cada etapa".
- Não existe nenhum `data-testid^="pipeline-"` na aba. Cada `phase-card-<key>` contém título, descrição e os passos da fase.
- Os casos de autosave de passos da 023 (adicionar, trocar agente, encadear, remover sem diálogo) rodam dentro de `phase-card-<key>`.
- Reordenar uma fase pelo teclado gera `PUT /phases` e nenhum `PUT /pipeline`. Os passos continuam no card da fase movida.
- Reordenar passos dentro de um card gera só `PUT /pipeline` daquela fase, sem `PUT /phases`.
- O card da Execução tem cadeado, lápis, descrição, aviso e o botão "Colunas do Kanban" que navega para `/pipelines/columns`. Não tem "+ Passo".
- O card de "Lista de Tarefas" tem cadeado e "+ Passo" habilitado.
- Com catálogo vazio, o aviso "Nenhum agente cadastrado" aparece uma vez e os 5 cards aparecem. O "+ Passo" fica desabilitado em todos.
- O card pendente tem "+ Passo" desabilitado até a resposta do servidor.
- Com entregas ativas, alças e ⋯ ficam desabilitados, e lápis e "+ Passo" ficam habilitados.

`PipelineSettings.test.tsx`: sem mudança esperada. O `PipelineBox` das colunas mantém título, `extra` (Auto-advance) e passos.
