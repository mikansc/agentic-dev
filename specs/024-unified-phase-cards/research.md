# Research: Cards unificados de fase e passos

As decisões de produto foram fechadas no grilling de 2026-10-29: linha horizontal, modal, cabeçalho igual ao atual, "Adicionar fase" no topo, Execução com aviso, aviso único sem agentes, texto unificado, passos editáveis com entrega ativa e cards dentro do painel. Este documento cobre as decisões técnicas que dependem delas.

## R1. Onde fica a lógica de passos

- **Decision**:
  - Extrair de `PipelineBox` um componente `StepList` com:
    - `DndContext` vertical;
    - `SortableContext`;
    - os `StepEditor`;
    - o vazio "Nenhum passo — a etapa não dispara execução.";
    - o botão "+ Passo";
    - a normalização do primeiro passo (`chain_previous=false`).
  - `PipelineBox` passa a ser `Panel` + cabeçalho (`title`, `extra`) + `StepList`.
  - O card de fase usa o `StepList` diretamente.
- **Rationale**: a aba "Colunas do Kanban" continua igual, e a lógica de passos fica num só lugar.
- **Alternatives considered**:
  - Renderizar `PipelineBox` dentro do card: seria `Panel` dentro de card, com título duplicado e borda dupla.
  - Copiar a lógica para o card: duplicaria normalização e reordenação.

## R2. DnD aninhado: fases × passos

- **Decision**:
  - Manter **dois níveis de `DndContext`**:
    - o externo, em `PhaseCardRow`: horizontal, `PointerSensor` + `KeyboardSensor`;
    - um interno por card, em `StepList`: vertical, `PointerSensor`.
  - O arrasto de fase só começa pela alça do cabeçalho, via `setActivatorNodeRef`, como já é hoje.
  - O arrasto de passo só começa pela alça do `StepEditor`.
- **Rationale**:
  - No dnd-kit, cada `useSortable` se registra no `DndContext` mais próximo. Os listeners ficam só no elemento ativador, e não num ancestral. Por isso, um `pointerdown` na alça do passo não ativa o sortable da fase, e vice-versa.
  - O `KeyboardSensor` externo só reage ao foco na alça da fase.
- **Alternatives considered**:
  - Um único `DndContext` com tipos de item (fase ou passo) e roteamento manual em `onDragEnd`: mais código, mais risco, sem ganho.
- **Verificação**: teste em que reordenar um passo não gera `PUT /phases`, e reordenar uma fase pelo teclado não gera `PUT /pipeline`.

## R3. Layout da linha

- **Decision**:
  - `CardRow` continua `display:flex; flex-wrap:nowrap; overflow-x:auto` e ganha `align-items:flex-start`.
  - O `Card` passa a `flex: 0 0 320px` (hoje 220px).
- **Rationale**:
  - Com 320px cabem o seletor de agente, os ícones e os badges, a mesma largura mínima do grid antigo.
  - Com `flex-start`, cada card tem a altura do próprio conteúdo, como decidido no grilling.

## R4. Catálogo de agentes vazio

- **Decision**:
  - O aviso "Nenhum agente cadastrado" e o botão "Cadastrar agente" vão para o topo do painel, depois dos outros avisos.
  - O `StepList` recebe `agents=[]` e mostra o vazio "Nenhum passo…" com o "+ Passo" desabilitado (`disabled || agents.length === 0`).
- **Rationale**: o código atual faz `agents[0]!.id` ao adicionar um passo e quebraria. O bloqueio também protege as colunas.

## R5. Card da Execução

- **Decision**:
  - `FixedCard` com `phase.key === 'execution'` mostra, no lugar do `StepList`, a mensagem "Os agentes da Execução são configurados nas colunas do Kanban." e um botão ghost "Colunas do Kanban" que chama `onGoToColumns`.
  - O `LockedPhaseBox` é removido.
- **Rationale**: a decisão R8 da feature 023 continua valendo e só muda de lugar.

## R6. Texto e testes

- **Decision**:
  - O texto do cabeçalho passa a ser: "Adicione, renomeie, reordene ou remova fases e escolha os agentes de cada uma. Os passos rodam em sequência: um só inicia se o anterior concluir com sucesso. 🔒 Lista de Tarefas e Execução são fixas no fim." O 🔒 é o ícone `Lock` atual.
  - Os testes que usam `pipeline-<título>` na aba de fases passam a localizar os passos dentro de `phase-card-<key>`.
- **Rationale**: o teste da 023 ("keeps the header text") afirma o texto antigo e precisa ser atualizado junto.
