---

description: "Task list for 024-unified-phase-cards"
---

# Tasks: Cards unificados de fase e passos

**Input**: Design documents from `/specs/024-unified-phase-cards/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui-phases-tab.md, quickstart.md

**Tests**: Incluídos, porque a constituição exige (Princípio V, Test-First). Em cada bloco, escreva ou ajuste os testes antes da implementação e confirme que falham.

**Organization**: Tarefas agrupadas por user story (spec.md). US1 e US2 são P1; US3 e US4 são P2.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: user story da tarefa (US1…US4)

## Path Conventions

- Só frontend: `frontend/src/components/settings/`.
- Backend, MCP e runner não mudam.
- Os testes da aba ficam em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`. Os helpers (`setup`, `row`, `cardNames`, `layOutCards`, `emptyPipeline`, `phaseSteps`, `saved`) já existem no arquivo.

---

## Phase 1: Setup

Sem tarefas: não há dependência nova, configuração ou migração (plan.md → Technical Context).

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: extrair a lista de passos do `PipelineBox` para um componente reutilizável (`StepList`), sem mudar o comportamento da aba "Colunas do Kanban" (research R1, R4).

**⚠️ CRITICAL**: o card unificado (US1) depende do `StepList`.

- [X] T001 Rodar `cd frontend && npm test -- src/components/settings/PipelineSettings.test.tsx` e registrar que está verde, como linha de base da aba de colunas antes da extração
- [X] T002 Em `frontend/src/components/settings/PipelineBox.tsx`, extrair `export function StepList({ entries, agents, onChange, onOpenAgents, disabled = false })` com:
  - a função `normalize`;
  - `useSensors(useSensor(PointerSensor))`;
  - o `DndContext` vertical com `onDragEnd`/`arrayMove`;
  - o `SortableContext` + `Agents` com os `StepEditor`;
  - o vazio "Nenhum passo — a etapa não dispara execução.";
  - o botão "+ Passo".

  O "+ Passo" passa a ficar `disabled={disabled || agents.length === 0}` (research R4) e só lê `agents[0]!.id` quando há agentes. `PipelineBox` mantém a mesma assinatura e renderiza `Panel` (com `data-testid` e `aria-disabled` atuais) + `Row` (título + `extra`) + `<StepList …/>`. `Grid` e `nextStepUid` continuam exportados.
- [X] T003 Rodar de novo `npm test -- src/components/settings/PipelineSettings.test.tsx` e `npm run typecheck`. Os dois devem continuar verdes, sem mudança nos testes de colunas (depende de T002).

**Checkpoint**: `StepList` disponível; aba de colunas idêntica.

---

## Phase 3: User Story 1 - Configurar fase e passos no mesmo card (Priority: P1) 🎯 MVP

**Goal**: cada fase é um único card com cabeçalho (alça, título, lápis, ⋯), descrição e lista de passos. A grade separada de agentes some da aba.

**Independent Test**: abrir a aba e ver um card por fase, sem `data-testid^="pipeline-"`. Num card, editar o texto pelo lápis e adicionar, trocar, encadear e remover passos. Cada ação gera o `PUT` esperado.

### Testes (escrever primeiro)

- [X] T004 [US1] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`, adicionar um helper `cardSteps(key)` que retorna `within(screen.getByTestId(\`phase-card-${key}\`))`. Migrar os testes do bloco `describe('agents grid (US2)')` para um bloco `describe('unified cards (US1)')` que localiza os passos dentro de `phase-card-<key>` em vez de `pipeline-<título>`:
  - "autosaves each step change with only that phase": passa a usar o card `discovery` (fase livre, porque as fixas só ganham passos em US3) e troca a chave `task_breakdown` por `discovery` nas asserções de `updatePipeline`;
  - "removes a step at once, without a dialog": card `discovery`;
  - "disables the box of a phase until the server returns its key": localizar o card novo pelo título "Nova" dentro de `getByRole('list', { name: 'Fases da entrega' })`. O "+ Passo" fica desabilitado até `finish(...)`.
- [X] T005 [US1] No mesmo arquivo, adicionar o teste "shows title, description and steps in the same card and no separate grid":
  - `phaseSteps(pipeline, 'discovery')` recebe um passo `dev`;
  - `phase-card-discovery` contém o título, a descrição "Requisitos, escopo e critérios de aceite", o select `Agente do passo 1` com valor `dev` e o botão "+ Passo";
  - `screen.queryAllByTestId(/^pipeline-/)` tem tamanho 0;
  - não aparece o texto `/Escolha os agentes de cada etapa/`.

  Remover o helper `gridTitles` e o teste "has one box per phase, Execução pointing to the columns", cuja parte da Execução vai para US3 (T014).
- [X] T006 [US1] Rodar `npm test -- src/components/settings/DeliveryPhasesTab.test.tsx` e confirmar que T004 e T005 falham.

### Implementação

- [X] T007 [US1] Em `frontend/src/components/settings/PhaseCardRow.tsx`:
  - `Card` passa a `flex: 0 0 320px` e ganha `gap: 8px`;
  - `CardRow` ganha `align-items: flex-start` (research R3);
  - `Props` de `PhaseCardRow` e de `CardProps` ganham `stepsByKey: Record<string, StepDraft[]>`, `agents: Agent[]`, `onStepsChange: (phaseKey: string, steps: StepDraft[]) => void` e `onOpenAgents: () => void` (data-model.md);
  - em `FreeCard`, depois da descrição, renderizar `<StepList entries={stepsByKey[phase.key] ?? []} agents={agents} disabled={pending} onChange={(steps) => onStepsChange(phase.key, steps)} onOpenAgents={onOpenAgents} />`;
  - repassar as props em `PhaseCardRow`;
  - importar `StepList` de `./PipelineBox` e os tipos `StepDraft` de `./StepEditor` e `Agent` de `../../types/api`.
- [X] T008 [US1] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx`:
  - passar a `PhaseCardRow` as props `stepsByKey`, `agents={catalog}`, `onStepsChange={(phaseKey, steps) => dispatch({ kind: 'setSteps', phaseKey, steps })}` e `onOpenAgents`;
  - remover o bloco depois do `Panel` (o ternário `catalog.length === 0 ? … : <>…<Grid>…</Grid></>`), junto com o texto "Escolha os agentes de cada etapa…";
  - tirar `Grid`, `LockedPhaseBox` e `PipelineBox` do import (o estado vazio de agentes é tratado em US4, T019).
- [X] T009 [US1] Rodar `npm test -- src/components/settings/DeliveryPhasesTab.test.tsx` e `npm run typecheck`: T004 e T005 devem passar. Testes de US3 e US4 que ainda falham são esperados e resolvidos nas próximas fases.

**Checkpoint**: fases livres configuráveis num único card. MVP demonstrável.

---

## Phase 4: User Story 2 - Reordenar fases na linha horizontal de cards unificados (Priority: P1)

**Goal**: arrastar a fase (pela alça do cabeçalho) e arrastar o passo (pela alça do passo) são gestos independentes (research R2).

**Independent Test**: reordenar uma fase pelo teclado gera só `PUT /phases`, e os passos acompanham o card. Reordenar passos gera só `PUT /pipeline` daquela fase.

### Testes (escrever primeiro)

- [X] T010 [US2] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`, estender "reorders with the keyboard and ignores a drop on the same place":
  - antes de mover, `phaseSteps(pipeline, 'discovery')` recebe um passo `dev`;
  - depois do `PUT /phases`, `updatePipeline` não foi chamado;
  - o card `phase-card-discovery` continua com `Agente do passo 1` = `dev`.

  `layOutCards` passa a usar largura 320 e passo de 330 px.
- [X] T011 [US2] No mesmo arquivo, adicionar o teste "reorders steps inside a card without touching the phase order":
  - `discovery` recebe os passos `dev` e `rev`;
  - fazer mock de `getBoundingClientRect` dos `li` de passo, no mesmo padrão de `layOutCards` mas vertical;
  - arrastar com `fireEvent.pointerDown/pointerMove/pointerUp` na alça `Reordenar Backend Dev`, usando coordenadas (o contexto interno só tem `PointerSensor`, sem teclado);
  - esperar `updatePipeline` com `{ phases: { discovery: [{ agent_id: 'rev', chain_previous: false }, { agent_id: 'dev', chain_previous: false }] } }` e `updatePhases` sem chamadas.

  Se o arrasto por ponteiro for instável no jsdom, testar a mesma garantia de forma unitária num `frontend/src/components/settings/StepList.test.tsx` novo, que renderiza `StepList` dentro de um `DndContext` externo e verifica que só o `onChange` interno é chamado.
- [X] T012 [US2] Rodar os testes e confirmar o resultado: T010 deve falhar só na parte nova; T011 deve falhar ou passar conforme o comportamento atual (se já passar, ele confirma R2).

### Implementação

- [X] T013 [US2] Em `frontend/src/components/settings/PhaseCardRow.tsx`, conferir:
  - `useSortable` da fase usa `setActivatorNodeRef` só na `Handle` do cabeçalho;
  - nenhum listener de arrasto da fase está no `Card` inteiro;
  - o `translate3d` só no eixo x continua no `Card`, levando junto o `StepList`.

  Ajustar o que for preciso para T010 e T011 passarem. Rodar `npm test -- src/components/settings`.

**Checkpoint**: reordenação de fases e de passos independente e coberta por teste.

---

## Phase 5: User Story 3 - Cards das fases fixas (Priority: P2)

**Goal**: "Lista de Tarefas" com cadeado, lápis, descrição e passos editáveis. "Execução" com cadeado, lápis, descrição e o aviso com o botão "Colunas do Kanban" (research R5).

**Independent Test**: ver os dois cards fixos. Tarefas aceita "+ Passo". O botão da Execução navega para `/projects/p1/pipelines/columns`.

### Testes (escrever primeiro)

- [X] T014 [US3] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`, adicionar o teste "fixed cards: Lista de Tarefas takes steps, Execução points to the columns":
  - em `phase-card-task_breakdown`, o botão "+ Passo" está habilitado;
  - `phase-card-execution` tem o texto "Os agentes da Execução são configurados nas colunas do Kanban.", sem botão `/passo/i`;
  - ao clicar em "Colunas do Kanban", `getByTestId('location')` mostra `/projects/p1/pipelines/columns`.

  Manter as asserções de cadeado, lápis e ausência de alça e ⋯ do teste "shows the cards in order…".
- [X] T015 [US3] Rodar os testes e confirmar que T014 falha.

### Implementação

- [X] T016 [US3] Em `frontend/src/components/settings/PhaseCardRow.tsx`:
  - `FixedCard` recebe `stepsByKey`, `agents`, `onStepsChange`, `onOpenAgents` e `onGoToColumns`;
  - depois da descrição, se `phase.key === 'execution'`, renderizar `<Muted>Os agentes da Execução são configurados nas colunas do Kanban.</Muted>` e `<div><Button type="button" $variant="ghost" onClick={onGoToColumns}>Colunas do Kanban</Button></div>`;
  - senão, renderizar `StepList` como em `FreeCard`, com `disabled={false}`;
  - adicionar `onGoToColumns: () => void` em `Props` e repassar.
- [X] T017 [US3] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx`, passar `onGoToColumns` para `PhaseCardRow`. Em `frontend/src/components/settings/PipelineBox.tsx`, remover `LockedPhaseBox` e o import de `Lock`, se ficar sem uso. Rodar `npm test -- src/components/settings` e `npm run typecheck`.

**Checkpoint**: todas as fases, livres e fixas, no formato unificado.

---

## Phase 6: User Story 4 - Avisos e textos do painel unificado (Priority: P2)

**Goal**: um único texto explicativo no cabeçalho. O aviso de catálogo vazio fica no topo do painel, e os cards continuam visíveis com o "+ Passo" desabilitado. O travamento por entrega ativa não bloqueia texto nem passos (research R4, R6).

**Independent Test**: abrir a aba em três situações (normal, sem agentes e com entrega ativa) e conferir texto, avisos e estado dos controles.

### Testes (escrever primeiro)

- [X] T018 [US4] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`:
  - **"keeps the header text…"**: esperar `/Adicione, renomeie, reordene ou remova fases e escolha os agentes de cada uma\./`, `/Os passos rodam em sequência: um só inicia se o anterior concluir com sucesso\./` e `/Lista de Tarefas e Execução são fixas no fim\./`. Remover as asserções do texto antigo.
  - **"replaces only the grid when there are no agents"**, renomeado para "warns once when there are no agents and keeps the cards": `getAllByText('Nenhum agente cadastrado')` tem tamanho 1; o botão "Cadastrar agente" chama `onOpenAgents`; `cardNames()` tem tamanho 5; todos os botões `/passo/i` dentro da lista estão desabilitados; o aviso fica dentro do mesmo `Panel` que a lista, ou seja, `closest('section, [aria-labelledby="phase-list-title"]')` contém o aviso e a lista.
  - **"locks adding, moving and removing but keeps editing the texts"**: com entrega ativa, os botões "+ Passo" dos cards `discovery` e `task_breakdown` também estão habilitados.
- [X] T019 [US4] Rodar os testes e confirmar que T018 falha.

### Implementação

- [X] T020 [US4] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx`:
  - trocar o `<Muted>` do cabeçalho pelo texto unificado de research R6, mantendo o ícone `<Lock size={11} />` antes de "Lista de Tarefas e Execução são fixas no fim.";
  - quando `catalog.length === 0`, renderizar dentro do `Panel`, depois de `autosave.error` e antes de `PhaseCardRow`, o `EmptyState` existente com "Nenhum agente cadastrado", o texto atual e o botão "Cadastrar agente" (`onOpenAgents`), sem o `Panel` externo;
  - atualizar o comentário do componente, que hoje diz "phase cards and their agents", para refletir os cards unificados.
- [X] T021 [US4] Rodar `npm test -- src/components/settings` e `npm run typecheck`: tudo verde.

**Checkpoint**: todas as user stories funcionando e testadas.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T022 [P] Remover de `frontend/src/components/settings/DeliveryPhasesTab.test.tsx` helpers ou imports sem uso (por exemplo `gridTitles`) e rodar `cd frontend && npm run lint`, se o script existir, e `npm run typecheck`.
- [X] T023 [P] Atualizar `specs/023-phase-cards-autosave/contracts/ui-phases-tab.md` com uma nota no topo: "Estrutura substituída por specs/024-unified-phase-cards/contracts/ui-phases-tab.md".
- [X] T024 Rodar a suíte inteira do frontend (`cd frontend && npm test`) para garantir que nada fora de `settings/` regrediu, por exemplo `DeliveriesView.test.tsx`.
- [ ] T025 Validar manualmente os cenários 1–12 de `specs/024-unified-phase-cards/quickstart.md` com o dev server (preview) e tirar um screenshot da aba unificada.
- [ ] T026 Atualizar o grafo do graphify (`/graphify`) e commitar como "chore: update graphify" antes de abrir o PR (CLAUDE.md do projeto).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Foundational (Phase 2)**: sem dependências; bloqueia US1.
- **US1 (Phase 3)**: depende de T002 (`StepList`).
- **US2 (Phase 4)**: depende de US1 (os passos precisam estar dentro do card).
- **US3 (Phase 5)**: depende de US1 (props de passos em `PhaseCardRow`); independente de US2.
- **US4 (Phase 6)**: depende de US1 (remoção da grade); independente de US2 e US3.
- **Polish (Phase 7)**: depende de todas.

### Within Each User Story

- Testes primeiro, falhando. Depois a implementação. Depois a rodada de testes verde.
- `PhaseCardRow.tsx` antes de `DeliveryPhasesTab.tsx` quando ambos mudam.

### Parallel Opportunities

- Quase todas as tarefas mexem em `DeliveryPhasesTab.test.tsx`, `PhaseCardRow.tsx` ou `DeliveryPhasesTab.tsx`, então há pouco paralelismo real.
- T022 e T023 são [P] entre si.
- Depois de US1, US3 e US4 podem ser feitas por pessoas diferentes se coordenarem as edições no arquivo de testes (blocos `describe` distintos).

---

## Parallel Example: Polish

```bash
Task: "T022 Limpar helpers/imports sem uso em DeliveryPhasesTab.test.tsx"
Task: "T023 Nota de substituição em specs/023-phase-cards-autosave/contracts/ui-phases-tab.md"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 2: extrair `StepList`, com as colunas verdes.
2. Phase 3: card unificado para as fases livres, sem a grade.
3. **Parar e validar**: cenários 1, 3, 4 e 7 do quickstart.

### Incremental Delivery

1. Foundational + US1: MVP (o pedido central do usuário).
2. US2: garantia de reordenação independente.
3. US3: fixas no formato unificado.
4. US4: textos e avisos finais.
5. Polish: suíte completa, validação manual e graphify.
