---

description: "Lista de tarefas da feature 014: Cards Avulsos no Kanban"
---

# Tasks: Cards Avulsos no Kanban

**Input**: documentos de design em `/specs/014-standalone-cards/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R14), data-model.md, contracts/cards-api.md, contracts/mcp-tools.md, contracts/ui-cards.md, quickstart.md, adr-0010-standalone-cards.md

**Tests**: INCLUÍDOS. A spec exige testes automatizados (FR-022), e a constituição (V) exige pytest para rotas REST e mensagens WebSocket. Escreva ou ajuste cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário da spec, em ordem de prioridade (P1: US1; P2: US2, US3; P3: US4).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence
- Caminhos relativos à raiz do repositório

### Convenções

- Textos de interface e descrições de tools MCP em português; código, identificadores, comentários e nomes de teste em inglês, como no resto do repositório.
- Backend: erros via `app/services/errors.py` (`ConflictError`, `NotFoundError`, `DeliveryArchivedError`); um novo código de conflito, `card_not_editable`, segue o padrão dos códigos existentes (ex.: `job_running`).
- Testes de backend: reaproveitar `client`, `make_project`, `issue`/`bearer` de `backend/tests/conftest.py` e os helpers `_create`, `_archive`, `_add_card`, `_set_card` de `backend/tests/test_delivery_archive.py`. Se forem usados em mais de um arquivo, mova-os para `conftest.py`.
- Frontend: styled-components (sem Tailwind), ícones de `lucide-react`, componentes base de `frontend/src/styles/ui` e `components/layout/Modal`.
- "Card editável" (FR-005) = `!is_archived && column == backlog && status ∉ {running, queued}` e, se vinculado, Entrega ativa.

---

## Phase 1: Setup (governança)

**Purpose**: alinhar a constituição antes de mudar o esquema (R13, Complexity Tracking do plano)

- [X] T001 Emendar `.specify/memory/constitution.md` de 1.1.0 para 1.2.0 (MINOR) com `/speckit-constitution`:
  - Princípio II: a frase sobre Production passa a ser "remain queryable and linked to their parent `Delivery` when they have one". Acrescentar "Cards MAY be created directly on the board without a Delivery (standalone cards); they follow the same column pipelines."
  - Princípio III: deixar explícito que Task Breakdown gera cards, mas não é a única origem de cards.
  - Atualizar o Sync Impact Report (fonte: `specs/014-standalone-cards`, ADR-0010) e a data `Last Amended`.
- [X] T002 Mudar o status de `specs/014-standalone-cards/adr-0010-standalone-cards.md` de "Proposed" para "Accepted" e citar a versão 1.2.0 da constituição na seção Decisão, item 7.

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: card com `delivery_id` opcional de ponta a ponta (banco, modelo, leitura, orquestrador, protocolo, tipos do frontend). Bloqueia todas as histórias.

**⚠️ CRITICAL**: nenhuma história começa antes desta fase.

### Tests (Foundational) ⚠️

- [X] T003 [P] Em `backend/tests/test_migrations.py`, adicionar `test_0008_makes_card_delivery_optional`. Com a migração até `0007`, inserir um card vinculado; aplicar `0008`; verificar que `task_cards.delivery_id` é nullable, que o card existente mantém o `delivery_id` e que um insert com `delivery_id NULL` é aceito. Siga o estilo de `test_0005_*` e `test_0006_*`. Confirmar que `test_migration_matches_models` continua passando.
- [X] T004 [P] Em `backend/tests/test_websocket_protocol.py`, adicionar um teste em que um card com `delivery_id = None`, gravado direto no banco via `run_db`, é movido para uma coluna com pipeline e gera um `JOB_DISPATCH` com `"delivery_id": null` para o runner falso. Adicionar outro em que um card avulso `QUEUED` é despachado quando o runner conecta (`on_runner_online`).
- [X] T005 [P] Em `frontend/src/hooks/useWebSocket.test.ts`, adicionar um caso em que `CARD_UPDATED` com `delivery_id: null` faz upsert só nas queries `['board', projectId, 'all']`, sem criar entradas `deliveryCards`/`delivery`, e outro em que um card avulso não aparece numa query de Board filtrada por Entrega.

### Implementation (Foundational)

- [X] T006 Criar `backend/alembic/versions/0008_standalone_cards.py` (revision `"0008"`, down_revision `"0007"`), com docstring citando ADR-0010:
  - `upgrade`: `with op.batch_alter_table("task_cards") as batch: batch.alter_column("delivery_id", existing_type=sa.Uuid(), nullable=True)`.
  - `downgrade`: apagar `agent_run_logs` e `agent_runs` dos cards com `delivery_id IS NULL`, depois esses cards, e voltar a `nullable=False`. A docstring avisa que o downgrade perde cards avulsos.
- [X] T007 Em `backend/app/models/task_card.py`, mudar `delivery_id` para `Mapped[uuid.UUID | None]` (mesma FK, `ondelete="CASCADE"`, `index=True`, `default=None`) e `delivery` para `Mapped["Delivery | None"]`. Conferir em `backend/app/models/delivery.py` que `Delivery.cards` continua com `back_populates="delivery"`.
- [X] T008 [P] Em `backend/app/schemas/task_card.py`, mudar `TaskCardRead.delivery_id` para `uuid.UUID | None`.
- [X] T009 [P] Em `backend/app/schemas/ws_messages.py`, mudar `JobDispatch.delivery_id` para `uuid.UUID | None = None` (R7).
- [X] T010 Criar `backend/app/services/cards.py` com a docstring do módulo (regras de card compartilhadas por API e MCP, R3) e:
  - `active_card_filter()`: retorna `or_(TaskCard.delivery_id.is_(None), Delivery.archived_at.is_(None))`, para uso com `outerjoin(Delivery, Delivery.id == TaskCard.delivery_id)`.
  - `async ensure_card_active(session, card)`: se `card.delivery_id` existir, carrega a `Delivery` e chama `ensure_active` de `app/services/delivery_archive.py`.
- [X] T011 Em `backend/app/services/orchestrator.py`:
  - `_next_position(session, project_id, column)` passa a calcular o máximo entre os cards não arquivados do projeto (R2), e as chamadas em `move_card` são atualizadas.
  - `on_runner_online` troca o `join(Delivery…)` + `Delivery.archived_at.is_(None)` por `outerjoin` + `active_card_filter()` (R11).
- [X] T012 Em `backend/app/services/deliveries.py`, onde a Lista de Tarefas gera os cards (cerca da linha 103), calcular `position` com o novo `_next_position(session, delivery.project_id, KanbanColumn.BACKLOG)`, incrementando por card para manter a ordem das tarefas.
- [X] T013 Em `backend/app/api/v1/cards.py`:
  - `get_board` passa a usar `outerjoin` + `active_card_filter()`, e a docstring passa a dizer "cards avulsos ou de Entregas ativas".
  - Trocar `_get_card_of_active_delivery` por `get_card` + `cards_service.ensure_card_active` nas rotas `move`, `retry`, `cancel` e `archive`; remover o helper antigo.
  - Em `create_card` (rota de Entrega), passar `delivery.project_id` ao novo `_next_position`.
- [X] T014 [P] Em `frontend/src/types/api.ts`, mudar `TaskCard.delivery_id` para `string | null`. Corrigir os erros de tipo resultantes, por exemplo `frontend/src/hooks/useWebSocket.ts` e `components/delivery/*`, onde `card.delivery_id` é usado como chave.
- [X] T015 Em `frontend/src/hooks/useWebSocket.ts` (`applyServerEvent`, `CARD_UPDATED`), atualizar `deliveryCards` e `delivery` apenas quando `card.delivery_id` não for nulo. Fazer T005 passar.
- [X] T016 Rodar `cd backend && uv run alembic upgrade head && uv run pytest && uv run mypy app` e `cd frontend && npm run typecheck && npm test`; corrigir as regressões. Os testes existentes de Entrega, relatório e MCP precisam continuar passando (SC-006).

**Checkpoint**: o banco aceita cards sem Entrega; Board, fila e rotas de card os tratam; nada visível mudou para o usuário.

---

## Phase 3: User Story 1 - Criar card avulso pelo Board (Priority: P1) 🎯 MVP

**Goal**: botão "+ Novo card" no Board cria um card avulso no fim do Backlog, que percorre o pipeline normalmente.

**Independent Test**: num projeto sem Entregas, criar um card só com título pelo Board; ele aparece no fim do Backlog sem ícone. Movê-lo para To Do dispara os agentes e atribui uma branch (quickstart, passos 2–4).

### Tests for User Story 1 ⚠️

- [X] T017 [P] [US1] Criar `backend/tests/test_cards.py` com testes de `POST /api/v1/projects/{project_id}/cards`:
  - Sem `delivery_id`: responde `201`, `delivery_id` nulo, `column == "backlog"` e `position` igual ao máximo do Backlog do projeto + 1, incluindo cards de Entregas.
  - Título vazio, só com espaços ou com 301 caracteres, e campos extras: `422`.
  - Projeto inexistente: `404`.
  - Token `read` (`issue(scope="read")`): `403 token_read_only`.
  - O card aparece em `GET /projects/{id}/board`.
  - Com pipeline em To Do, `POST /cards/{id}/move` para `todo` dispara o job (reaproveitar o runner falso de `test_websocket_protocol.py`, se necessário).
  - Arquivar e excluir uma Entrega do projeto não afeta o card avulso (FR-008).
  - `retry`, `cancel` e `archive` aceitam o card avulso.
- [X] T018 [P] [US1] Criar `frontend/src/components/kanban/CardFormDialog.test.tsx` (modo criação, sem campo Entrega nesta história):
  - Salvar fica desabilitado com título vazio ou só com espaços.
  - Salvar chama `api.createProjectCard(projectId, { title, description, delivery_id: null })` com o título sem espaços nas pontas.
  - Erro do servidor aparece em `role="alert"` e mantém os campos preenchidos.
  - No sucesso, `onClose` é chamado.
- [X] T019 [P] [US1] Criar `frontend/src/pages/BoardPage.test.tsx`: o botão "+ Novo card" aparece mesmo com o Board vazio e, ao ser clicado, abre o diálogo "Novo card". Usar os utilitários de `frontend/src/test/utils.tsx`.

### Implementation for User Story 1

- [X] T020 [US1] Em `backend/app/schemas/task_card.py`:
  - `TaskCardCreate` ganha `delivery_id: uuid.UUID | None = None`.
  - Adicionar um `field_validator("title")` que aplica `strip` e recusa string vazia. Ele vale também para a rota de Entrega, que usa o mesmo schema, conforme data-model.
- [X] T021 [US1] Em `backend/app/services/cards.py`, adicionar:
  - `async resolve_delivery(session, project_id, delivery_id) -> Delivery`: lança `NotFoundError("Delivery not found")` se a Entrega não existir ou for de outro projeto; chama `ensure_active`.
  - `async create_card(session, project_id, data: TaskCardCreate) -> TaskCard`: valida o projeto com `project_service.get_project`, resolve a Entrega se houver, cria o card no Backlog na posição `orchestrator._next_position(session, project_id, BACKLOG)`, faz commit e chama `orchestrator.trigger_column`.
- [X] T022 [US1] Em `backend/app/api/v1/cards.py`:
  - Adicionar `POST /projects/{project_id}/cards` (`201`, `TaskCardRead`) chamando `cards_service.create_card`.
  - Reescrever `POST /deliveries/{delivery_id}/cards` para buscar a Entrega e delegar a `create_card(session, delivery.project_id, data.model_copy(update={"delivery_id": delivery_id}))`.
  - Fazer T017 passar.
- [X] T023 [P] [US1] Em `frontend/src/services/api.ts`, adicionar `createProjectCard(projectId, body: CardInput)` (`POST /projects/${projectId}/cards`) e o tipo `CardInput = { title: string; description: string; delivery_id: string | null }` em `frontend/src/types/api.ts`.
- [X] T024 [US1] Criar `frontend/src/components/kanban/CardFormDialog.tsx`:
  - Props: `projectId`, `card?: TaskCard` (reservado para o modo edição na US3) e `onClose`.
  - Usa `Modal` com o título "Novo card", os campos Título (`Input`, `maxLength={300}`, obrigatório) e Descrição (`textarea`), e os botões "Cancelar" e "Salvar".
  - `useMutation` chama `api.createProjectCard`. No sucesso, faz upsert do card em `queryKeys.board(projectId)` e fecha. No erro, mostra `errorMessage(err)` em `ErrorText role="alert"`.
  - Fazer T018 passar.
- [X] T025 [US1] Em `frontend/src/pages/BoardPage.tsx`, adicionar um cabeçalho com o botão "+ Novo card" (ícone `Plus`, `Button` de `styles/ui`) que abre `CardFormDialog`. Fazer T019 passar.

**Checkpoint**: MVP. Cards avulsos são criados no Board e executados pelo pipeline (quickstart, passos 2–4).

---

## Phase 4: User Story 2 - Criar card já vinculado a uma Entrega (Priority: P2)

**Goal**: o formulário oferece "Nenhuma" e as Entregas ativas; o card vinculado mostra ícone com tooltip do nome da Entrega.

**Independent Test**: com uma Entrega ativa E1, criar um card escolhendo E1. O card mostra o ícone, o tooltip mostra "Entrega: E1" e o relatório de E1 lista o card (quickstart, passo 5).

### Tests for User Story 2 ⚠️

- [X] T026 [P] [US2] Em `backend/tests/test_cards.py`, testar `POST /projects/{id}/cards` com `delivery_id`:
  - Entrega ativa, em qualquer fase (criar uma ainda na primeira fase): `201`, vinculado, e o card aparece em `GET /deliveries/{id}/cards` e no relatório da Entrega.
  - Entrega arquivada: `409` com o código de `DeliveryArchivedError`.
  - Entrega de outro projeto ou inexistente: `404`.
- [X] T027 [P] [US2] Em `frontend/src/components/kanban/CardFormDialog.test.tsx`, adicionar casos: o seletor "Entrega" lista "Nenhuma" (selecionada) e as Entregas de `api.listDeliveries` mockado; escolher uma Entrega envia o `delivery_id` dela.
- [X] T028 [P] [US2] Criar `frontend/src/components/kanban/Card.test.tsx`:
  - Card vinculado com `queryKeys.deliveries(projectId)` populado mostra um elemento com `aria-label` e `title` iguais a "Entrega: <título>".
  - Card avulso não mostra o ícone.
  - Card vinculado sem cache de Entregas mostra "Entrega".

### Implementation for User Story 2

- [X] T029 [US2] Em `frontend/src/components/kanban/CardFormDialog.tsx`, adicionar o campo "Entrega" (`select`): opção "Nenhuma" (valor vazio → `null`) seguida das Entregas de `useQuery({ queryKey: queryKeys.deliveries(projectId), queryFn: () => api.listDeliveries(projectId) })`, com o título como rótulo. Enviar o `delivery_id` no `createProjectCard`. Fazer T027 passar.
- [X] T030 [US2] Em `frontend/src/components/kanban/Card.tsx` (`CardContent`):
  - Quando `card.delivery_id` existir, mostrar o ícone `Package` (12px) com `title` e `aria-label` iguais a `Entrega: <título>`. O título vem de `useQueryClient().getQueryData<DeliverySummary[]>(queryKeys.deliveries(card.project_id))`, ou de um `useQuery` com `enabled` e o mesmo `queryFn`. Sem o título, usar "Entrega".
  - Card avulso não mostra nada.
  - Fazer T028 passar.
- [X] T031 [US2] Em `frontend/src/components/terminal/LogViewer.tsx`, na linha de metadados do detalhe, mostrar `Entrega: <título>` quando o card for vinculado, usando o mesmo lookup de T030. Extraia um hook `useDeliveryTitle(projectId, deliveryId)` em `frontend/src/hooks/useDeliveryTitle.ts` se for usado em dois lugares.

**Checkpoint**: US1 e US2 funcionam juntas; cards vinculados e avulsos são distinguíveis no Board.

---

## Phase 5: User Story 3 - Editar, (des)vincular e excluir cards no Backlog (Priority: P2)

**Goal**: no Backlog, sem execução, qualquer card pode ser editado (título, descrição, vínculo) ou excluído definitivamente, com atualização em tempo real.

**Independent Test**: editar um card avulso, vinculando-o a E1 e depois desvinculando; excluí-lo com confirmação; verificar que um card em To Do não oferece as ações (quickstart, passos 6–8).

### Tests for User Story 3 ⚠️

- [X] T032 [P] [US3] Em `backend/tests/test_cards.py`, testar `PATCH /api/v1/cards/{id}`:
  - Alterar título e descrição.
  - Vincular a uma Entrega ativa, trocar de Entrega e desvincular com `{"delivery_id": null}`. O card sai de `GET /deliveries/{antiga}/cards` e do relatório da Entrega antiga, e `column` e `position` não mudam.
  - Desvincular um card gerado pela Lista de Tarefas não o apaga (`delete-orphan`).
  - Corpo `{}`: `422`.
  - `409 card_not_editable` com card fora do Backlog, `status` `running` ou `queued` (`_set_card`) e card arquivado.
  - `409` de Entrega arquivada, tanto para a Entrega atual quanto para a de destino.
  - Entrega de outro projeto: `404`.
  - Token `read`: `403`.
- [X] T033 [P] [US3] Em `backend/tests/test_cards.py`, testar `DELETE /api/v1/cards/{id}`:
  - `204`; o card, seus `agent_runs` (criar com `_add_run`) e seus `agent_run_logs` deixam de existir (`run_db`).
  - Segunda chamada: `404`.
  - Mesmas recusas `409` de T032.
  - Token `read`: `403`.
- [X] T034 [P] [US3] Em `backend/tests/test_websocket_protocol.py`, verificar que um cliente de navegador conectado ao projeto recebe `CARD_UPDATED` após `PATCH` e `{"type": "CARD_DELETED", "card_id": …, "delivery_id": …}` após `DELETE`.
- [X] T035 [P] [US3] Em `frontend/src/hooks/useWebSocket.test.ts`, adicionar:
  - `CARD_UPDATED` de um card que trocou de E1 para E2 (ou para `null`) remove o card de `deliveryCards(E1)` e de `delivery(projectId, E1).cards`.
  - `CARD_DELETED` remove o card de todas as queries `board`, `deliveryCards` e `delivery`, e descarta `cardLogs` e `cardRuns` do card.
- [X] T036 [P] [US3] Em `frontend/src/components/terminal/LogViewer.test.tsx`, adicionar:
  - "Editar" e "Excluir" aparecem para um card `backlog`/`idle` e não aparecem para `todo`, para `backlog` com `running` ou `queued`, nem para card arquivado.
  - "Excluir" abre a confirmação, e confirmar chama `api.deleteCard` e `onClose`.
- [X] T037 [P] [US3] Em `frontend/src/components/kanban/CardFormDialog.test.tsx`, adicionar casos do modo edição:
  - Os campos vêm preenchidos com o card.
  - Salvar envia em `api.updateCard` só os campos alterados.
  - Trocar para "Nenhuma" envia `delivery_id: null`.
  - O erro `card_not_editable` aparece no diálogo.

### Implementation for User Story 3

- [X] T038 [US3] Em `backend/app/schemas/task_card.py`, adicionar `TaskCardUpdate` (`extra="forbid"`) com `title: str | None` (mesmo validador de T020, para quando o título vier informado), `description: str | None` e `delivery_id: uuid.UUID | None`. Adicionar um `model_validator(mode="after")` que recusa `model_fields_set` vazio e recusa `title=None` explícito.
- [X] T039 [P] [US3] Em `backend/app/schemas/ws_messages.py`, adicionar `CardDeletedEvent(_Msg)` com `type: Literal["CARD_DELETED"] = "CARD_DELETED"`, `card_id: uuid.UUID` e `delivery_id: uuid.UUID | None`, na seção Cloud → Browser.
- [X] T040 [US3] Em `backend/app/services/cards.py`, adicionar:
  - `ensure_editable(card)`: lança `ConflictError` com código `card_not_editable` e mensagem específica, como "Only cards in Backlog can be edited", "Card has an agent job running or queued" ou "Archived cards cannot be edited". Reaproveitar `ACTIVE_CARD_STATUSES` de `delivery_archive.py`.
  - `async update_card(session, card, data: TaskCardUpdate)`:
    1. Chama `ensure_card_active` e `ensure_editable`.
    2. Aplica só os campos presentes em `model_fields_set`.
    3. Se `delivery_id` vier, chama `resolve_delivery`, a não ser que seja `None`.
    4. Atribui `card.delivery_id` diretamente, sem mexer em `Delivery.cards`, para não disparar `delete-orphan`.
    5. Faz commit e chama `orchestrator.broadcast_card`.
  - `async delete_card(session, card, user)`:
    1. Chama `ensure_card_active` e `ensure_editable`.
    2. Executa `delete(AgentRun).where(AgentRun.card_id == card.id)` explicitamente.
    3. Faz `session.delete(card)` e commit.
    4. Faz broadcast de `CardDeletedEvent` via `orchestrator.connections.broadcast(project_id, …)`.
    5. Registra `logger.info` com o id do card, o projeto e `user.username` (R6).
- [X] T041 [US3] Em `backend/app/api/v1/cards.py`, adicionar `PATCH /cards/{card_id}` (`TaskCardRead`) e `DELETE /cards/{card_id}` (`204`, recebendo `CurrentUserDep` para o log) que delegam a `cards_service`. Fazer T032–T034 passarem.
- [X] T042 [P] [US3] Em `frontend/src/types/api.ts`, adicionar `{ type: 'CARD_DELETED'; card_id: string; delivery_id: string | null }` a `ServerEvent`. Em `frontend/src/services/api.ts`, adicionar `updateCard(cardId, body: Partial<CardInput>)` (PATCH) e `deleteCard(cardId)` (DELETE).
- [X] T043 [US3] Em `frontend/src/hooks/useWebSocket.ts`:
  - Em `CARD_UPDATED`, remover o card das queries `['deliveryCards']` e `['delivery', projectId]` cujas Entregas sejam diferentes de `card.delivery_id`, e invalidar `deliveryReport` dessas Entregas quando o card estava nelas.
  - Tratar `CARD_DELETED` (R8): remover o card de `board`, `deliveryCards` e `delivery`, e chamar `removeQueries` para `cardLogs(card_id)` e `cardRuns(card_id)`.
  - Fazer T035 passar.
- [X] T044 [US3] Em `frontend/src/components/kanban/CardFormDialog.tsx`, implementar o modo edição quando `card` for informado:
  - Título "Editar card" e campos inicializados com o card.
  - O `delivery_id` atual vem selecionado.
  - Salvar envia em `api.updateCard` só o diff e faz upsert no cache do Board.
  - Fazer T037 passar.
- [X] T045 [P] [US3] Criar `frontend/src/components/kanban/DeleteCardDialog.tsx` sobre o `Modal`:
  - Texto: `Excluir o card "<título>"? Esta ação é definitiva e apaga também as execuções e os logs.`
  - Botões "Cancelar" e "Excluir" (ícone `Trash2`, variante de perigo usada em `components/delivery/DeleteDialog.tsx`).
  - `useMutation(api.deleteCard)`: no sucesso, remove o card das queries `board` e chama `onDeleted`; no erro, mostra `ErrorText role="alert"`.
- [X] T046 [US3] Em `frontend/src/components/terminal/LogViewer.tsx`:
  - Adicionar `canEdit(card)` (contrato ui-cards) e, quando verdadeiro, os botões "Editar" (`Pencil`), que abre `CardFormDialog` com `card`, e "Excluir", que abre `DeleteCardDialog`. Ao excluir, chamar `onClose`.
  - Fechar o detalhe se o card sumir das queries `board` por um `CARD_DELETED` de outro cliente: estender o `subscribe` existente para detectar a ausência do card quando o card estava presente antes.
  - Fazer T036 passar.

**Checkpoint**: US1–US3 completas pela interface; mudanças propagam em tempo real (quickstart, passos 6–9).

---

## Phase 6: User Story 4 - Criar e gerenciar cards avulsos pela API e pelo MCP (Priority: P3)

**Goal**: o MCP cria cards com ou sem Entrega, edita, (des)vincula e exclui com confirmação; o Board consultável inclui avulsos arquivados.

**Independent Test**: pelo MCP, `create_card(project_id)` → `update_card(delivery_id)` → `update_card(unlink=true)` → `delete_card` sem e com `confirm`; `get_kanban_board(standalone=true, include_archived=true)` retorna um avulso arquivado (quickstart, passos 11–12).

### Tests for User Story 4 ⚠️

- [X] T047 [P] [US4] Em `backend/tests/test_cards.py`, testar `GET /projects/{id}/board`:
  - `standalone=true` traz só avulsos.
  - `include_archived=true` inclui cards arquivados, avulsos e de Entregas ativas, mas não cards de Entregas arquivadas.
  - `standalone=true&delivery_id=…`: `422`.
- [X] T048 [P] [US4] Em `mcp-server/tests/contract/test_tools.py`:
  - Atualizar a tabela de rota e corpo: `create_card` passa a usar `/projects/p1/cards` com `['delivery_id', 'description', 'title']` e `project_id` obrigatório. Adicionar `update_card` (`PATCH /cards/c1`, só os campos informados; `unlink=True` → `{"delivery_id": None}`) e `delete_card` (`DELETE /cards/c1` com `confirm=True`).
  - `get_kanban_board` envia `standalone` e `include_archived`.
  - Recusas `validacao` sem chamada HTTP: `delete_card` sem `confirm`; `update_card` sem campos; `update_card` com `unlink=True` e `delivery_id`.
  - Atualizar a lista de tools registradas (linha ~46).
- [X] T049 [P] [US4] Em `mcp-server/tests/integration/test_flows.py`:
  - Ajustar o fluxo existente que chama `create_card(delivery_id=…, title="Avulso")` para passar `project_id`.
  - Adicionar um fluxo: criar avulso → `update_card` com título e `delivery_id` → `update_card(unlink=True)` → `delete_card` sem confirm (erro) → `delete_card(confirm=True)` → o card não aparece no `get_kanban_board`.
  - Com token `read`, `create_card` falha com `sem_permissao`.

### Implementation for User Story 4

- [X] T050 [US4] Em `backend/app/api/v1/cards.py` (`get_board`), adicionar os query params `standalone: bool = False` (aplica `TaskCard.delivery_id.is_(None)`; com `delivery_id` junto, lança `ValidationFailed` → `422`) e `include_archived: bool = False` (não filtra `is_archived`; mantém `active_card_filter()`). Fazer T047 passar.
- [X] T051 [US4] Em `mcp-server/agentic_mcp/tools/deliveries.py`, remover `create_card`. Em `mcp-server/agentic_mcp/tools/kanban.py`, adicionar:
  - `create_card(project_id: ProjectId, title, description=None, delivery_id: DeliveryId | None = None)`, que faz `POST /projects/{project_id}/cards`.
  - `update_card(card_id: CardId, title=None, description=None, delivery_id=None, unlink: bool = False)`, que monta o corpo só com o que foi informado e faz `PATCH /cards/{card_id}`.
  - `delete_card(card_id: CardId, confirm: bool = False)`, que faz `DELETE /cards/{card_id}`. Sem `confirm`, lança `ToolError("validacao", "excluir é definitivo; confirme com confirm=true após verificar com o usuário", detalhes=…)`, no padrão de `delete_agent` em `tools/config.py`.

  Todas com `annotations=WRITE` e as descrições em pt-BR de `contracts/mcp-tools.md`. Importar `ProjectId` e `DeliveryId` de `tools/_common.py`.
- [X] T052 [US4] Em `mcp-server/agentic_mcp/tools/read.py` (`get_kanban_board`), adicionar os parâmetros `standalone: bool = False` e `include_archived: bool = False`, repassados em `params`, e atualizar a descrição da tool.
- [X] T053 [US4] Em `mcp-server/agentic_mcp/server.py` (instructions), acrescentar que cards também podem ser criados avulsos, sem Entrega, com `create_card`, e que `update_card` e `delete_card` só valem para cards no Backlog sem execução. Fazer T048–T049 passarem.

**Checkpoint**: todas as histórias funcionam pela interface, pela API e pelo MCP.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T054 [P] Atualizar `README.md`, na seção do Kanban e dos cards, explicando que cards podem ser criados direto no Board, com Entrega opcional, e editados ou excluídos enquanto estão no Backlog. Atualizar `mcp-server/README.md`, se ele listar tools, com `create_card`, `update_card` e `delete_card`.
- [X] T055 Procurar suposições restantes de que todo card tem Entrega e corrigir as que sobrarem: `rg "card\.delivery_id|TaskCard\.delivery_id|delivery_id=card" backend/app frontend/src mcp-server/agentic_mcp`. Pontos de atenção: `delivery_report.py`, `delivery_archive.py`, `DeliveryHistory.tsx` e `DeliveryReport.tsx`, que devem continuar filtrando por Entrega.
- [X] T056 Rodar `cd backend && uv run pytest && uv run mypy app`, `cd frontend && npm run typecheck && npm test` e `cd mcp-server && uv run pytest`; corrigir as falhas.
- [ ] T057 Executar o roteiro manual de `specs/014-standalone-cards/quickstart.md` (passos 1–12) no navegador e com um cliente MCP. Se o login com GitHub impedir a execução local, registrar aqui como pendente antes do merge. — **pendente**: o login exige GitHub e não há modo de desenvolvimento; rodar antes do merge. Cobertura automatizada equivalente: `backend/tests/test_cards.py`, `test_websocket_protocol.py`, testes Vitest de Board/Card/CardFormDialog/LogViewer/useWebSocket e `mcp-server/tests`.
- [ ] T058 (**ao abrir o PR**; o hook de post-commit reconstrói o grafo) Atualizar o grafo do graphify (`graphify-out/`) antes de abrir o PR e commitá-lo com a mensagem "chore: update graphify" (CLAUDE.md do projeto). O PR deve ter `main` como base (memória do usuário).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências; T001 antes de qualquer mudança de esquema (Governance).
- **Foundational (Phase 2)**: depende do Setup; bloqueia todas as histórias.
- **US1 (Phase 3)**: depende da Foundational.
- **US2 (Phase 4)**: depende da US1 (`CardFormDialog` e `createProjectCard`; o backend de criação com `delivery_id` vem de T020–T022).
- **US3 (Phase 5)**: backend depende só da Foundational e de T020 (validador de título). O frontend depende da US1 (`CardFormDialog`) e usa o lookup de título da US2 (T030/T031), se já existir.
- **US4 (Phase 6)**: depende de T022 (`POST /projects/{id}/cards`) para `create_card` e de T041 (PATCH/DELETE) para `update_card`/`delete_card`; T050 depende só da Foundational.
- **Polish (Phase 7)**: depois de todas as histórias.

### Within Each User Story

- Testes primeiro, falhando; depois a implementação.
- Backend: schema → serviço (`services/cards.py`) → rota.
- Frontend: tipos e `api.ts` → hook ou componente → página.

### Parallel Opportunities

- Foundational: T003, T004 e T005 juntos; T008, T009 e T014 juntos, depois de T007.
- US1: T017, T018 e T019 juntos; T023 em paralelo com T020–T022.
- US2: T026, T027 e T028 juntos.
- US3: T032–T037 juntos; T039, T042 e T045 em paralelo com T038/T040.
- US4: T047, T048 e T049 juntos; T050 (backend) em paralelo com T051–T053 (MCP).
- Backend e frontend de cada história podem ir em paralelo por pessoas diferentes, desde que os contratos de `contracts/cards-api.md` sejam respeitados.
- `backend/tests/test_cards.py` é tocado por US1–US4: tarefas de teste de histórias diferentes nesse arquivo não rodam ao mesmo tempo.

---

## Parallel Example: User Story 3

```bash
# Testes da US3 juntos:
Task: "PATCH /cards/{id} em backend/tests/test_cards.py"   # T032 e T033 no mesmo arquivo: um agente só
Task: "CARD_UPDATED/CARD_DELETED em backend/tests/test_websocket_protocol.py"
Task: "Troca de vínculo e CARD_DELETED em frontend/src/hooks/useWebSocket.test.ts"
Task: "Editar/Excluir em frontend/src/components/terminal/LogViewer.test.tsx"

# Implementação independente:
Task: "CardDeletedEvent em backend/app/schemas/ws_messages.py"
Task: "Tipos e api.updateCard/deleteCard no frontend"
Task: "DeleteCardDialog.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 (emenda + ADR) e Phase 2 (fundação).
2. Phase 3 (US1).
3. **Parar e validar**: card avulso criado no Board e executado pelo pipeline (quickstart, passos 1–4).

### Incremental Delivery

1. Base → US1: já remove a obrigação de abrir uma Entrega.
2. US2 → vínculo na criação e ícone no Board.
3. US3 → edição, (des)vínculo e exclusão no Backlog.
4. US4 → paridade no MCP e consulta de avulsos arquivados.
5. Polish → docs, verificação completa, graphify, PR para `main`.

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Commitar após cada tarefa ou grupo lógico.
- Runner sem mudança de código: o campo `delivery_id` nulo já é ignorado em jobs de card (R7).
- A branch `014-standalone-cards` ainda não existe; os artefatos de spec foram gerados na branch `013-settings-shell`.
