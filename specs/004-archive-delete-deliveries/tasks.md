---

description: "Task list for 004-archive-delete-deliveries"
---

# Tasks: Arquivamento e Exclusão de Entregas

**Input**: Design documents from `/specs/004-archive-delete-deliveries/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Incluídos. A constituição (princípio V) exige testes pytest para toda rota REST e contrato WebSocket, e o [quickstart.md](quickstart.md#testes-automatizados) lista a cobertura mínima.

**Organization**: As tarefas estão agrupadas por história de usuário, para que cada história possa ser implementada e testada de forma independente. A US4 (permissões) vem antes da US3 (exclusão e desarquivamento), porque a US3 depende dela.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1–US4, ver [spec.md](spec.md))

## Path Conventions

Dois projetos afetados na raiz do repositório: `backend/` e `frontend/`. O `runner/` não muda. Os comandos de teste estão em [quickstart.md](quickstart.md#testes-automatizados).

---

## Phase 1: Setup

**Purpose**: Partir de uma base verde, para que qualquer falha depois seja desta feature.

- [X] T001 Rodar `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck` na branch `004-archive-delete-deliveries`. Tudo precisa passar antes de começar. Se algo falhar, registrar a falha e parar.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Schema, erros de domínio e identidade do usuário atual. Todas as histórias dependem disso. O arquivamento grava o autor (FR-024a), por isso a identidade entra aqui e não na US4.

**⚠️ CRITICAL**: Nenhuma história começa antes do fim desta fase.

- [X] T002 Em `backend/app/models/enums.py`, acrescentar `class DeliveryArchiveAction(StrEnum)` com `ARCHIVE = "archive"` e `UNARCHIVE = "unarchive"`.
- [X] T003 Em `backend/app/models/delivery.py`, acrescentar a `Delivery`:
  - `archived_at: Mapped[datetime | None]`, `DateTime(timezone=True)`, indexado, padrão `None`;
  - `archived_by: Mapped[str | None]`, `String(200)`;
  - `archive_reason: Mapped[str | None]`, `Text`;
  - `__table_args__ = (CheckConstraint("(archived_at IS NULL AND archived_by IS NULL AND archive_reason IS NULL) OR (archived_at IS NOT NULL AND archived_by IS NOT NULL AND archive_reason IS NOT NULL)", name="archive_fields_together"),)`;
  - o relacionamento `archive_events: Mapped[list["DeliveryArchiveEvent"]]`, com `cascade="all, delete-orphan"` e `order_by="DeliveryArchiveEvent.created_at"`.

  Não usar o nome `is_archived`, que já existe em `task_cards` com outro sentido ([research.md](research.md) R1).
- [X] T004 [P] Criar `backend/app/models/delivery_archive.py` com os modelos abaixo, seguindo [data-model.md](data-model.md), e exportá-los em `backend/app/models/__init__.py`:
  - `DeliveryArchiveEvent(UUIDPrimaryKey, Base)`: `delivery_id` FK `ON DELETE CASCADE` indexada, `action`, `reason` nullable, `actor`, `phase` e `created_at` com `default=utcnow`;
  - `DeliveryDeletion(UUIDPrimaryKey, Base)`: `delivery_id` sem FK, `project_id` FK para `projects.id` `ON DELETE CASCADE` indexada, `title`, `deleted_by` e `deleted_at`.
- [X] T005 Criar `backend/alembic/versions/0003_delivery_archive.py` (`revision = "0003"`, `down_revision = "0002"`). O upgrade:
  - acrescenta as 3 colunas e o índice de `archived_at` em `deliveries`, dentro de `op.batch_alter_table`, para o SQLite;
  - cria o `CheckConstraint`;
  - cria `delivery_archive_events` e `delivery_deletions`.

  O downgrade remove tudo na ordem inversa. O `backend/tests/test_migrations.py` existente (`command.check`) precisa passar sem alterações. Ele detecta divergência entre modelos e migração.
- [X] T006 [P] Em `backend/app/services/errors.py`, acrescentar:
  - `DeliveryArchivedError(ConflictError)`, com `code = "delivery_archived"`;
  - `DeliveryBusyError(ConflictError)`, com `code = "delivery_busy"`;
  - `PermissionDeniedError(DomainError)`, com `status_code = 403` e `code = "forbidden"`.
- [X] T007 [P] Em `backend/app/core/config.py`, acrescentar a `Settings`:
  - `admin_users: list[str] = []`, com o comentário "Login names treated as administrators; empty means nobody is (FR-024).";
  - `local_username: str = "local"`, com o comentário "Current user name when basic auth is off.".
- [X] T008 Em `backend/app/core/basic_auth.py`, quando `_authorized` aceitar a requisição, gravar o login decodificado em `scope.setdefault("state", {})["username"]` antes de chamar `self.app`. Mudar `_authorized` para devolver o login (`str | None`) em vez de `bool`, mantendo as duas comparações em tempo constante.
- [X] T009 Criar `backend/app/core/current_user.py`:
  - `@dataclass(frozen=True) class CurrentUser: username: str`;
  - `def current_user(request: Request) -> CurrentUser`, que lê `request.state.username` e, sem ele, usa `get_settings().local_username`;
  - `CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]`.
- [X] T010 Criar `backend/tests/test_permissions.py` com os primeiros testes de identidade:
  - basic auth desligada → o usuário é `local_username`;
  - basic auth ligada (`settings.basic_auth_user`/`basic_auth_password` setados no teste, com app recriado) → o usuário é o login;
  - uma requisição sem credenciais continua 401.

  Usar uma rota de teste montada só no teste, porque `/me` só chega na US4.
- [X] T011 Em `backend/app/schemas/delivery.py`, acrescentar a `DeliverySummary` os campos `archived_at: datetime | None`, `archived_by: str | None` e `archive_reason: str | None`. Em `frontend/src/types/api.ts`, acrescentar os mesmos campos (`string | null`) a `DeliverySummary`, e atualizar a fábrica de teste em `frontend/src/test/utils.tsx`, se ela montar entregas.

**Checkpoint**: Migração aplicada, `test_migrations.py` verde, usuário atual resolvido em qualquer rota. Nenhum comportamento visível mudou.

---

## Phase 3: User Story 1 - Arquivar uma entrega com motivo (Priority: P1) 🎯 MVP

**Goal**: Qualquer usuário arquiva uma entrega sem trabalho ativo, com motivo obrigatório. A entrega sai da lista e do quadro, vai para o Arquivo e fica somente leitura em todas as rotas (FR-001 a FR-008).

**Independent Test**: Cenários manuais 1 e 2 de [quickstart.md](quickstart.md#cenários-manuais-navegador). Em um projeto com duas entregas, arquivar uma com motivo. Ela some de Ativas e aparece em Arquivo, com data, autor e motivo, e qualquer mutação nela responde 409.

### Tests for User Story 1

- [X] T012 [US1] Criar `backend/tests/test_delivery_archive.py` com os testes de arquivamento de [contracts/rest-api.md](contracts/rest-api.md):
  - `reason` vazio, só com espaços, ou com 1.001 caracteres → 422;
  - sucesso → 200, `archived_at`, `archived_by` (igual ao usuário atual) e `archive_reason` preenchidos;
  - a entrega some de `GET /projects/{pid}/deliveries` e aparece em `GET /projects/{pid}/deliveries/archived`, ordenada por `archived_at` decrescente;
  - é criado exatamente um `DeliveryArchiveEvent` `archive`, com a `phase` atual;
  - um segundo arquivamento → 409 `delivery_archived`.
- [X] T013 [US1] Em `backend/tests/test_delivery_archive.py`, testar o bloqueio por trabalho ativo ([research.md](research.md) R4). Cada caso abaixo responde 409 `delivery_busy`, com `active.stages` e `active.cards` corretos, e a entrega continua ativa:
  - etapa com `status = running`;
  - card `queued`;
  - card `running`;
  - `AgentRun` `pending` de etapa;
  - `AgentRun` `running` de card.

  Montar o estado direto no banco.
- [X] T014 [US1] Em `backend/tests/test_delivery_archive.py`, criar um teste parametrizado sobre a lista "Mutações existentes que passam a recusar entregas arquivadas" de [contracts/rest-api.md](contracts/rest-api.md):
  - `PUT stages/{phase}`, `POST approve`, `POST run`, `POST advance`, `POST /deliveries/{id}/cards`, `POST /cards/{id}/move`, `retry`, `cancel` e `archive`;
  - cada uma, em entrega arquivada, → 409 `delivery_archived`, sem mudar dados.

  No mesmo arquivo:
  - as leituras (`GET` da entrega, `stages/{phase}/runs`, `/deliveries/{id}/cards`, `/cards/{id}`, `/logs`, `/runs`) continuam 200;
  - `GET /projects/{pid}/board` não traz cards da entrega arquivada.
- [X] T015 [P] [US1] Em `backend/tests/test_websocket_protocol.py`, verificar que arquivar emite `DELIVERY_UPDATED` com `archived: true` para o cliente conectado ao projeto, e que as atualizações já existentes (aprovar etapa) trazem `archived: false`.

### Implementation for User Story 1

- [X] T016 [US1] Criar `backend/app/services/delivery_archive.py` com:
  - `async def active_work(session, delivery) -> dict[str, list]`, que devolve `{"stages": [...phases running], "cards": [...ids queued/running ou com AgentRun pending/running]}` e inclui runs de etapa (`AgentRun.delivery_id`) e de card;
  - `def ensure_active(delivery) -> None`, que lança `DeliveryArchivedError("Delivery is archived and read-only")` se `archived_at` estiver preenchido;
  - `async def archive_delivery(session, delivery, reason, user) -> None`:
    1. `ensure_active`;
    2. `active_work`, e `DeliveryBusyError(..., active=...)` se algo vier preenchido;
    3. `UPDATE deliveries SET archived_at, archived_by, archive_reason WHERE id = :id AND archived_at IS NULL`, e `DeliveryArchivedError` se `rowcount == 0`;
    4. inserir o `DeliveryArchiveEvent`;
    5. commit;
    6. broadcast.
- [X] T017 [P] [US1] Em `backend/app/schemas/delivery.py`, criar `ArchiveRequest` (`extra="forbid"`) com `reason: str` e um `field_validator`. O validador faz `strip()` e exige de 1 a 1.000 caracteres, com uma mensagem de erro em inglês, como o resto da API.
- [X] T018 [US1] Em `backend/app/schemas/ws_messages.py`, acrescentar `archived: bool = False` a `DeliveryEvent`. Em `backend/app/services/deliveries.py`, fazer `_broadcast` enviar `archived=delivery.archived_at is not None`, e passar a usá-lo também em `archive_delivery`.
- [X] T019 [US1] Em `backend/app/services/deliveries.py`, chamar `ensure_active(delivery)` na primeira linha de `update_stage`, `approve_stage` e `advance_delivery`. Em `backend/app/api/v1/deliveries.py`, chamar `ensure_active` em `run_stage`, antes de `orchestrator.run_stage`.
- [X] T020 [US1] Em `backend/app/api/v1/cards.py`:
  - em `create_card`, chamar `ensure_active` com a entrega carregada;
  - em `move_card`, `retry_card`, `cancel_card` e `archive_card`, carregar `await session.get(Delivery, card.delivery_id)` e chamar `ensure_active` antes de qualquer outra coisa;
  - em `get_board`, fazer `join(Delivery, Delivery.id == TaskCard.delivery_id)` e filtrar `Delivery.archived_at.is_(None)`.
- [X] T021 [US1] Em `backend/app/services/orchestrator.py`, `on_runner_online`: acrescentar o join com `Delivery` e o filtro `Delivery.archived_at.is_(None)` na consulta de cards `queued`.
- [X] T022 [US1] Em `backend/app/api/v1/deliveries.py`:
  - `list_deliveries` filtra `Delivery.archived_at.is_(None)`;
  - nova rota `GET /projects/{project_id}/deliveries/archived`, declarada **antes** de `/{delivery_id}`, que devolve as arquivadas ordenadas por `archived_at.desc()`;
  - nova rota `POST /projects/{project_id}/deliveries/{delivery_id}/archive` (corpo `ArchiveRequest`, `CurrentUserDep`), que chama `archive_delivery` e devolve `DeliveryRead`.

  Os testes T012–T015 precisam passar.
- [X] T023 [P] [US1] Em `frontend/src/types/api.ts`, acrescentar `archived: boolean` ao evento `DELIVERY_UPDATED`. Em `frontend/src/services/api.ts`, acrescentar:
  - `listArchivedDeliveries(projectId)` → `GET /projects/{id}/deliveries/archived`;
  - `archiveDelivery(projectId, deliveryId, reason)` → `POST …/archive`.
- [X] T024 [US1] Em `frontend/src/hooks/useWebSocket.ts`, acrescentar `queryKeys.archivedDeliveries(projectId)`. No `case 'DELIVERY_UPDATED'`, invalidar também `archivedDeliveries(projectId)` e `board(projectId)`, todas as variações por prefixo `['board', projectId]`.
- [X] T025 [P] [US1] Criar `frontend/src/components/delivery/ArchiveDialog.tsx`, usando `layout/Modal.tsx`:
  - `TextArea` de motivo, com contador `n/1000`;
  - o botão "Arquivar" fica desabilitado se `reason.trim()` estiver vazio ou com mais de 1.000 caracteres;
  - "Cancelar" fecha sem chamar a API;
  - erros 409 aparecem por `errorMessage`. Para `delivery_busy`, a mensagem é: "Há execuções de agentes em andamento. Aguarde o término ou cancele-as antes de arquivar."
- [X] T026 [US1] Criar `frontend/src/components/delivery/DeliveryActions.tsx`, um menu de ações no cabeçalho da entrega, por enquanto só com "Arquivar" (abre o `ArchiveDialog`). Em `frontend/src/components/delivery/DeliveriesView.tsx`:
  - acrescentar abas **Ativas**/**Arquivo** na coluna da esquerda. Arquivo usa `listArchivedDeliveries` e mostra título, data, autor e motivo truncado;
  - colocar `DeliveryActions` no cabeçalho do `DeliveryDetail`;
  - selecionar uma entrega arquivada mostra, até a US2, um `Panel` somente leitura com título, objetivo, motivo, autor e data;
  - quando a entrega selecionada some da lista ativa, a seleção é limpa;
  - o estado vazio do Arquivo diz "Nenhuma entrega arquivada.".
- [X] T027 [US1] Criar `frontend/src/components/delivery/ArchiveDialog.test.tsx`: o botão fica desabilitado com motivo vazio ou só com espaços, a confirmação chama `api.archiveDelivery` com o motivo, e a mensagem de `delivery_busy` aparece. Criar `frontend/src/components/delivery/DeliveriesView.test.tsx`: as abas Ativas e Arquivo listam a origem certa, e selecionar uma arquivada não mostra `Board` nem `StageEditor`.

**Checkpoint**: US1 completa e testável sozinha: arquivar funciona de ponta a ponta, e a entrega arquivada é somente leitura em toda a API.

---

## Phase 4: User Story 2 - Consultar uma entrega arquivada como relatório de uma página (Priority: P1)

**Goal**: Abrir uma entrega arquivada mostra um relatório único, com cabeçalho, as 5 etapas, o resumo de execuções, a última execução por agente e os cards, sem controles de edição e imprimível (FR-009 a FR-016).

**Independent Test**: Cenário manual 3 de [quickstart.md](quickstart.md#cenários-manuais-navegador). Uma entrega com runs de sucesso e falha, arquivada e aberta pelo Arquivo, mostra todas as seções, só o último resultado de cada agente e nenhum botão de edição.

### Tests for User Story 2

- [X] T028 [US2] Criar `backend/tests/test_delivery_report.py` contra `GET /projects/{pid}/deliveries/{id}/report`, seguindo [contracts/rest-api.md](contracts/rest-api.md#get-report):
  - entrega nova → as 5 `stages` em ordem, só `discovery` com status real e as outras `not_started`; `run_summary == []`; `archive is None`;
  - um agente com 3 runs na fase `discovery` (failed, failed, success, com `started_at` e `finished_at`) → `run_summary` com `total=3, failed=2, success=1` e `duration_seconds` igual à soma; `stages[0].latest_runs` com uma única run, a de sucesso;
  - runs `pending` e `skipped` contam no resumo, mas nunca aparecem em `latest_runs`;
  - um agente apagado do catálogo (`agent_id` nulo) → `agent_name` vem de `agent_snapshot.name`;
  - um card com runs em `doing` e `review` → `cards[].latest_runs` com a última de cada agente, e `run_summary` com itens `column/doing` e `column/review`;
  - depois de arquivar e desarquivar (pode usar o serviço direto) e arquivar de novo → `archive` é o último evento `archive`, e `archive_history` tem 3 eventos em ordem.

### Implementation for User Story 2

- [X] T029 [P] [US2] Criar `backend/app/schemas/delivery_report.py` com `RunResult`, `StageReport` (com `status: StageStatus | Literal["not_started"]`), `RunSummaryItem`, `CardReport`, `ArchiveEventRead`, `ProjectRef` e `DeliveryReport`, com os campos exatamente como em [contracts/rest-api.md](contracts/rest-api.md#get-report).
- [X] T030 [US2] Criar `backend/app/services/delivery_report.py` com `async def build_report(session, delivery_id) -> DeliveryReport`. São três consultas de dados (o carregamento da entrega traz junto projeto, etapas e eventos, cinco no total):
  1. a entrega, com `stages`, `archive_events` e `project`;
  2. os cards da entrega;
  3. todas as `AgentRun` com `delivery_id == id` ou `card_id IN (ids)`.

  Agrupar em Python conforme [research.md](research.md) R8:
  - resumo por `(scope, target)`;
  - `latest_runs` por etapa e por card: a chave do agente é `agent_id` ou `agent_snapshot["name"]`; considerar só `success/failed/cancelled`; a mais recente é o maior `started_at`, com `created_at` como desempate;
  - as fases sem `DeliveryStageData` viram `not_started`.
- [X] T031 [US2] Em `backend/app/api/v1/deliveries.py`, acrescentar `GET /projects/{project_id}/deliveries/{delivery_id}/report` → `DeliveryReport`, validando que a entrega pertence ao projeto, como em `_get`. O T028 precisa passar.
- [X] T032 [P] [US2] Em `frontend/src/types/api.ts`, acrescentar os tipos `DeliveryReport`, `RunResult`, `StageReport`, `RunSummaryItem`, `CardReport` e `ArchiveEvent`. Em `frontend/src/services/api.ts`, acrescentar `getDeliveryReport(projectId, deliveryId)`. Em `frontend/src/hooks/useWebSocket.ts`:
  - acrescentar `queryKeys.deliveryReport(projectId, deliveryId)`;
  - invalidar essa chave em `DELIVERY_UPDATED`.
- [X] T033 [US2] Criar `frontend/src/components/delivery/DeliveryReport.tsx`, uma página única somente leitura com Styled Components:
  - cabeçalho com título, objetivo, projeto, fase no arquivamento, criação, arquivamento, autor e motivo;
  - seção "Etapas", com status traduzido por `PHASE_LABELS`, conteúdo em bloco pré-formatado e `latest_runs`;
  - tabela "Resumo de execuções";
  - seção "Tarefas", com coluna, status, branch, commit e `latest_runs` de cada card;
  - histórico de arquivamento.

  Saídas com mais de 40 linhas aparecem recolhidas, com o botão "Mostrar tudo". Um botão "Imprimir" chama `window.print()`. Um bloco `@media print` esconde o shell, a lista lateral e os botões, e expande todas as saídas. Nenhum `Board`, `StageEditor` ou input editável.
- [X] T034 [US2] Em `frontend/src/components/delivery/DeliveriesView.tsx`, trocar o painel provisório da T026 por `<DeliveryReport projectId deliveryId />` quando a entrega selecionada estiver arquivada.
- [X] T035 [US2] Criar `frontend/src/components/delivery/DeliveryReport.test.tsx`, com um `DeliveryReport` fictício. Verificar:
  - todas as seções aparecem;
  - `not_started` aparece como "Não iniciada";
  - só os `latest_runs` são exibidos;
  - não há `textarea`, input editável nem botões "Aprovar" ou "Avançar";
  - uma saída de 100 linhas começa recolhida e expande com "Mostrar tudo".

**Checkpoint**: US1 + US2 entregam o fluxo completo de arquivo, que é o MVP do pedido.

---

## Phase 5: User Story 4 - Identificação mínima de administrador preparada para RBAC (Priority: P2)

**Goal**: Há um ponto único de permissões nomeadas, concedidas pela lista `AGENTIC_ADMIN_USERS`, exposto em `GET /me` e consumido pelo frontend por permissão (FR-023 a FR-026).

**Independent Test**: Com `AGENTIC_ADMIN_USERS='["dev"]'` e `AGENTIC_LOCAL_USERNAME=dev`, `/me` traz as duas permissões. Sem a variável, traz uma lista vazia, e a interface esconde as ações restritas.

### Tests for User Story 4

- [X] T036 [US4] Em `backend/tests/test_permissions.py`:
  - `admin_users=[]` → `GET /api/v1/me` traz `permissions == []` e `is_admin == false`;
  - `admin_users=["local"]` → `permissions == ["delivery.delete", "delivery.unarchive"]` (ordenadas) e `is_admin == true`;
  - com basic auth ligada e o login fora da lista → sem permissões;
  - uma rota de teste protegida por `require(Permission.DELIVERY_DELETE)` responde 403 com `{"code": "forbidden", "permission": "delivery.delete"}` sem a permissão, e 200 com ela.

### Implementation for User Story 4

- [X] T037 [US4] Criar `backend/app/core/permissions.py` com:
  - `class Permission(StrEnum)`: `DELIVERY_DELETE = "delivery.delete"` e `DELIVERY_UNARCHIVE = "delivery.unarchive"`;
  - `def permissions_for(user: CurrentUser) -> frozenset[Permission]`, com a docstring "Single grant rule; RBAC replaces only this function."; se `user.username in get_settings().admin_users`, devolve `frozenset(Permission)`, senão um conjunto vazio;
  - `def is_admin(user) -> bool`;
  - `def require(permission) -> Callable`, uma dependency que recebe `CurrentUserDep` e lança `PermissionDeniedError("Permission required", permission=permission.value)`.
- [X] T038 [P] [US4] Criar `backend/app/schemas/me.py` (`MeRead`: `username`, `is_admin`, `permissions: list[str]`) e `backend/app/api/v1/me.py` (`GET /me`, permissões ordenadas). Incluir `me.router` no laço de routers de `backend/app/main.py`. O T036 precisa passar.
- [X] T039 [P] [US4] Em `frontend/src/types/api.ts`, acrescentar `Me` e `type Permission = 'delivery.delete' | 'delivery.unarchive'`. Em `frontend/src/services/api.ts`, acrescentar `getMe()`. Criar `frontend/src/hooks/usePermissions.ts`, que usa `useQuery({queryKey: ['me'], queryFn: api.getMe, staleTime: Infinity})` e devolve `{ me, can(permission): boolean }`. Em caso de carregamento ou erro, `can` devolve `false`. O hook não expõe nem usa `is_admin` para decisões.
- [X] T040 [US4] Criar `frontend/src/hooks/usePermissions.test.tsx`: `can` é `false` durante o carregamento e no erro, e reflete exatamente a lista de `permissions`.

**Checkpoint**: Permissões consultáveis no backend e no frontend. Ainda não há ação que as use.

---

## Phase 6: User Story 3 - Excluir ou desarquivar uma entrega (somente administradores) (Priority: P2)

**Goal**: Administradores desarquivam uma entrega, que volta ao mesmo estado, e excluem entregas ativas ou arquivadas com confirmação pelo título, deixando um registro mínimo. Os demais usuários não veem as opções e são recusados pela API (FR-017 a FR-022c).

**Independent Test**: Cenários manuais 4 e 5 de [quickstart.md](quickstart.md#cenários-manuais-navegador), e o `curl` de exclusão sem permissão → 403.

**Depende de**: US1 (estado de arquivamento) e US4 (`require`, `usePermissions`).

### Tests for User Story 3

- [X] T041 [US3] Em `backend/tests/test_delivery_archive.py`, testes de desarquivamento:
  - sem permissão → 403 `forbidden`, e a entrega continua arquivada;
  - entrega ativa → 409 `conflict`;
  - admin, entrega em `execution` com cards em `doing` e `review` → 200; `archived_*` nulos; mesma `phase`; cards nas mesmas colunas; os cards voltam ao `GET /board`; mutações voltam a funcionar;
  - `archive_events` com `archive` e `unarchive`, este com `reason=None` e `actor` igual ao usuário;
  - a entrega pode ser arquivada de novo.
- [X] T042 [US3] Em `backend/tests/test_delivery_archive.py`, testes de exclusão:
  - sem permissão → 403, e nada é removido;
  - `confirm_title` diferente do título → 422;
  - trabalho ativo → 409 `delivery_busy`;
  - admin, entrega arquivada com etapas, 2 cards, `AgentRun` de etapa e de card, `AgentRunLog` e eventos de arquivamento → 204;
  - depois disso, a contagem é zero para a entrega em `deliveries`, `delivery_stage_data`, `task_cards`, `agent_runs`, `agent_run_logs` e `delivery_archive_events`, e existe exatamente uma `DeliveryDeletion` com título, projeto e `deleted_by` corretos;
  - excluir uma entrega ativa também funciona.
- [X] T043 [P] [US3] Em `backend/tests/test_websocket_protocol.py`, verificar que desarquivar emite `DELIVERY_UPDATED` com `archived: false` e que excluir emite `DELIVERY_DELETED` com o `delivery_id`.

### Implementation for User Story 3

- [X] T044 [US3] Em `backend/app/services/delivery_archive.py`, acrescentar:
  - `async def unarchive_delivery(session, delivery, user) -> None`: `ConflictError("Delivery is not archived")` se ela estiver ativa; limpa os três campos; insere o evento `unarchive` com a `phase` atual; commit; broadcast;
  - `async def delete_delivery(session, delivery, confirm_title, user) -> None`. Em uma transação, seguindo [research.md](research.md) R7:
    1. `ValidationFailed` se `confirm_title.strip() != delivery.title.strip()`;
    2. `active_work`, e `DeliveryBusyError` se algo vier preenchido;
    3. inserir a `DeliveryDeletion`;
    4. `delete(AgentRun).where(or_(AgentRun.delivery_id == id, AgentRun.card_id.in_(card_ids)))`;
    5. `session.delete(delivery)`, com o cascade do ORM;
    6. commit;
    7. só depois, broadcast de `DeliveryDeletedEvent`.
- [X] T045 [P] [US3] Em `backend/app/schemas/ws_messages.py`, acrescentar `DeliveryDeletedEvent` (`type: Literal["DELIVERY_DELETED"]`, `delivery_id`). Em `backend/app/schemas/delivery.py`, acrescentar `DeleteRequest` (`extra="forbid"`, `confirm_title: str`).
- [X] T046 [US3] Em `backend/app/api/v1/deliveries.py`, acrescentar:
  - `POST /projects/{project_id}/deliveries/{delivery_id}/unarchive` → `DeliveryRead`, com `dependencies=[Depends(require(Permission.DELIVERY_UNARCHIVE))]`;
  - `DELETE /projects/{project_id}/deliveries/{delivery_id}` → 204 com corpo `DeleteRequest`, com `require(Permission.DELIVERY_DELETE)`.

  A permissão é checada antes de carregar a entrega, para que um não admin não descubra se ela existe. Os testes T041–T043 precisam passar.
- [X] T047 [P] [US3] Em `frontend/src/types/api.ts`, acrescentar o evento `DELIVERY_DELETED`. Em `frontend/src/services/api.ts`, acrescentar:
  - `unarchiveDelivery(projectId, deliveryId)`;
  - `deleteDelivery(projectId, deliveryId, confirmTitle)`, com `http.delete(url, { data: { confirm_title } })`.
- [X] T048 [US3] Em `frontend/src/hooks/useWebSocket.ts`, tratar `DELIVERY_DELETED`:
  - invalidar `deliveries`, `archivedDeliveries` e `board`;
  - `removeQueries` de `delivery(projectId, id)`, `deliveryCards(id)` e `deliveryReport(projectId, id)`.

  Em `frontend/src/components/delivery/DeliveriesView.tsx`, limpar a seleção quando a entrega selecionada deixar de existir em ambas as listas.
- [X] T049 [P] [US3] Criar `frontend/src/components/delivery/DeleteDialog.tsx`, usando `layout/Modal.tsx`:
  - texto de aviso de exclusão permanente;
  - um campo onde o usuário digita o título, e o botão "Excluir definitivamente" só habilita quando `input.trim() === title.trim()`;
  - a mensagem de `delivery_busy` é igual à da T025;
  - no sucesso, chama `onDeleted()`.
- [X] T050 [US3] Em `frontend/src/components/delivery/DeliveryActions.tsx`, acrescentar:
  - "Desarquivar", só para entrega arquivada e `can('delivery.unarchive')`, com confirmação simples;
  - "Excluir", para entrega ativa ou arquivada e `can('delivery.delete')`, que abre o `DeleteDialog`.

  Renderizar `DeliveryActions` também no cabeçalho de `DeliveryReport.tsx`. Depois de desarquivar, trocar para a aba Ativas com a entrega selecionada. Depois de excluir, voltar para a lista da aba atual.
- [X] T051 [US3] Criar `frontend/src/components/delivery/DeleteDialog.test.tsx`: o botão fica desabilitado até o título exato, e a confirmação chama `api.deleteDelivery`. Criar `frontend/src/components/delivery/DeliveryActions.test.tsx`:
  - sem permissões, só "Arquivar" aparece (ativa) ou nenhuma ação aparece (arquivada);
  - com as duas permissões, "Excluir" aparece nas duas e "Desarquivar" só na arquivada.

**Checkpoint**: As quatro histórias estão completas.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T052 [P] Em `README.md`, documentar `AGENTIC_ADMIN_USERS` (lista JSON de logins; vazia = ninguém pode excluir nem desarquivar) e `AGENTIC_LOCAL_USERNAME`. Descrever brevemente Arquivar, Arquivo e relatório, e Desarquivar e Excluir. Em `render.yaml`, acrescentar `AGENTIC_ADMIN_USERS` como variável com `sync: false`, para o operador preencher.
- [X] T053 [P] Em `backend/tests/test_delivery_report.py`, acrescentar um teste de volume: uma entrega com 50 cards e 500 `AgentRun`. `build_report` precisa responder em menos de 3 s (SC-004), e o número de consultas SQL precisa ser no máximo 5 (entrega com projeto, etapas, eventos, cards e runs; constante, sem uma consulta por card), contado com um listener `before_cursor_execute` no engine de teste.
- [ ] T054 [P] Em `specs/004-archive-delete-deliveries/adr-0003-delivery-archive-and-permissions.md`, mudar o status para `Accepted` com a data, depois da revisão do PR.
- [X] T055 Rodar a suíte completa: `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck`. Tudo precisa passar.
- [X] T056 Rodar os cenários manuais 1 a 5 do [quickstart.md](quickstart.md#cenários-manuais-navegador), uma vez como admin e outra como não admin, com duas abas abertas para conferir o tempo real (SC-002), e registrar o resultado no PR.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup. Bloqueia todas as histórias.
- **US1 (Phase 3)**: depende da Phase 2.
- **US2 (Phase 4)**: depende da Phase 2 e da US1. O relatório só abre para arquivadas, e o teste usa `archive_delivery`. O backend da US2 (T028–T031) pode começar logo depois da T016.
- **US4 (Phase 5)**: depende só da Phase 2. Pode rodar em paralelo com US1 e US2.
- **US3 (Phase 6)**: depende da US1 (T016, T018) e da US4 (T037, T039).
- **Polish (Phase 7)**: depende de todas as histórias.

### User Story Dependencies

```text
Setup ── Foundational ─┬─ US1 ─┬─ US2
                       │       └─────────┐
                       └─ US4 ───────────┴─ US3 ── Polish
```

### Within Each User Story

- Os testes vêm antes e precisam falhar antes da implementação.
- Schemas antes de serviços, serviços antes das rotas, e as rotas antes do frontend que as consome.
- `backend/app/api/v1/deliveries.py` é tocado por T019, T022, T031 e T046, e `backend/tests/test_delivery_archive.py` por T012–T014, T041 e T042. Essas tarefas não rodam em paralelo entre si.
- `frontend/src/components/delivery/DeliveriesView.tsx` é tocado por T026, T034 e T048, em sequência.

### Parallel Opportunities

- Phase 2: T004, T006 e T007 em paralelo, depois de T002 e T003.
- US1: T015 (WS) em paralelo com T012–T014. T017 em paralelo com T016. No frontend, T023 e T025 em paralelo.
- US2: T029 (schemas) e T032 (tipos do frontend) em paralelo.
- US4 inteira em paralelo com US1 e US2. Dentro dela, T038 e T039.
- US3: T043, T045, T047 e T049 em paralelo.
- Polish: T052, T053 e T054 em paralelo.

---

## Parallel Example: User Story 1

```bash
# Testes de arquivos diferentes:
Task: "T012–T014 arquivar, bloqueio e somente leitura em backend/tests/test_delivery_archive.py"
Task: "T015 DELIVERY_UPDATED.archived em backend/tests/test_websocket_protocol.py"

# Implementação independente:
Task: "T016 serviço em backend/app/services/delivery_archive.py"
Task: "T017 ArchiveRequest em backend/app/schemas/delivery.py"

# Frontend, assim que o contrato existir:
Task: "T023 api.archiveDelivery em frontend/src/services/api.ts"
Task: "T025 ArchiveDialog em frontend/src/components/delivery/ArchiveDialog.tsx"
```

---

## Implementation Strategy

### MVP First (User Stories 1 + 2)

1. Phase 1 e Phase 2.
2. US1: arquivar, com somente leitura garantida.
3. US2: o relatório.
4. **Parar e validar**: cenários manuais 1 a 3.

O pedido trata o arquivo e o relatório como uma coisa só. A US1 sozinha já tira entregas da lista, mas o arquivo só ganha valor com a US2.

### Incremental Delivery

1. Setup + Foundational → schema e identidade, sem mudança visível.
2. US1 → arquivar (MVP técnico).
3. US2 → relatório (MVP do pedido).
4. US4 → permissões consultáveis.
5. US3 → desarquivar e excluir para administradores.
6. Polish → docs, volume, ADR e validação manual.

Recomendado: um PR com tudo, contra `main`, com commit ao fim de cada fase. Se for preciso dividir, US1+US2 formam um PR coerente por conta própria. US4+US3 vêm no segundo.

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Não alterar `task_cards.is_archived` nem `orchestrator.archive_card`. O arquivamento de cards em Production é outro conceito ([research.md](research.md) R1).
- O protocolo do runner (`/ws/runners`) não muda.
- Toda rota nova de mutação de entrega ou card precisa chamar `ensure_active`. O teste parametrizado da T014 é a rede de segurança: acrescente a rota a ele.
- Commitar ao fim de cada fase.
