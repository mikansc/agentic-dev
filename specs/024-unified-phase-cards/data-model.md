# Data Model: Cards unificados de fase e passos

**Sem mudança de dados persistidos, API ou MCP.** As entidades `DeliveryPhase` (chave, nome, descrição, posição, fixa) e os passos de fase do pipeline continuam como definidos na feature 023 ([data-model da 023](../023-phase-cards-autosave/data-model.md)).

## Estado de UI (frontend)

Todo o estado vem de `usePhaseAutosave(projectId)`, sem alteração:

| Campo | Uso no card unificado |
|---|---|
| `phases: ProjectPhase[]` | Ordem dos cards. As livres são ordenáveis e as fixas ficam no fim. |
| `stepsByKey: Record<phaseKey, StepDraft[]>` | Passos exibidos no `StepList` de cada card. |
| `pendingKeys: Set<string>` | Card com aparência pendente: alça e ⋯ desabilitados, `StepList` desabilitado. |
| `config.editable` | `false` desabilita adicionar, mover e remover. Texto e passos continuam editáveis. |
| `status`, `error`, `notice` | Status "Salvando…/Salvo", erro e aviso de conflito no topo do painel. |

Intenções disparadas a partir do card:

| Ação no card | Intenção |
|---|---|
| Lápis → modal → confirmar | `editPhase` |
| Arrastar a alça do cabeçalho / teclado | `movePhase` |
| ⋯ → Remover → confirmar | `removePhase` |
| Qualquer mudança no `StepList` | `setSteps { phaseKey, steps }` |

## Props novas de `PhaseCardRow`

| Prop | Tipo | Descrição |
|---|---|---|
| `stepsByKey` | `Record<string, StepDraft[]>` | Passos por fase. |
| `agents` | `Agent[]` | Catálogo. Quando vazio, o "+ Passo" fica desabilitado. |
| `onStepsChange` | `(phaseKey, steps) => void` | Repassa para `dispatch({ kind: 'setSteps' })`. |
| `onOpenAgents` | `() => void` | Abrir o agente na aba Agentes. |
| `onGoToColumns` | `() => void` | Botão do card da Execução. |
