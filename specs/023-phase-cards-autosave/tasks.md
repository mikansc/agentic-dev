---

description: "Task list for 023-phase-cards-autosave"
---

# Tasks: Refatoração da tela de fases da entrega

**Input**: Design documents from `/specs/023-phase-cards-autosave/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ (rest-api, mcp-tools, ui-phases-tab), quickstart.md, adr-0014-phase-cards-autosave.md

**Tests**: Incluídos. A constituição (Princípio V, Test-First) exige testes, e cada contrato lista seus casos. Escreva os testes de cada bloco antes da implementação e confirme que falham.

**Organization**: Tarefas agrupadas por user story (spec.md). US1, US2 e US3 são P1; US4 é P2; US5 é P3.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: user story da tarefa (US1…US5)

## Path Conventions

- Backend: `backend/app/`, `backend/alembic/versions/`, `backend/tests/`
- MCP: `mcp-server/agentic_mcp/`, `mcp-server/tests/`
- Frontend: `frontend/src/` (tipos de domínio em `frontend/src/types/api.ts`; cliente HTTP e tipos de corpo em `frontend/src/services/api.ts`)

---

## Phase 1: Setup (Governança)

**Purpose**: liberar a mudança de regra do Princípio III antes de mexer no serviço.

- [X] T001 Emendar o Princípio III da constituição via `/speckit-constitution` em `.specify/memory/constitution.md` (1.2.0 → 1.3.0, MINOR): trocar "The phase configuration MUST NOT change while the project has active (non-archived) Deliveries" pela redação de research R10 (com entregas ativas, só é proibido adicionar, remover ou reordenar fases; renomear e editar descrição continuam permitidos, porque as entregas referenciam a chave imutável) e explicitar que as fases de refinamento podem ser reordenadas; atualizar o Sync Impact Report e `Last Amended: 2026-10-29`
- [X] T002 [P] Mudar o status de `specs/023-phase-cards-autosave/adr-0014-phase-cards-autosave.md` de "Proposto" para "Aceito" e referenciar a constituição v1.3.0

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: campo `description` de ponta a ponta no backend, base de tipos e regras no frontend, `PipelineSettings` sem fases e o núcleo da fila de autosave. Todas as user stories dependem disso.

**⚠️ CRITICAL**: nenhuma user story começa antes desta fase terminar.

### Testes (escrever primeiro)

- [X] T003 [P] Criar `backend/tests/test_migration_0012_data.py` no padrão de `backend/tests/test_migration_0004_data.py`: depois do upgrade para `0012`, as chaves padrão (`discovery`, `technical_studies`, `technical_decisions`, `task_breakdown`, `execution`) com `description IS NULL` recebem os textos de research R4, fases não padrão (`p_<hex8>`) continuam `NULL`, e o downgrade remove a coluna
- [X] T004 [P] Atualizar `backend/tests/test_migrations.py` para esperar a head `0012`
- [X] T005 [P] Adicionar casos de `description` em `backend/tests/test_delivery_phases.py` (contracts/rest-api.md): `GET` traz `description` em todas as fases (padrões semeados com os textos de R4; fase nova sem descrição → `null`); `PUT` com descrição > 80 → 422; `"  "` → `null`; omitida numa fase existente → preservada; `null` explícito → limpa; omitida numa fase nova → `null`

### Backend

- [X] T006 Em `backend/app/models/enums.py`, adicionar `PHASE_DESCRIPTION_MAX = 80` e transformar `DEFAULT_PHASES` em `tuple[tuple[str, str, str], ...]` `(key, name, description)` com os textos de research R4; exportar `PHASE_DESCRIPTION_MAX` em `backend/app/models/__init__.py`
- [X] T007 [P] Ajustar o desempacotamento de `DEFAULT_PHASES` em `backend/tests/test_migration_0004_data.py` (linha 42: `for i, (key, name, _description) in enumerate(DEFAULT_PHASES)`), já que a tupla passa a ter 3 itens (depende de T006)
- [X] T008 Adicionar `description: Mapped[str | None] = mapped_column(String(PHASE_DESCRIPTION_MAX), nullable=True)` em `backend/app/models/delivery_phase.py` (depende de T006)
- [X] T009 Criar `backend/alembic/versions/0012_phase_description.py` (`down_revision = "0011..."` conforme a head atual): `upgrade` faz `add_column('delivery_phases', sa.Column('description', sa.String(80), nullable=True))` e um `UPDATE delivery_phases SET description = :d WHERE key = :k AND description IS NULL` por chave padrão, com os textos **literais** na migração (cópia congelada, como em `0004_editable_delivery_phases.py`); `downgrade` faz `drop_column`
- [X] T010 Em `backend/app/schemas/phases.py`, adicionar `description: str | None` a `PhaseRead` (sempre presente) e a `PhaseWrite` (opcional, `strip_whitespace`, `max_length=PHASE_DESCRIPTION_MAX`, `""` → `None` via validator), mantendo `extra="forbid"`
- [X] T011 Em `backend/app/services/delivery_phases.py`: `seed_defaults` grava `description` a partir dos triples de `DEFAULT_PHASES`; a leitura (`PhaseRead`) inclui `description`; em `replace_phases`, a fase existente cuja `PhaseWrite` não tem `description` em `model_fields_set` mantém a descrição atual, `null` explícito limpa e fase nova sem o campo fica `None` (depende de T008, T010)

### Frontend: base

- [X] T012 [P] Adicionar `description: string | null` a `ProjectPhase` em `frontend/src/types/api.ts` e `description?: string | null` aos itens de `PhaseConfigUpdate.phases` em `frontend/src/services/api.ts`; corrigir fixtures/mocks de `ProjectPhase` que o `npm run typecheck` apontar
- [X] T013 [P] Criar `frontend/src/components/settings/phaseRules.ts` com `MAX_PHASES = 12`, `MAX_PHASE_NAME = 60`, `MAX_PHASE_DESCRIPTION = 80`, `lockedMessage(activeDeliveries)` (movido de `PhaseListEditor.tsx`, mesmo texto), `normalizeDescription` (trim; vazio → `null`) e `validatePhaseForm({ name, description, otherNames })` com as mensagens "Informe um título.", "Use no máximo 60 caracteres.", "Já existe uma fase com esse nome." (casefold + trim) e erro de descrição > 80
- [X] T014 Extrair de `frontend/src/components/settings/PipelineSettings.tsx` o bloco de passos de uma fase/coluna para `frontend/src/components/settings/PipelineBox.tsx` (props: `title`, `steps`, `agents`, `onChange(steps)`, `disabled?`), reaproveitando `StepEditor.tsx`; no mesmo arquivo, criar `LockedPhaseBox` (props `onGoToColumns`) com o texto "Os agentes da Execução são configurados nas colunas do Kanban." e o link/botão "Colunas do Kanban"
- [X] T015 Em `frontend/src/components/settings/PipelineSettings.tsx` (depende de T014): rascunho só de `columns` + `discover`; `save` envia `{ columns, discover }` **sem `phases`**; a barra com "Salvar pipeline" só é renderizada quando `tab !== 'phases'`; remover a renderização da grade de fases (passa para `DeliveryPhasesTab`); usar `PipelineBox` nas colunas
- [X] T016 Ajustar `frontend/src/components/settings/PipelineSettings.test.tsx` (depende de T015): "Salvar pipeline" ausente na aba de fases; na aba Colunas, o corpo de `PUT /pipeline` não contém `phases`; Discover continua salvando como antes

### Frontend: núcleo do autosave

- [X] T017 [P] Criar `frontend/src/hooks/usePhaseAutosave.test.ts` com os casos do núcleo (data-model "Fila de autosave"): o estado exibido aplica as intenções pendentes imediatamente sobre o confirmado; `addPhase` entra antes de `task_breakdown`; `movePhase` usa índice entre as fases livres; as requisições saem uma por vez, na ordem; o segundo `PUT /phases` usa a `version` devolvida pelo primeiro; `addPhase` reescreve `tempId` → `key` real nas intenções seguintes; `setSteps` vira `PUT /pipeline` com `{ phases: { [key]: steps } }`; o corpo de `PUT /phases` traz `key`, `name` e `description` explícitos em todas as fases
- [X] T018 Criar `frontend/src/hooks/usePhaseAutosave.ts` (research R5, data-model): tipo `PhaseIntent` (`addPhase`, `editPhase`, `movePhase`, `removePhase`, `setSteps`); `applyIntents(confirmedPhases, confirmedPipeline, pending)` → `{ phases, stepsByKey }`; fila serial (um job em voo) que monta cada corpo a partir do **último confirmado** do cache do TanStack Query (`['phases', id]`, `['pipeline', id]`, mesmas chaves de `frontend/src/hooks/useProjectPhases.ts`); no sucesso `setQueryData` com a resposta, remove a intenção e, após `PUT /phases`, invalida `pipeline` e `agents`; `tempId` → `key` pela diferença de chaves; `Map` local de uids estáveis dos passos; expõe `{ phases, stepsByKey, pendingKeys, dispatch, status, error, notice }` (tratamento de erro detalhado fica em US3) (depende de T012)

**Checkpoint**: backend com `description` e testes verdes; `PipelineSettings` sem fases; hook de autosave com o caminho feliz testado.

---

## Phase 3: User Story 1 - Gerenciar fases como cards com salvamento automático (Priority: P1) 🎯 MVP

**Goal**: linha horizontal de cards com adicionar, editar (lápis + modal), reordenar (arrastar/teclado) e remover fases livres, cada ação salva automaticamente.

**Independent Test**: num projeto sem entregas ativas, adicionar uma fase com descrição, renomeá-la, arrastá-la para a 1ª posição e remover outra; recarregar e ver tudo persistido sem botão de salvar.

### Tests for User Story 1

- [X] T019 [P] [US1] Em `backend/tests/test_delivery_phases.py`: reordenar fases livres sem entregas ativas → 200, `position` atualizado e os passos de pipeline continuam ligados às mesmas chaves; fase livre depois de `task_breakdown` → 422 (inalterado)
- [X] T020 [P] [US1] Criar `frontend/src/components/settings/PhaseFormModal.test.tsx`: título vazio, só espaços, > 60 e duplicado (casefold, contra as outras fases) bloqueiam "Adicionar"/"Salvar" com a mensagem no campo e `aria-invalid`; contador `n/80` sempre visível e em erro acima de 80; cancelar/fechar não chama `onSubmit`; edição sem mudança real (após trim) fecha sem chamar `onSubmit`
- [X] T021 [P] [US1] Criar `frontend/src/components/settings/DeliveryPhasesTab.test.tsx` com os casos de US1: título e texto explicativo; ausência de "Descartar", "Salvar fases" e "Salvar pipeline"; "Adicionar fase" → modal → `PUT /phases` com a nova fase antes de `task_breakdown`; lápis → editar → `PUT /phases` com o novo nome/descrição; reordenar pelo teclado (foco na alça "Reordenar <nome>", espaço, →, espaço) → `PUT /phases` com a nova ordem; soltar na mesma posição não gera requisição; cards de Lista de Tarefas/Execução com cadeado, lápis, sem alça e sem ⋯, no fim; ⋯ → "Remover" → diálogo com a contagem de agentes e "A fase é removida ao confirmar." → `PUT /phases` sem a fase; com 12 fases "Adicionar fase" desabilitado

### Implementation for User Story 1

- [X] T022 [US1] Remover de `_validate` em `backend/app/services/delivery_phases.py` a regra "Existing phases cannot be reordered", mantendo V1–V6 do data-model (`task_breakdown`, `execution` no fim; chaves conhecidas e únicas; nomes únicos casefold; 2..12 fases)
- [X] T023 [P] [US1] Criar `frontend/src/components/settings/PhaseFormModal.tsx` sobre `frontend/src/components/layout/Modal.tsx`: modos `add` ("Adicionar fase" / botão "Adicionar") e `edit` ("Editar fase" / botão "Salvar", campos pré-preenchidos); campos "Título" (`maxLength` 60) e "Descrição" (`textarea` com contador `n/80`); validação via `validatePhaseForm` de `phaseRules.ts`; `onSubmit({ name, description })` com valores normalizados
- [X] T024 [US1] Criar `frontend/src/components/settings/PhaseCardRow.tsx`: container `flex-wrap: nowrap; overflow-x: auto` com `aria-label="Fases da entrega"`; `DndContext` com `PointerSensor` + `KeyboardSensor` (`sortableKeyboardCoordinates`) e anúncios em pt-BR (`accessibility.announcements`); `SortableContext` com `horizontalListSortingStrategy` contendo **só** as fases livres e aplicando só `transform.x` no `style`; cards fixos renderizados depois, fora do contexto (FR-010); card `flex: 0 0 220px` com título em ellipsis, descrição em até 2 linhas, alça `GripVertical` (`setActivatorNodeRef`, `aria-label="Reordenar <nome>"`), lápis `aria-label="Editar <nome>"`, menu ⋯ (`aria-haspopup="menu"`, `aria-label="Mais ações de <nome>"`) com "Remover", cadeado `aria-label="Fase fixa"` nas fixas; `onDragEnd` ignora `over == null` ou `active.id === over.id`; mover o `RemoveDialog` de `PhaseListEditor.tsx` para este arquivo, trocando "A remoção só vale ao salvar." por "A fase é removida ao confirmar."; props `disabledStructure` (usado em US4) e `pendingKeys`
- [X] T025 [US1] Criar `frontend/src/components/settings/DeliveryPhasesTab.tsx` (depende de T018, T023, T024): cabeçalho com "Fases da entrega", o texto "Adicione, renomeie ou remova fases de refinamento. Lista de Tarefas e Execução são fixas no fim: podem ser renomeadas, mas não removidas." e o botão "Adicionar fase" (desabilitado com `MAX_PHASES` atingido, com indicação do limite, ou sem permissão de edição via `usePermissions`); `PhaseCardRow` alimentado por `usePhaseAutosave(projectId).phases`; modais de adicionar/editar e remover despachando `addPhase` / `editPhase` / `movePhase` / `removePhase`
- [X] T026 [US1] Em `frontend/src/pages/PipelinesPage.tsx`, renderizar `DeliveryPhasesTab` na aba `phases` e `PipelineSettings` nas abas Colunas do Kanban e Discover
- [X] T027 [US1] Remover `frontend/src/components/settings/PhaseListEditor.tsx` e `frontend/src/components/settings/PhaseListEditor.test.tsx`, garantindo que nenhuma importação restante aponte para eles (`lockedMessage`/`MAX_PHASES` já em `phaseRules.ts`, `RemoveDialog` em `PhaseCardRow.tsx`)

**Checkpoint**: US1 funcional e testável sozinha (cards, modal, dnd, remover, autosave das fases).

---

## Phase 4: User Story 2 - Configurar agentes da fase com salvamento automático (Priority: P1)

**Goal**: grade de agentes abaixo dos cards, na ordem deles, com autosave de cada alteração de passo e box bloqueado na Execução.

**Independent Test**: adicionar um passo, empilhar um agente, reordenar, encadear e remover um passo; recarregar e ver tudo persistido.

### Tests for User Story 2

- [X] T028 [P] [US2] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`: a grade tem um bloco por fase na ordem dos cards e acompanha uma reordenação; "+ Passo", troca de agente, reordenar passos e encadear geram `PUT /pipeline` só com `{ phases: { [key]: steps } }`; remover passo gera `PUT /pipeline` imediato sem diálogo; Lista de Tarefas aceita agentes; Execução mostra "Os agentes da Execução são configurados nas colunas do Kanban." e o link leva à aba Colunas; o bloco de uma fase recém-adicionada fica desabilitado até a resposta trazer a chave; catálogo vazio substitui só a grade por "Nenhum agente cadastrado" e mantém os cards

### Implementation for User Story 2

- [X] T029 [US2] Em `frontend/src/components/settings/PipelineBox.tsx` / `frontend/src/components/settings/StepEditor.tsx`: garantir que cada alteração de passo (adicionar, trocar agente, empilhar, reordenar, encadear, remover) chama `onChange(steps)` uma vez, que remover não abre confirmação e que `disabled` desliga todos os controles; manter o aviso de agente inexistente
- [X] T030 [US2] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx`, renderizar a grade (`auto-fill minmax(320px, 1fr)`) iterando as fases exibidas pelo hook (inclusive `execution`): `PipelineBox` com `stepsByKey[key]` e `onChange` → `dispatch({ kind: 'setSteps', phaseKey, steps })`, desabilitado para chaves em `pendingKeys` (tempId); `LockedPhaseBox` para `execution`, com `onGoToColumns` trocando a aba da `PipelinesPage` (callback/param de aba); estado vazio do catálogo só na grade (depende de T025, T029)

**Checkpoint**: US1 + US2 juntas eliminam os dois modelos de salvamento da aba.

---

## Phase 5: User Story 3 - Feedback de salvamento, erro e conflito (Priority: P1)

**Goal**: indicador "Salvando…/Salvo", rollback só da ação que falhou, recarga com aviso em `phases_changed`.

**Independent Test**: uma ação com o serviço fora → mudança desfeita com mensagem; alterar as fases em outra aba e agir na primeira → recarga com aviso.

### Tests for User Story 3

- [X] T031 [P] [US3] Em `frontend/src/hooks/usePhaseAutosave.test.ts`: `status` `idle` → `saving` → `saved`; erro genérico (rede, 422, 500) remove só a intenção que falhou, preenche `error` e os jobs seguintes continuam; `phases_locked` remove a intenção, atualiza `editable=false`/`active_deliveries` no cache e invalida `phases`; `phases_changed` descarta todas as pendentes, invalida `phases` e `pipeline` e preenche `notice` com "As fases foram alteradas em outro lugar. A configuração atual foi recarregada."; um refetch (ex.: `PHASES_UPDATED`) durante a fila só troca o confirmado e não pisca o estado exibido
- [X] T032 [P] [US3] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`: "Salvando…" e depois "Salvo" em `aria-live="polite"`; 500 num `PUT` → a tela volta ao estado anterior e mostra o erro em `role="alert"`; 409 `phases_changed` → refetch e aviso; duas ações rápidas → requisições em sequência, a segunda com a `version` da primeira

### Implementation for User Story 3

- [X] T033 [US3] Implementar em `frontend/src/hooks/usePhaseAutosave.ts` o tratamento de erro de research R5: `status`, `error` (mensagem via o helper de erro da API já usado em `PhaseListEditor`/`PipelineSettings`), rollback por remoção da intenção, `phases_locked` (cache + invalidação), `phases_changed` (descarta pendentes, invalida, `notice`); limpar `error`/`notice` na próxima ação bem-sucedida
- [X] T034 [US3] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx`, adicionar `SaveIndicator` (`aria-live="polite"`: "" | "Salvando…" | "Salvo") no cabeçalho, `ErrorText role="alert"` com o último erro e o notice de conflito acima da linha de cards (depende de T033)

**Checkpoint**: as três histórias P1 completas; o autosave é confiável.

---

## Phase 6: User Story 4 - Editar fases com entregas ativas (Priority: P2)

**Goal**: com entregas ativas, só adicionar/mover/remover ficam bloqueados; título e descrição continuam editáveis (tela, API e MCP).

**Independent Test**: com uma entrega ativa, adicionar/mover/remover desabilitados com o aviso; renomear e descrever pelo lápis salva e a entrega continua na mesma fase.

### Tests for User Story 4

- [X] T035 [P] [US4] Em `backend/tests/test_delivery_phases.py`, com entrega ativa: renomear e descrever (inclusive `task_breakdown`/`execution`) → 200, `version` + 1, ids das linhas preservados, a entrega continua na mesma `phase` e `PHASES_UPDATED` é emitido; adicionar, remover ou reordenar → 409 `phases_locked` com `active_deliveries`; com `version` velha, mudança estrutural → `phases_locked` (mantém `test_lock_is_reported_before_a_stale_version`) e mudança textual → `phases_changed`
- [X] T036 [P] [US4] Em `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`, com `editable=false`: aviso `lockedMessage` com a contagem; "Adicionar fase", alças (`aria-disabled`) e ⋯ desabilitados; lápis habilitado e editar gera `PUT /phases` com a mesma sequência de chaves

### Implementation for User Story 4

- [X] T037 [US4] Em `backend/app/services/delivery_phases.py::replace_phases`: depois de `lock_project`, calcular `structural = [p.key for p in recebidas] != [p.key for p in atuais]` (fase sem `key` conta como diferente); levantar `PhasesLockedError` só se `structural` e houver entregas ativas; depois checar `version` (`phases_changed`) e `_validate`; para mudança textual, fazer `UPDATE` in-place de `name`/`description` nas linhas existentes (sem apagar/recriar, sem tocar `position`), incrementar `phases_version`, gravar auditoria e emitir `PHASES_UPDATED` como no caminho estrutural
- [X] T038 [US4] Em `frontend/src/components/settings/DeliveryPhasesTab.tsx` e `frontend/src/components/settings/PhaseCardRow.tsx`: quando `!editable`, mostrar o notice `lockedMessage(active_deliveries)`, desabilitar "Adicionar fase", passar `disabledStructure` (`useSortable({ disabled: true })`, alça `aria-disabled`, ⋯ desabilitado) e manter o lápis habilitado

**Checkpoint**: a regra estrutural × textual vale para tela e API.

---

## Phase 7: User Story 5 - Descrição da fase via API e MCP (Priority: P3)

**Goal**: `get_phases`/`update_phases` do MCP leem e gravam `description` com a mesma validação, sem que clientes antigos apaguem descrições.

**Independent Test**: `get_phases` traz `description`; `update_phases` com e sem descrição funciona; 81 caracteres → `validacao`.

### Tests for User Story 5

- [X] T039 [P] [US5] Em `mcp-server/tests/contract/test_tools.py`: o schema de `update_phases` expõe `description` opcional e nullable em `Phase`; o corpo enviado à API omite `description` quando não informada e envia `null` quando explícito; a descrição da ferramenta menciona reordenação e a regra com entregas ativas
- [X] T040 [P] [US5] Em `mcp-server/tests/integration/test_flows.py`: `get_phases` devolve `description`; renomear e descrever com entrega ativa → sucesso; reordenar com entrega ativa → `conflito/phases_locked`; descrição com 81 caracteres → `validacao`

### Implementation for User Story 5

- [X] T041 [US5] Em `mcp-server/agentic_mcp/tools/config.py`: adicionar `description: str | None` a `Phase` com a descrição "Descrição curta (até 80 caracteres). Omitida numa fase existente, mantém a atual; null limpa."; trocar `model_dump(exclude_none=True)` por `model_dump(exclude_unset=True)` em `update_phases`; atualizar a descrição da ferramenta com a redação de contracts/mcp-tools.md

**Checkpoint**: paridade tela/API/MCP.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T042 [P] Confirmar FR-029: `description` não é usada em `PhaseStepper`, `DeliveriesView`, relatórios nem no payload de auditoria de arquivamento (`grep -rn "description" frontend/src/components` filtrando o uso de fases) e `PhasePipelineRead` não ganha o campo
- [X] T043 [P] Rodar `cd backend && uv run pytest && uv run mypy app` e corrigir falhas
- [X] T044 [P] Rodar `cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests` e corrigir falhas
- [X] T045 [P] Rodar `cd frontend && npm test && npm run typecheck` (e o lint do projeto, se configurado) e corrigir falhas
- [ ] T046 Executar os 13 cenários manuais e as checagens de API/MCP de `specs/023-phase-cards-autosave/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências. T001 precede qualquer mudança de serviço (T037 em especial).
- **Foundational (Phase 2)**: depende do Setup; bloqueia todas as histórias.
  - Backend: T006 → T007, T008 → T011; T009 e T010 em paralelo após T006; testes T003–T005 antes.
  - Frontend: T012, T013 em paralelo; T014 → T015 → T016; T017 → T018 (T018 depende de T012).
- **US1 (Phase 3)**: depende da Foundational.
- **US2 (Phase 4)**: depende de US1 (T025, a tela onde a grade é montada).
- **US3 (Phase 5)**: depende da Foundational (hook); T034 depende de T025.
- **US4 (Phase 6)**: backend (T035, T037) depende só da Foundational e pode correr em paralelo a US1–US3; frontend (T036, T038) depende de T024/T025.
- **US5 (Phase 7)**: depende só da Foundational (campo na API); T040 também de T037 para o caso com entrega ativa.
- **Polish (Phase 8)**: depois de todas as histórias.

### User Story Dependencies

- **US1 (P1)**: após Foundational. Sem dependência de outras histórias.
- **US2 (P1)**: após US1 (compartilha `DeliveryPhasesTab.tsx`).
- **US3 (P1)**: após Foundational; a parte de UI após US1.
- **US4 (P2)**: backend independente; UI após US1.
- **US5 (P3)**: independente da UI; integração depende de T037 (US4).

### Within Each User Story

- Testes primeiro, falhando.
- Backend: enums → modelo → migração/schemas → serviço.
- Frontend: regras/tipos → hook → componentes → página.
- Tarefas no mesmo arquivo (`DeliveryPhasesTab.tsx`, `test_delivery_phases.py`, `usePhaseAutosave.ts`) são sequenciais entre si.

### Parallel Opportunities

- T002 junto com T001.
- T003, T004, T005, T012, T013, T017 em paralelo no início da Foundational.
- Backend (T006–T011) e frontend (T012–T018) da Foundational em paralelo.
- Em US1: T019, T020, T021 em paralelo; T022 (backend) e T023 (modal) em paralelo.
- US4 backend (T035, T037) e US5 (T039–T041) em paralelo com o trabalho de frontend de US1–US3.
- T042–T045 em paralelo.

---

## Parallel Example: User Story 1

```bash
# Testes de US1 juntos:
Task: "T019 reordenação de fases livres em backend/tests/test_delivery_phases.py"
Task: "T020 regras do modal em frontend/src/components/settings/PhaseFormModal.test.tsx"
Task: "T021 casos de US1 em frontend/src/components/settings/DeliveryPhasesTab.test.tsx"

# Implementação independente:
Task: "T022 remover a regra de ordem em backend/app/services/delivery_phases.py"
Task: "T023 PhaseFormModal em frontend/src/components/settings/PhaseFormModal.tsx"
```

## Parallel Example: backend × frontend

```bash
# Depois da Foundational:
Task: "T035 + T037 bloqueio estrutural × textual (backend)"
Task: "T039 + T040 + T041 MCP description"
Task: "T023 → T024 → T025 UI de US1"
```

---

## Implementation Strategy

### MVP First

1. Phase 1 (constituição + ADR) e Phase 2 (Foundational).
2. Phase 3 (US1): cards com autosave das fases.
3. **Parar e validar** US1 (cenários 1–5, 8, 9 do quickstart).
4. Como US1 sozinha ainda deixaria a grade de agentes sem tela (o `PipelineSettings` não renderiza mais fases), **US2 e US3 completam o MVP entregável**: as três P1 juntas.

### Incremental Delivery

1. Setup + Foundational → backend com `description`, `PipelineSettings` sem sobrescrever passos (já corrige o bug do "Salvar pipeline").
2. US1 → cards e autosave de fases.
3. US2 → grade com autosave.
4. US3 → indicador, rollback e conflito. **Entregável.**
5. US4 → edição de texto com entregas ativas.
6. US5 → MCP.
7. Polish → suítes completas e quickstart.

---

## Notes

- [P] = arquivos diferentes, sem dependência pendente.
- Os textos de UI ficam em pt-BR exatamente como em contracts/ui-phases-tab.md.
- Não adicionar dependências: `@dnd-kit/core`, `@dnd-kit/sortable` e `@dnd-kit/utilities` já estão instalados.
- Commit após cada tarefa ou grupo lógico.
