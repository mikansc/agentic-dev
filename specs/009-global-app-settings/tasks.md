---

description: "Task list for feature 009 — Configuração Global do Aplicativo"
---

# Tasks: Configuração Global do Aplicativo

**Input**: Design documents from `/specs/009-global-app-settings/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/settings-api.md, contracts/ui-global-settings.md, quickstart.md, adr-0006-global-app-settings.md

**Tests**: Incluídos. A constituição (princípio V, Test-First) exige testes para endpoints novos e migrações, e os contratos já listam os casos pytest (1–12) e Vitest. Em cada fase, escreva os testes primeiro e confirme que falham antes de implementar.

**Organization**: Tarefas agrupadas por história de usuário (US1, US2, US3 da spec), para que cada uma seja implementada e testada de forma independente.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: História de usuário da tarefa (US1, US2, US3)
- Caminhos relativos à raiz do repositório (`backend/`, `frontend/src/`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Garantir uma base verde antes de mudar qualquer coisa. Não há dependências novas (plan.md → Primary Dependencies).

- [X] T001 Rodar a suíte atual e registrar a base verde: `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck`; corrigir ou anotar qualquer falha pré-existente antes de seguir

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tabela, modelo, serviço, `GET /api/v1/settings`, permissão nova e a camada de dados do frontend (`AppSettings`, `getSettings`, `useAppSettings`). Todas as histórias dependem disso.

**⚠️ CRITICAL**: Nenhuma história começa antes desta fase terminar.

### Tests (write first, must fail)

- [X] T002 [P] Adicionar o caso 12 do contrato em `backend/tests/test_migrations.py`: após `upgrade` até `0005`, a tabela `app_settings` existe com uma linha `id=1`, `instance_name IS NULL` e `new_project_auto_advance = {}`; inserir `id=2` falha pelo `CHECK (id = 1)`; `downgrade` para `0004` remove a tabela (seguir o padrão dos testes de `0004` no mesmo arquivo)
- [X] T003 [P] Criar `backend/tests/test_app_settings.py` com os casos 1, 2, 8 e 11 do contrato `contracts/settings-api.md`: `GET /api/v1/settings` em banco novo devolve `"Agentic Dev Control Plane"` e as 5 colunas (`backlog`, `todo`, `doing`, `review`, `staging`) como `false`, sem `production`; com `AGENTIC_APP_NAME` alterado (override de `get_settings`/env) e sem valor salvo, devolve o nome do ambiente; usuário comum recebe 200; `GET /api/v1/me` de admin inclui `"settings.manage"` e de usuário comum não (reusar fixtures de usuário/admin de `backend/tests/conftest.py` e o padrão de `backend/tests/test_permissions.py`)

### Implementation

- [X] T004 [P] Adicionar `SETTINGS_MANAGE = "settings.manage"` ao `Permission(StrEnum)` em `backend/app/core/permissions.py` (sem mudar `permissions_for`: administradores já recebem todas)
- [X] T005 [P] Criar a migração `backend/alembic/versions/0005_app_settings.py` (`down_revision` = revisão de `0004_editable_delivery_phases.py`): tabela `app_settings` com `id SMALLINT PK` + `CheckConstraint("id = 1")`, `instance_name VARCHAR(60) NULL`, `new_project_auto_advance JSONB NOT NULL DEFAULT '{}'` (usar `JSON().with_variant(JSONB, "postgresql")` como nas migrações existentes), `created_at`/`updated_at` iguais ao mixin `Timestamps`; inserir `{"id": 1, "instance_name": None, "new_project_auto_advance": {}}` via `op.bulk_insert`; não importar `KanbanColumn` (valores congelados, como em `0004`); `downgrade` faz `op.drop_table("app_settings")`
- [X] T006 [P] Criar o modelo `AppSettings` em `backend/app/models/app_settings.py` (tabela `app_settings`, `id: Mapped[int]` SmallInteger PK default 1 com `CheckConstraint("id = 1")`, `instance_name: Mapped[str | None]` String(60), `new_project_auto_advance: Mapped[dict[str, bool]]` com o tipo JSON/JSONB usado em `backend/app/models/types.py`, mixin `Timestamps` de `backend/app/models/mixins.py`) e exportá-lo em `backend/app/models/__init__.py`
- [X] T007 [P] Criar os schemas em `backend/app/schemas/app_settings.py`: `AppSettingsRead` (`instance_name: str`, `new_project_auto_advance: dict[KanbanColumn, bool]`) e `AppSettingsUpdate` com `model_config = ConfigDict(strict=True, extra="forbid")`, validador de `instance_name` que faz `strip()` e exige 1–60 caracteres, e validador de `new_project_auto_advance` que exige `set(keys) == set(advanceable_columns())` com valores `bool` estritos (chave `production` ou desconhecida → erro)
- [X] T008 Criar o serviço `backend/app/services/app_settings.py` (depende de T006, T007): `advanceable_columns() -> list[KanbanColumn]` = `[c for c in KanbanColumn if c.next() is not None]`; `get_or_create(session)` faz `session.get(AppSettings, 1)` e cria a linha com padrões se faltar (bancos de teste com `create_all`); `effective(row) -> AppSettingsRead` resolve `instance_name or get_settings().app_name` e monta o mapa com as 5 colunas (`bool(row.new_project_auto_advance.get(c, False))`, ignorando chaves desconhecidas); `effective_for(session)` = `effective(await get_or_create(session))`
- [X] T009 Criar o router `backend/app/api/v1/settings.py` com `GET /settings` (`response_model=AppSettingsRead`, qualquer usuário autenticado, retorna `await app_settings.effective_for(session)`) e registrá-lo na tupla de routers em `backend/app/main.py` (`for router in (..., me.router, settings.router)`); confirmar que T002 e T003 passam
- [X] T010 [P] Em `frontend/src/types/api.ts`: adicionar `type AdvanceableColumn = Exclude<KanbanColumn, 'production'>`, `interface AppSettings { instance_name: string; new_project_auto_advance: Record<AdvanceableColumn, boolean> }`, `type AppSettingsUpdate = AppSettings`, e incluir `'settings.manage'` na união `Permission`
- [X] T011 [P] Em `frontend/src/services/api.ts`: adicionar `getSettings()` (`GET /settings`), `updateSettings(body: AppSettingsUpdate)` (`PUT /settings`) e `resetSettings()` (`POST /settings/reset`), todos retornando `AppSettings`, no mesmo estilo axios das funções existentes
- [X] T012 Adicionar `appSettings: ['appSettings'] as const` a `queryKeys` em `frontend/src/hooks/useWebSocket.ts` e criar `frontend/src/hooks/useAppSettings.ts` com `useQuery({ queryKey: queryKeys.appSettings, queryFn: getSettings, staleTime: Infinity })`, no padrão de `frontend/src/hooks/usePermissions.ts` (depende de T010, T011)

**Checkpoint**: `GET /api/v1/settings` responde com o valor em vigor, `settings.manage` existe, e o frontend tem tipo, cliente e hook. As histórias podem começar.

---

## Phase 3: User Story 1 - Acessar as Configurações globais (Priority: P1) 🎯 MVP

**Goal**: Botão de engrenagem "Configurações globais" na navbar de todas as páginas, levando a `/settings` (sem sidebar de projeto); marca da navbar e título das abas passam a usar o nome da instância.

**Independent Test**: Clicar na engrenagem da navbar com e sem projeto aberto → abre `/settings` sem sidebar, título da aba "Configurações globais · Agentic Dev Control Plane"; recarregar e abrir em outra aba mostra a mesma página; clicar na marca volta ao último projeto (quickstart cenários 1–3).

### Tests for User Story 1 (write first, must fail)

- [X] T013 [P] [US1] Em `frontend/src/routes/AppRoutes.test.tsx`: mockar `getSettings` (de `services/api`) devolvendo `instance_name: 'Agentic Dev'` para manter as asserções existentes (`'Agentes · Beta · Agentic Dev'`, `'Configurações · Beta · Agentic Dev'`) passando com o sufixo dinâmico; adicionar casos: `/settings` renderiza o `h1` "Configurações globais" sem a sidebar do projeto e com título `'Configurações globais · Agentic Dev'`; `/projects/:id/settings` continua renderizando a página de Configurações do projeto (FR-015)
- [X] T014 [P] [US1] Criar `frontend/src/components/layout/Navbar.test.tsx`: com e sem projeto na rota, existe um link com nome acessível "Configurações globais" apontando para `/settings`; em `/settings` ele tem `aria-current="page"`; a marca mostra o `instance_name` mockado; enquanto `getSettings` não resolveu, a marca mostra só o ícone (sem texto provisório)
- [X] T015 [P] [US1] Criar `frontend/src/hooks/useDocumentTitle.test.tsx`: com `instance_name` no cache, `useDocumentTitle('A', 'B')` define `'A · B · <nome>'`; sem dados ainda, define só `'A · B'`; partes vazias são ignoradas

### Implementation for User Story 1

- [X] T016 [P] [US1] Em `frontend/src/routes/paths.ts`: exportar `GLOBAL_SETTINGS_PATH = '/settings'` e `GLOBAL_SETTINGS_LABEL = 'Configurações globais'`; confirmar em `frontend/src/routes/paths.test.ts` que `parseProjectPath('/settings')` devolve `null`
- [X] T017 [P] [US1] Alterar `frontend/src/hooks/useDocumentTitle.ts` para ler `useAppSettings().data?.instance_name` e montar `[...parts.filter(Boolean), instanceName].filter(Boolean).join(' · ')`, removendo o literal `'Agentic Dev'` e atualizando o comentário da função
- [X] T018 [US1] Criar `frontend/src/pages/GlobalSettingsPage.tsx` (depende de T016, T017): chama `useDocumentTitle(GLOBAL_SETTINGS_LABEL)`; renderiza `h1` "Configurações globais" e o parágrafo "Estas configurações valem para toda a aplicação, não para um projeto específico."; usa `useAppSettings()` para os estados "Carregando…" e erro (`ErrorText`), seguindo o estilo de `frontend/src/pages/SettingsPage.tsx`; por enquanto, sem formulário (entra em T027)
- [X] T019 [US1] Em `frontend/src/routes/AppRoutes.tsx`: adicionar `<Route path="settings" element={<GlobalSettingsPage />} />` dentro de `AppShell`, como irmã de `projects/:projectId` (fora do layout de projeto, para a sidebar não aparecer)
- [X] T020 [US1] Em `frontend/src/components/layout/Navbar.tsx`: trocar o texto fixo `<span>Agentic Dev</span>` (linha ~72) por `data?.instance_name` de `useAppSettings()` (só o ícone `Bot` enquanto carrega); depois do `Spacer`, adicionar um `Link` para `GLOBAL_SETTINGS_PATH` com `Button $variant="ghost"`, ícone `Settings` de `lucide-react`, `aria-label` e `title` = `GLOBAL_SETTINGS_LABEL`, e `aria-current="page"` quando `useMatch(GLOBAL_SETTINGS_PATH)` casar; visível com e sem projeto
- [X] T021 [US1] Rodar `npm test` e `npm run typecheck` em `frontend/` e confirmar que T013–T015 passam e nenhum teste existente quebrou (ex.: `frontend/src/components/layout/ProjectLayout.test.tsx`, `Sidebar.test.tsx`)

**Checkpoint**: US1 funciona sozinha: a página global existe, tem endereço próprio, não mostra sidebar e a navbar/título usam o nome da instância.

---

## Phase 4: User Story 2 - Alterar e salvar configurações globais (Priority: P1)

**Goal**: Formulário com as seções Instância (nome) e Novos projetos (5 interruptores de avanço automático), com salvar, descartar, validação, mensagens acessíveis e modo somente leitura para quem não tem `settings.manage`; novos projetos nascem com o avanço automático padrão.

**Independent Test**: Como admin, mudar o nome para `"  Meu Agentic  "` e ligar To Do e Review, salvar → "Alterações salvas", marca e título mudam sem recarregar; recarregar mantém os valores; criar projeto → To Do e Review com avanço automático, projeto antigo inalterado; sem admin, campos somente leitura e `PUT` dá 403 (quickstart cenários 4–8, 11–13).

### Tests for User Story 2 (write first, must fail)

- [X] T022 [US2] Adicionar a `backend/tests/test_app_settings.py` os casos 3–7 e 10 do contrato: `PUT` como admin grava e o `GET` seguinte confirma, e o nome salvo prevalece sobre `AGENTIC_APP_NAME`; `"  Nome  "` é gravado como `"Nome"`; nome vazio, só espaços ou com 61 caracteres → 422 com `loc` terminando em `instance_name`; mapa sem uma coluna, com `production`, com coluna desconhecida, com `"true"` (string) ou com campo extra no corpo → 422; `PUT` por usuário comum e com `AGENTIC_ADMIN_USERS` vazio → 403 com `permission: "settings.manage"` e valores inalterados; criar projeto via `POST /api/v1/projects` depois de ligar `todo` e `review` → `column_configs` de `todo`/`review` com `auto_advance=true` e as demais (inclusive `production`) `false`, enquanto um projeto criado antes do `PUT` continua com tudo `false`
- [X] T023 [P] [US2] Criar `frontend/src/components/settings/GlobalSettingsForm.test.tsx` (mockando `updateSettings` e `usePermissions`): Salvar e Descartar desabilitados sem alterações; alterar só espaços nas pontas do nome não conta como alteração; nome vazio ou com 61 caracteres bloqueia o salvamento com mensagem junto ao campo e `aria-invalid`; salvar envia o payload com `trim()` e as 5 colunas, mostra "Alterações salvas" em `role="status"` e atualiza `queryKeys.appSettings` no cache; Salvar fica desabilitado durante a gravação (clique duplo = 1 chamada); erro de rede mostra mensagem em `role="alert"` e mantém os valores; 422 com `loc: ["body","instance_name"]` mostra a mensagem junto ao campo; Descartar volta aos valores salvos; sem `settings.manage`, campos com `aria-readonly`/desabilitados, sem os botões Salvar/Descartar/Restaurar e com o aviso "Somente administradores podem alterar as configurações globais."

### Implementation for User Story 2

- [X] T024 [US2] Adicionar `PUT /settings` em `backend/app/api/v1/settings.py` com `dependencies=[Depends(require(Permission.SETTINGS_MANAGE))]`, corpo `AppSettingsUpdate` e resposta `AppSettingsRead`; implementar `update(session, body)` em `backend/app/services/app_settings.py` (grava `instance_name` já normalizado e `new_project_auto_advance` como dict de `str → bool`, faz commit e devolve `effective(row)`; última gravação vale)
- [X] T025 [US2] Em `backend/app/services/projects.py` (`create_project`, linha ~35): ler `auto = (await app_settings.effective_for(session)).new_project_auto_advance` e criar `ColumnConfig(column=col, auto_advance=auto.get(col, False))` para cada `KanbanColumn`; não alterar a criação sob demanda de `ColumnConfig` (linha ~135, continua `auto_advance=False`); confirmar que T022 e `backend/tests/test_projects.py` passam
- [X] T026 [US2] Criar `frontend/src/components/settings/GlobalSettingsForm.tsx` no padrão de `ProjectSettingsForm`/`PipelineSettings.tsx`: recebe `settings: AppSettings`; estado local `instanceName`, `autoAdvance`, `fieldErrors`, `notice` (data-model.md → GlobalSettingsFormState); seção "Instância" com `label` "Nome da instância", `input` texto `maxLength={60}`, ajuda "Exibido na barra superior e no título das abas." ligada por `aria-describedby`; seção "Novos projetos" com o texto "Avanço automático padrão das colunas. Vale só para projetos criados depois; projetos existentes não mudam." e um `<input type="checkbox" role="switch">` com `<label>` por coluna avançável, usando os rótulos do Kanban (`COLUMN_LABELS`); `dirty` = `instanceName.trim() !== settings.instance_name` ou alguma coluna diferente; validação local 1–60 caracteres após `trim()`; botões "Descartar alterações" e "Salvar" desabilitados quando `!dirty` (Salvar também durante `isPending`); uma nova edição apaga a mensagem anterior
- [X] T027 [US2] Em `frontend/src/components/settings/GlobalSettingsForm.tsx`: mutation `updateSettings` com `{ instance_name: instanceName.trim(), new_project_auto_advance: autoAdvance }`; no sucesso, `queryClient.setQueryData(queryKeys.appSettings, resposta)`, reinicializar o estado com a resposta e mostrar "Alterações salvas" em `role="status"`; em erro 422, mapear `detail[].loc` para `fieldErrors`; em outros erros, mensagem em `role="alert"` mantendo os valores digitados; "Descartar alterações" restaura o estado a partir de `settings`
- [X] T028 [US2] Modo somente leitura em `frontend/src/components/settings/GlobalSettingsForm.tsx`: `const canEdit = usePermissions().can('settings.manage')`; sem permissão, `input` com `readOnly` + `aria-readonly="true"`, interruptores `disabled`, sem renderizar os botões, e aviso "Somente administradores podem alterar as configurações globais." (enquanto `/me` carrega, `can` devolve `false` → começa somente leitura)
- [X] T029 [US2] Em `frontend/src/pages/GlobalSettingsPage.tsx`: renderizar `<GlobalSettingsForm settings={data} />` só depois que `useAppSettings()` tiver dados (Edge Case "dados ainda carregando"); rodar `npm test`/`npm run typecheck` e confirmar que T023 passa

**Checkpoint**: US1 e US2 funcionam; valores salvos valem na hora na navbar/título e para novos projetos.

---

## Phase 5: User Story 3 - Restaurar valores padrão (Priority: P3)

**Goal**: Botão "Restaurar padrões" com confirmação, que volta o nome a seguir `AGENTIC_APP_NAME` e desliga todas as colunas.

**Independent Test**: Salvar valores, acionar "Restaurar padrões" → Cancelar não muda nada; Confirmar volta ao nome padrão e às colunas desligadas, mostra "Padrões restaurados" e persiste após recarregar (quickstart cenários 9–10).

### Tests for User Story 3 (write first, must fail)

- [X] T030 [P] [US3] Adicionar a `backend/tests/test_app_settings.py` o caso 9 e a parte de reset do caso 7: `POST /api/v1/settings/reset` como admin, depois de um `PUT`, devolve o nome do ambiente e todas as colunas `false`, e uma troca posterior de `AGENTIC_APP_NAME` é refletida no `GET` (o banco guarda `NULL`); `reset` por usuário comum e com lista de admins vazia → 403, valores inalterados
- [X] T031 [P] [US3] Adicionar a `frontend/src/components/settings/GlobalSettingsForm.test.tsx`: "Restaurar padrões" abre um diálogo de confirmação; Cancelar fecha sem chamar `resetSettings`; Confirmar chama `resetSettings`, reinicializa os campos com a resposta, atualiza o cache `appSettings` e mostra "Padrões restaurados" em `role="status"`; o botão não aparece no modo somente leitura

### Implementation for User Story 3

- [X] T032 [US3] Adicionar `POST /settings/reset` em `backend/app/api/v1/settings.py` (`require(Permission.SETTINGS_MANAGE)`, sem corpo, resposta `AppSettingsRead`) e `reset(session)` em `backend/app/services/app_settings.py` (grava `instance_name = None` e `new_project_auto_advance = {}`, commit, devolve `effective(row)`); confirmar que T030 passa
- [X] T033 [US3] Em `frontend/src/components/settings/GlobalSettingsForm.tsx`: botão "Restaurar padrões" no rodapé (à esquerda, só quando `canEdit`) que abre o `Modal` de `frontend/src/components/layout/Modal.tsx` com Cancelar/Confirmar; Confirmar dispara a mutation `resetSettings`, faz `setQueryData(queryKeys.appSettings, resposta)`, reinicializa o estado e mostra "Padrões restaurados"; erro em `role="alert"`; confirmar que T031 passa

**Checkpoint**: Todas as histórias funcionam de forma independente.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Governança, documentação e validação final.

- [X] T034 [P] Atualizar `specs/009-global-app-settings/adr-0006-global-app-settings.md` de **Proposed** para **Accepted** (constituição IV exige ADR para mudança de schema), conferindo que descreve a migração `0005` como implementada
- [X] T035 [P] Documentar em `backend/.env.example` a variável `AGENTIC_APP_NAME` (comentada, com o padrão "Agentic Dev Control Plane" e a nota de que o nome salvo em Configurações globais prevalece) e, em `README.md`, a página `/settings` e a permissão `settings.manage`
- [X] T036 Rodar a suíte completa: `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck && npm run lint` (se o script existir); tudo verde
- [X] T037 Executar os 14 cenários manuais de `specs/009-global-app-settings/quickstart.md` (incluindo o cenário 14, regressão de navegação FR-015) e registrar o resultado

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup; bloqueia todas as histórias.
- **US1 (Phase 3)**: depende só da Phase 2.
- **US2 (Phase 4)**: depende da Phase 2. A parte de backend (T022, T024, T025) não depende da US1. O formulário (T026–T029) entra na `GlobalSettingsPage` criada em T018, então precisa de T018/T019 prontos para ser visto no app (os testes de T023 rodam isolados).
- **US3 (Phase 5)**: backend (T030, T032) depende só da Phase 2; frontend (T031, T033) depende de T026 (o formulário existe).
- **Polish (Phase 6)**: depois das histórias desejadas.

### User Story Dependencies

- **US1 (P1)**: independente após a Phase 2.
- **US2 (P1)**: independente no backend; no frontend, usa a página da US1 como contêiner.
- **US3 (P3)**: estende o formulário da US2 no frontend; o endpoint é independente.

### Within Each User Story

- Testes primeiro, falhando.
- Backend: schema/serviço → endpoint → efeito em `create_project`.
- Frontend: hook/tipos → página/rota → componentes → integração.
- Tarefas no mesmo arquivo (`test_app_settings.py`, `settings.py`, `GlobalSettingsForm.tsx`) são sequenciais.

### Parallel Opportunities

- Phase 2: T002 ∥ T003 ∥ T004 ∥ T005 ∥ T006 ∥ T007 ∥ T010 ∥ T011 (todos em arquivos diferentes).
- Backend e frontend da Phase 2 podem andar em paralelo (T004–T009 vs. T010–T012).
- US1: T013 ∥ T014 ∥ T015, depois T016 ∥ T017.
- US2: T022 (backend) ∥ T023 (frontend); T024/T025 (backend) ∥ T026–T028 (frontend).
- US3: T030 ∥ T031; T032 ∥ T033.
- Polish: T034 ∥ T035.

---

## Parallel Example: Phase 2

```bash
Task: "Caso 12 da migração em backend/tests/test_migrations.py"
Task: "GET /settings casos 1, 2, 8, 11 em backend/tests/test_app_settings.py"
Task: "Migração backend/alembic/versions/0005_app_settings.py"
Task: "Modelo AppSettings em backend/app/models/app_settings.py"
Task: "Schemas em backend/app/schemas/app_settings.py"
Task: "Tipos AppSettings em frontend/src/types/api.ts"
Task: "getSettings/updateSettings/resetSettings em frontend/src/services/api.ts"
```

## Parallel Example: User Story 1

```bash
Task: "Testes de rota /settings em frontend/src/routes/AppRoutes.test.tsx"
Task: "Testes da navbar em frontend/src/components/layout/Navbar.test.tsx"
Task: "Testes do título em frontend/src/hooks/useDocumentTitle.test.tsx"
```

## Parallel Example: User Story 2

```bash
Task: "Casos 3–7 e 10 em backend/tests/test_app_settings.py"
Task: "Testes do formulário em frontend/src/components/settings/GlobalSettingsForm.test.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 (Setup) e Phase 2 (Foundational).
2. Phase 3 (US1): página `/settings`, botão na navbar, nome da instância na marca e no título.
3. **Parar e validar** com os cenários 1–3 do quickstart.

### Incremental Delivery

1. Setup + Foundational → `GET /settings` e hook prontos.
2. US1 → página acessível e nome da instância visível (MVP).
3. US2 → edição, salvamento, somente leitura e padrão de novos projetos (valor central; também P1, entregar logo em seguida).
4. US3 → restaurar padrões.
5. Polish → ADR aceito, documentação, suíte completa e quickstart.

### Parallel Team Strategy

- Pessoa A: backend (T004–T009, T022, T024, T025, T030, T032).
- Pessoa B: frontend (T010–T021, T023, T026–T029, T031, T033).

---

## Notes

- Decisão pendente do plano: o padrão do nome passa a ser "Agentic Dev Control Plane" (hoje a UI mostra "Agentic Dev" fixo). Para manter o nome curto, defina `AGENTIC_APP_NAME="Agentic Dev"` ou salve pela tela; os testes de `AppRoutes.test.tsx` usam mock e não dependem disso.
- `backend/tests/test_hosting.py` usa `<title>Agentic Dev</title>` do `index.html` estático e não é afetado.
- Commit após cada tarefa ou grupo lógico; pare em qualquer checkpoint para validar a história.
