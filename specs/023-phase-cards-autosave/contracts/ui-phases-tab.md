# Contract: UI — aba "Fases da entrega" (Pipelines)

> **Estrutura substituída** por [specs/024-unified-phase-cards/contracts/ui-phases-tab.md](../../024-unified-phase-cards/contracts/ui-phases-tab.md): os passos passaram para dentro dos cards de fase. Modal, intenções e autosave continuam valendo como descritos aqui.

Rota: `/projects/:id/pipelines` (aba `phases`). Componentes em `frontend/src/components/settings/`.

## Estrutura

```text
DeliveryPhasesTab
├── Cabeçalho
│   ├── "Fases da entrega" + texto explicativo (inalterado)
│   ├── SaveIndicator (aria-live=polite): "" | "Salvando…" | "Salvo"
│   └── Botão "Adicionar fase" (desabilitado: 12 fases | entregas ativas | sem permissão)
├── Notice de entregas ativas (lockedMessage atual), quando !editable
├── Notice de conflito (phases_changed), quando houver
├── ErrorText role=alert (último erro), quando houver
├── PhaseCardRow (flex nowrap, overflow-x auto, aria-label="Fases da entrega")
│   ├── SortableContext(horizontal): PhaseCard × fases livres
│   │     [grip "Reordenar <nome>"] Título [✎ "Editar <nome>"] [⋯ "Mais ações de <nome>" → "Remover"]
│   │     descrição (opcional)
│   └── PhaseCard fixo × 2 (Lista de Tarefas, Execução)
│         [🔒 "Fase fixa"] Título [✎ "Editar <nome>"]
│         descrição (opcional)
└── Grade (auto-fill minmax(320px,1fr)), na ordem dos cards
    ├── PipelineBox por fase ≠ execution (passos com autosave; remover sem confirmação)
    │     (desabilitado enquanto a fase recém-adicionada não tem chave)
    └── LockedPhaseBox (execution): "Os agentes da Execução são configurados nas colunas do Kanban." + link "Colunas do Kanban"
```

O catálogo de agentes vazio substitui só a grade pelo estado vazio atual ("Nenhum agente cadastrado"). A linha de cards continua visível.

## PhaseFormModal

| Modo | Título do modal | Campos | Confirmar |
|---|---|---|---|
| `add` | "Adicionar fase" | Título*, Descrição | "Adicionar" → intenção `addPhase` (entra antes de Lista de Tarefas) |
| `edit` | "Editar fase" | Título*, Descrição (pré-preenchidos) | "Salvar" → `editPhase` (sem mudança → só fecha) |

**Validação**:

- **Título**:
  - "Informe um título.";
  - "Use no máximo 60 caracteres.";
  - "Já existe uma fase com esse nome." (casefold, comparado com as outras fases).
- **Descrição**: contador `n/80` sempre visível. Acima de 80, o contador fica em erro e a confirmação é bloqueada. Só espaços conta como vazia.

## Interações e intenções

| Ação | Intenção | Bloqueada com entregas ativas |
|---|---|---|
| Confirmar "Adicionar fase" | `addPhase` | sim |
| Confirmar edição pelo lápis | `editPhase` | **não** |
| Soltar card em outra posição (mouse ou teclado) | `movePhase` | sim (alça desabilitada) |
| ⋯ → Remover → confirmar diálogo | `removePhase` | sim (⋯ desabilitado) |
| "+ Passo", trocar agente, reordenar passos, encadear, remover passo | `setSteps` | não (inalterado) |

**Diálogo de remoção**: o texto atual de agentes perdidos se mantém. "A remoção só vale ao salvar." passa a ser "A fase é removida ao confirmar."

## Abas Colunas do Kanban / Discover

- Barra com "Salvar pipeline" **só** nessas abas.
- O rascunho cobre colunas + discover, e o `PUT /pipeline` não envia `phases`.

## Testes (Vitest + Testing Library)

**`DeliveryPhasesTab.test.tsx`**:

- O cabeçalho não tem "Descartar", "Salvar fases" nem "Salvar pipeline".
- Adicionar pelo modal → `PUT /phases` com a fase antes de `task_breakdown` → "Salvando…" e depois "Salvo".
- Editar com entregas ativas → `PUT /phases` com a mesma sequência de chaves.
- Com entregas ativas, "Adicionar fase", as alças e os ⋯ ficam desabilitados.
- Reordenar pelo teclado (espaço, →, espaço) → `PUT /phases` com a nova ordem. Soltar na mesma posição não gera requisição.
- Cards fixos sem alça e sem ⋯; Execução com o box de fase bloqueada na grade.
- Remover passo → `PUT /pipeline` imediato, sem diálogo.
- Erro 500 num `PUT` → a tela volta ao estado anterior e mostra o erro.
- 409 `phases_changed` → refetch e aviso.
- Duas ações rápidas → as requisições saem em sequência, a segunda com a `version` devolvida pela primeira.

**`PhaseFormModal.test.tsx`**: regras de título (vazio, > 60, duplicado casefold) e contador da descrição.

**`PipelineSettings.test.tsx`** (ajustado): "Salvar pipeline" ausente na aba de fases; na aba de colunas, o corpo não contém `phases`.

**Remoção**: `PhaseListEditor.tsx` e o teste dele saem; o que ainda servir (`lockedMessage`, `RemoveDialog`, `MAX_PHASES`) vai para os novos módulos.
