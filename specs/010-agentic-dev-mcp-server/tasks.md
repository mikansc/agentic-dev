---

description: "Lista de tarefas da feature 010 — Servidor MCP do Agentic Dev"
---

# Tasks: Servidor MCP do Agentic Dev

**Input**: Documentos de design em `/specs/010-agentic-dev-mcp-server/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ (mcp-tools.md, tokens-api.md, ui-tokens.md), quickstart.md, adr-0007-personal-access-tokens.md

**Tests**: INCLUÍDOS. O Princípio V da constituição (Test-First) e o plano (R11) exigem pytest para todo endpoint
REST novo e para o middleware, testes de contrato/unidade/integração no `mcp-server` e Vitest no frontend.
Escreva cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário (US1–US4 da spec), para que cada uma seja
implementada e testada de forma independente.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence (US1, US2, US3, US4)
- Caminhos relativos à raiz do repositório: `backend/`, `frontend/src/`, `mcp-server/`

---

## Phase 1: Setup (infraestrutura compartilhada)

**Purpose**: criar o pacote `mcp-server/` e preparar o ambiente de testes.

- [X] T001 Criar o pacote `mcp-server/` no molde de `runner/`: `mcp-server/pyproject.toml` (nome `agentic-mcp`, build hatchling, Python `>=3.12`, deps `mcp` e `httpx`; grupo dev com `pytest`, `pytest-asyncio`, `mypy` e `agentic-backend` por caminho `../backend`; script `agentic-mcp = "agentic_mcp.cli:main"`), `mcp-server/agentic_mcp/__init__.py`, `mcp-server/agentic_mcp/tools/__init__.py` e `mcp-server/tests/{contract,unit,integration}/__init__.py`
- [X] T002 [P] Configurar mypy strict e pytest (`asyncio_mode = "auto"`, `testpaths = ["tests"]`) em `mcp-server/pyproject.toml`, seguindo as opções usadas em `runner/pyproject.toml`; gerar `mcp-server/uv.lock` com `uv lock`
- [X] T003 [P] Criar `mcp-server/tests/conftest.py` com fixtures compartilhadas: `mock_api` (um `httpx.MockTransport` que registra método, caminho e corpo de cada requisição e devolve respostas configuráveis) e `api_client` (um `ApiClient` apontando para o transporte mock)

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: o token de acesso pessoal (PAT) no backend e o núcleo do MCP (configuração, cliente HTTP,
tradução de erros, paginação, sanitizador e servidor FastMCP). Toda história depende disso.

**⚠️ CRITICAL**: nenhuma história começa antes do fim desta fase.

### Testes do backend (escrever primeiro e confirmar que falham)

- [X] T004 [P] Adicionar ao `backend/tests/test_migrations.py` o caso da migração `0006`: `upgrade` cria `personal_access_tokens` com `UNIQUE(token_hash)` e `INDEX(owner_username)`, e `downgrade` remove a tabela
- [X] T005 [P] Criar `backend/tests/test_personal_tokens.py` com os casos de [contracts/tokens-api.md](contracts/tokens-api.md): criar com escopo `read`/`write` e validade 30, 90 e `null` (`expires_at` correto); o valor começa com `agd_pat_` e só o hash fica no banco; `GET /api/v1/tokens` não devolve valor nem hash e lista só os tokens do usuário atual, do mais recente para o mais antigo; nome duplicado entre tokens ativos → 409 `conflict`, e o mesmo nome depois de revogar → 201; nome vazio, com mais de 100 caracteres, ou escopo/validade inválidos → 422; `DELETE` de token de outro usuário → 404; `DELETE` repetido → 204
- [X] T006 [P] Criar `backend/tests/test_token_auth.py`: Bearer válido → 200 em `GET /api/v1/projects`, e `GET /api/v1/me` mostra `auth_method="token"` e `token_scope`; Bearer revogado, expirado (relógio avançado), desconhecido ou mal formado → 401 `unauthenticated`, sem `WWW-Authenticate: Basic` e sem dados; token `read` faz `GET`, mas `POST …/stages/{phase}/approve` → 403 `token_read_only` e a fase continua não aprovada; token `write` de não-admin em `PUT /api/v1/settings` → 403 `forbidden`, de admin → 200; Bearer em `/api/v1/tokens`, `/ws/clients` e `/` → 401; com basic auth configurado, Basic continua funcionando e Bearer funciona sem Basic; `last_used_at` é preenchido e não é regravado em menos de 60 s

### Implementação do backend

- [X] T007 Criar o modelo `PersonalAccessToken` em `backend/app/models/personal_token.py` (campos e tipos de [data-model.md](data-model.md): `id` UUID, `owner_username` VARCHAR(200) indexado, `name` VARCHAR(100), `scope` via `str_enum` (`read|write`, novo enum `TokenScope` em `backend/app/models/enums.py`), `token_hash` CHAR(64) único, `token_prefix` VARCHAR(20), `expires_at`, `last_used_at` e `revoked_at` TIMESTAMPTZ nulos, mixin `Timestamps`) e registrá-lo em `backend/app/models/__init__.py`
- [X] T008 Criar a migração `backend/alembic/versions/0006_personal_access_tokens.py` (`down_revision` = `0005`) com a tabela, `UNIQUE(token_hash)` e `INDEX(owner_username)`, e o `downgrade` correspondente (depende de T007)
- [X] T009 [P] Adicionar `PAT_PREFIX = "agd_pat_"` e `generate_personal_token() -> tuple[str, str, str]` (valor `agd_pat_` + `secrets.token_urlsafe(32)`, hash via o `hash_token` existente e prefixo de exibição com o prefixo fixo e os 6 primeiros caracteres aleatórios) em `backend/app/core/security.py`
- [X] T010 [P] Criar os schemas `PersonalTokenCreate` (`name` 1–100 com strip, `scope: Literal["read","write"]`, `expires_in_days: Literal[30, 90] | None = 30`, `extra="forbid"`), `PersonalTokenRead` (`id, name, scope, token_prefix, created_at, expires_at, last_used_at, revoked_at` e `state` derivado: `revoked | expired | active`) e `PersonalTokenIssued(PersonalTokenRead)` com `token: str` em `backend/app/schemas/personal_token.py`
- [X] T011 Criar `backend/app/services/personal_tokens.py` com `issue(session, owner, data)` (gera o valor e recusa com `conflict` um nome repetido entre os tokens ativos do dono), `list_for(session, owner)`, `revoke(session, owner, token_id)` (idempotente; `not_found` quando o token não existe ou é de outro dono), `authenticate(session, raw)` (busca pelo hash e devolve o token só se estiver ativo) e `touch_last_used(session, token)` (grava só quando `last_used_at` é nulo ou tem mais de 60 s), usando os `DomainError` de `backend/app/services/errors.py` (depende de T007, T009, T010)
- [X] T012 Adicionar `auth_method: str = "basic"` e `token_scope: str | None = None` a `CurrentUser` em `backend/app/core/current_user.py`, lendo de `request.state`, e os mesmos campos (`auth_method: Literal["basic","local","token"]`, `token_scope: Literal["read","write"] | None`) a `MeRead` em `backend/app/schemas/me.py`; expô-los em `backend/app/api/v1/me.py`
- [X] T013 Criar `backend/app/core/auth.py` com `AuthMiddleware`, que substitui `BasicAuthMiddleware`: (1) `Bearer agd_pat_…` só é aceito em `/api/v1/*`, exceto `/api/v1/tokens*`; usa `personal_tokens.authenticate` e recusa com 401 `{"detail":"Invalid or expired access token","code":"unauthenticated"}`, sem `WWW-Authenticate`, ou com 403 `{"detail":"This access token is read-only","code":"token_read_only"}` para token `read` em método diferente de `GET`/`HEAD`/`OPTIONS`; se aceito, grava `state.username`, `state.auth_method="token"` e `state.token_scope` e chama `touch_last_used`; (2) Bearer em qualquer outro caminho (SPA, `/ws/clients`, `/api/v1/tokens*`) → 401; (3) sem Bearer, mantém exatamente a lógica atual de `basic_auth.py` (Basic quando configurado, com `auth_method="basic"`; usuário local, com `auth_method="local"`, caso contrário); (4) `/health` e `/ws/runners` continuam isentos. Mover a lógica Basic para cá e remover `backend/app/core/basic_auth.py` (depende de T011, T012)
- [X] T014 Criar o router `backend/app/api/v1/tokens.py` com `GET /tokens` (lista do usuário atual), `POST /tokens` (201 com `PersonalTokenIssued`) e `DELETE /tokens/{id}` (204), todos usando `CurrentUser.username` como dono (depende de T011)
- [X] T015 Em `backend/app/main.py`, instalar `AuthMiddleware` sempre (com ou sem basic auth configurado), no lugar de `BasicAuthMiddleware`, e incluir `tokens.router` em `/api/v1`; ajustar o import do middleware em `backend/tests/test_hosting.py` (depende de T013, T014)
- [X] T016 Rodar `pytest` e `mypy --strict` em `backend/` e confirmar que T004–T006 passam e que o restante da suíte continua verde (depende de T008, T015)

### Testes do núcleo do MCP (escrever primeiro e confirmar que falham)

- [X] T017 [P] Criar `mcp-server/tests/unit/test_client.py`: 401 → `nao_autenticado`; 403 → `sem_permissao` (inclusive `code=token_read_only`); 404 → `nao_encontrado`; 409 → `conflito`, mantendo o `code` do backend (`runner_offline`, `phases_locked`, `phases_changed`, `job_running`); 422 → `validacao`, com `detalhes.campos=[{campo, regra}]`; 5xx, falha de conexão e timeout → `indisponivel`; o texto do erro é `"<categoria>: <mensagem>"` seguido do JSON `{categoria, code, status, detalhes}` e repassa a mensagem do backend sem alteração; o header `Authorization: Bearer <token>` é enviado; com `AGENTIC_MCP_URL` ou `AGENTIC_MCP_TOKEN` ausentes, toda chamada responde `nao_autenticado` dizendo qual variável configurar
- [X] T018 [P] Criar `mcp-server/tests/unit/test_results.py`: `paginate(items, limit, offset)` devolve `{items, total, offset, limit, next_offset}`, com `next_offset=null` no fim, limite padrão 50, máximo 200 e mínimo 1 (logs: padrão 200, máximo 2000); `truncate_text` corta em 20.000 caracteres e marca `truncated: true`; `sanitize` remove recursivamente `runner_token`, `runner_token_prefix`, `token` e `token_hash` de dicionários e listas aninhados

### Implementação do núcleo do MCP

- [X] T019 [P] Criar `mcp-server/agentic_mcp/config.py` com `Settings` (lido de `AGENTIC_MCP_URL`, `AGENTIC_MCP_TOKEN` e `AGENTIC_MCP_TIMEOUT`, padrão 15 s), sem falhar quando algo estiver ausente: guarda a lista do que falta para o erro `nao_autenticado`
- [X] T020 [P] Criar `mcp-server/agentic_mcp/results.py` com `paginate`, `truncate_text`/`truncate_fields` (campos `chunk`, `content` e `response`, com instrução de como obter o restante) e `sanitize` (R10)
- [X] T021 Criar `mcp-server/agentic_mcp/client.py` com `ApiClient` (`httpx.AsyncClient`, base `<URL>/api/v1`, `Authorization: Bearer`, timeout configurável e métodos `get/post/put/patch/delete` que omitem parâmetros `None`), a exceção `ToolError(categoria, mensagem, code, status, detalhes)` e a tradução de status e falhas em categorias (R9). Toda resposta passa por `sanitize`. Os logs vão para `logging` no stderr e nunca incluem o token (depende de T019, T020)
- [X] T022 Criar `mcp-server/agentic_mcp/server.py` com `FastMCP("agentic-dev", instructions=...)` (texto de `instructions` de [contracts/mcp-tools.md](contracts/mcp-tools.md)), um helper `run_tool` que converte `ToolError` em resultado `isError: true` com o texto do R9, e a função `build_server(client: ApiClient | None = None)` que registra os módulos de `agentic_mcp/tools/` (depende de T021)
- [X] T023 Criar `mcp-server/agentic_mcp/cli.py` (`main()` → `build_server().run("stdio")`, com logging configurado no stderr) e `mcp-server/agentic_mcp/__main__.py` (chama `main`), para que `uv run agentic-mcp` e `python -m agentic_mcp` iniciem o servidor por stdio (depende de T022)
- [X] T024 Criar `mcp-server/tests/integration/conftest.py` com a fixture `mcp_session`: sobe o app FastAPI real do backend (SQLite, como em `backend/tests/conftest.py`), emite PATs `read` e `write` por `personal_tokens.issue`, liga o `ApiClient` ao app por `httpx.ASGITransport` e abre uma sessão MCP em memória (`mcp.shared.memory.create_connected_server_and_client_session`) contra `build_server(client)` (depende de T016, T022)

**Checkpoint**: PAT funcionando na API e servidor MCP vazio que inicia por stdio. As histórias podem começar.

---

## Phase 3: User Story 1 - Consultar o estado do Agentic Dev pelo assistente (Priority: P1) 🎯 MVP

**Goal**: o assistente lê projetos, entregas (ativas e arquivadas), fases, relatório, Kanban, cards, execuções,
logs, agentes, pipelines, lista de fases e configurações globais pelas 17 operações de leitura. O usuário gera
o token na nova página `/tokens`.

**Independent Test**: gerar um token em `/tokens`, conectar um cliente MCP, listar projetos e entregas, abrir uma
entrega e o Kanban, e conferir que os dados batem com a interface web. Com um token "somente leitura", aprovar
uma fase é recusado com `sem_permissao` e as consultas continuam funcionando.

### Testes da User Story 1 (escrever primeiro e confirmar que falham)

- [X] T025 [P] [US1] Criar `mcp-server/tests/contract/test_tools.py` com os testes gerais do catálogo: `list_tools` devolve exatamente os nomes de [contracts/mcp-tools.md](contracts/mcp-tools.md), por enquanto limitado à seção "Leitura" (a lista é ampliada a cada história); cada operação tem `description` não vazia em português, todo parâmetro tem `description` e as leituras têm `readOnlyHint: true`; não existem `delete_delivery`, `unarchive_delivery`, `rotate_runner_token` nem `delete_project`. Para cada uma das 17 leituras, conferir o método e o caminho HTTP gerados (`mock_api`)
- [X] T026 [P] [US1] Criar `mcp-server/tests/integration/test_flows.py::test_us1_*` com os cenários de aceitação 1–5 da US1: listar operações; entregas ativas por padrão e arquivadas com `archived=true`; `list_card_runs` com três execuções em ordem cronológica (agente, status, resposta e avisos); projeto inexistente → `nao_encontrado`; token `read` em `approve_phase` (chamada direta ao `ApiClient`, porque a operação só chega na US2) → `sem_permissao/token_read_only`, sem alteração
- [X] T027 [P] [US1] Criar `frontend/src/pages/TokensPage.test.tsx` (Vitest + Testing Library): a lista mostra os estados Ativo/Expirado/Revogado, "Nunca" e "Nunca usado"; gerar exige escolher o escopo; validade padrão de 30 dias; o valor aparece uma única vez e some ao fechar o diálogo; revogar chama `DELETE` e atualiza a lista. Em `frontend/src/components/layout/Navbar.test.tsx`, conferir que o botão "Tokens de acesso" aponta para `/tokens`

### Implementação da User Story 1: operações MCP de leitura

- [X] T028 [US1] Criar `mcp-server/agentic_mcp/tools/read.py` com a função `register(mcp, client)` e as operações de projeto e usuário, todas com `readOnlyHint=True`, parâmetros com `pydantic.Field(description=...)` e descrições em português que dizem quando usar a operação: `get_current_user` (`GET /me`), `list_projects` (`GET /projects`, paginado, devolvendo `id, name, description, repo_url, default_branch, runner_online`), `get_project` (`GET /projects/{id}`) e `get_global_settings` (`GET /settings`)
- [X] T029 [US1] Adicionar a `mcp-server/agentic_mcp/tools/read.py` as operações de entrega: `list_deliveries` (`archived=false` → `GET /projects/{id}/deliveries`; `true` → `…/deliveries/archived`, paginado), `get_delivery` (com o conteúdo das fases truncado), `get_delivery_report` (`GET …/report`) e `list_phase_runs` (`GET …/stages/{phase}/runs`, paginado)
- [X] T030 [US1] Adicionar a `mcp-server/agentic_mcp/tools/read.py` as operações de Kanban e card: `get_kanban_board` (`GET /projects/{id}/board[?delivery_id=]`, com filtro `column` aplicado no MCP e ordenação por coluna e posição), `list_delivery_cards` (`GET /deliveries/{id}/cards`, `include_archived=true` por padrão, com filtro no MCP), `get_card`, `list_card_runs` (inverte a ordem da API para ficar cronológica e trunca `response`) e `get_card_logs` (`GET /cards/{id}/logs?limit=2000[&job_id=]`, paginação padrão de 200 linhas e máximo de 2000, `older_available: true` quando a API devolve 2000 linhas, e `chunk` truncado)
- [X] T031 [US1] Adicionar a `mcp-server/agentic_mcp/tools/read.py` as operações de configuração: `list_agents` (paginado), `get_agent` (com `prompt` e usos), `get_pipeline` (pipelines de fases e colunas com `auto_advance`) e `get_phases` (`version, editable, active_deliveries, phases[]`); registrar `read.register` em `build_server` em `mcp-server/agentic_mcp/server.py`

### Implementação da User Story 1: página de tokens no frontend

- [X] T032 [P] [US1] Adicionar os tipos `TokenScope`, `TokenState`, `PersonalToken` e `PersonalTokenIssued` em `frontend/src/types/api.ts`, e `listTokens`, `createToken` e `revokeToken` em `frontend/src/services/api.ts`; adicionar `auth_method` e `token_scope` ao tipo de `/me`
- [X] T033 [P] [US1] Adicionar `TOKENS_PATH = "/tokens"` e `TOKENS_LABEL = "Tokens de acesso"` em `frontend/src/routes/paths.ts`
- [X] T034 [US1] Criar `frontend/src/hooks/useTokens.ts` com React Query (`['tokens']`): `useTokens`, `useCreateToken` e `useRevokeToken`, que invalidam `['tokens']` (depende de T032)
- [X] T035 [P] [US1] Criar `frontend/src/components/tokens/TokenList.tsx`: tabela com Nome, Escopo ("Somente leitura" / "Leitura e escrita"), Prefixo (`agd_pat_Xk3f9Q…`), Criado em, Expira em ("Nunca"), Último uso ("Nunca usado") e Estado (badge Ativo/Expirado/Revogado); ação Revogar para tokens ativos e expirados; estado vazio "Nenhum token gerado.". Usar apenas styled-components
- [X] T036 [P] [US1] Criar `frontend/src/components/tokens/CreateTokenDialog.tsx` sobre o `Modal` existente: Nome (obrigatório, máx. 100), escopo em rádio sem padrão, validade em select ("30 dias" pré-selecionado / "90 dias" / "Sem expiração" → `null`) e erros 422/409 exibidos no campo
- [X] T037 [P] [US1] Criar `frontend/src/components/tokens/TokenRevealDialog.tsx` (valor em campo somente leitura, botão Copiar e o aviso "Copie agora: este valor não será exibido de novo.") e `frontend/src/components/tokens/RevokeTokenDialog.tsx` ("Revogar o token <nome>? Clientes que usam este token perdem o acesso imediatamente." com Cancelar/Revogar)
- [X] T038 [US1] Criar `frontend/src/pages/TokensPage.tsx`: cabeçalho "Tokens de acesso", texto sobre o MCP e o README, botão Gerar token, `TokenList` e os três diálogos; título da aba via `useDocumentTitle` ("Tokens de acesso · <instância>") (depende de T034–T037)
- [X] T039 [US1] Registrar a rota `/tokens` dentro do `AppShell` em `frontend/src/routes/AppRoutes.tsx` e adicionar em `frontend/src/components/layout/Navbar.tsx` o botão com ícone `KeyRound` (lucide-react) e `aria-label="Tokens de acesso"`, ao lado da engrenagem (depende de T033, T038)
- [X] T040 [US1] Rodar `pytest` e `mypy --strict` em `mcp-server/`, e `npm run test`, `npm run lint` e `npm run build` em `frontend/`, e confirmar que T025–T027 passam (depende de T031, T039)

**Checkpoint**: US1 funcional. O MVP de leitura pode ser demonstrado de ponta a ponta.

---

## Phase 4: User Story 2 - Conduzir uma entrega pelas fases (Priority: P1)

**Goal**: criar entrega, gravar o conteúdo da fase, aprovar, avançar, rodar o pipeline da fase, arquivar (com
confirmação) e criar cards, tudo pelo MCP.

**Independent Test**: pelo MCP, criar uma entrega, gravar o conteúdo de Discovery, aprovar e avançar; na
interface web, a entrega está na fase seguinte com o conteúdo gravado.

### Testes da User Story 2 (escrever primeiro e confirmar que falham)

- [X] T041 [P] [US2] Ampliar `mcp-server/tests/contract/test_tools.py` com as 7 operações da seção "Condução da entrega": nomes no catálogo, `archive_delivery` com `destructiveHint: true`, e método, caminho e corpo HTTP de cada uma; `archive_delivery` sem `confirm=true` → `validacao`, sem nenhuma requisição à API
- [X] T042 [P] [US2] Adicionar a `mcp-server/tests/integration/test_flows.py` os cenários `test_us2_*` 1–4: a entrega criada nasce na primeira fase do projeto; gravar, aprovar e avançar Discovery leva à fase seguinte, com o conteúdo no relatório; avançar sem aprovar devolve a mesma mensagem do backend; sair da Lista de Tarefas com cinco tarefas cria cinco cards no Backlog. Incluir também: `archive_delivery` com `confirm=true` arquiva, e escrita em entrega arquivada é recusada

### Implementação da User Story 2

- [X] T043 [US2] Criar `mcp-server/agentic_mcp/tools/deliveries.py` com `register(mcp, client)` e as operações `create_delivery` (`POST /projects/{id}/deliveries`, `title` 1–300, `objective` opcional), `update_phase_content` (`PUT …/stages/{phase}`; a descrição explica que `phase` vem de `get_phases` e que, na Lista de Tarefas, o conteúdo vira cards ao avançar), `approve_phase` (`POST …/stages/{phase}/approve`) e `advance_delivery` (`POST …/advance`; a descrição avisa que exige a fase atual aprovada e que, ao sair da Lista de Tarefas, cria os cards)
- [X] T044 [US2] Adicionar a `mcp-server/agentic_mcp/tools/deliveries.py` as operações `run_phase_pipeline` (`POST …/stages/{phase}/run`; documenta `conflito/runner_offline`), `archive_delivery` (`destructiveHint=True`, parâmetros `reason` e `confirm: bool = False`; sem confirmação, levanta `ToolError("validacao", "arquivar é permanente; confirme com confirm=true após verificar com o usuário")` antes de chamar a API; com confirmação, `POST …/archive`) e `create_card` (`POST /deliveries/{id}/cards`; a descrição explica a diferença entre um card avulso e os cards criados por `advance_delivery`). Registrar `deliveries.register` em `mcp-server/agentic_mcp/server.py`
- [X] T045 [US2] Rodar `pytest` e `mypy --strict` em `mcp-server/` e confirmar que T041–T042 passam

**Checkpoint**: US1 e US2 funcionam, e uma entrega vai da criação aos cards no Kanban só pelo assistente (SC-003).

---

## Phase 5: User Story 3 - Operar o Kanban (Priority: P2)

**Goal**: mover cards (disparando os agentes da coluna), reexecutar, cancelar e arquivar cards pelo MCP.

**Independent Test**: com o runner conectado, mover pelo MCP um card de To Do para Doing; os agentes de Doing são
disparados e a interface web mostra a mudança em tempo real.

### Testes da User Story 3 (escrever primeiro e confirmar que falham)

- [X] T046 [P] [US3] Ampliar `mcp-server/tests/contract/test_tools.py` com as 4 operações da seção "Kanban": método, caminho e corpo HTTP (`move_card` envia `column`, `position` quando informado e `force`); `column` aceita só `backlog|todo|doing|review|staging|production`
- [X] T047 [P] [US3] Adicionar a `mcp-server/tests/integration/test_flows.py` os cenários `test_us3_*`: `move_card` muda a coluna e passa pelo `orchestrator.trigger_column` (verificado com o mesmo stub de runner/`ConnectionManager` usado em `backend/tests/`, incluindo o broadcast para os clientes web); `retry_card` cria uma nova execução no histórico; `cancel_card` marca a execução como cancelada; sem runner, mover para uma coluna com agentes devolve a mesma resposta da web (`conflito/runner_offline` ou o equivalente atual); `move_card` com execução em andamento → `conflito/job_running`, e `force=true` interrompe a execução

### Implementação da User Story 3

- [X] T048 [US3] Criar `mcp-server/agentic_mcp/tools/kanban.py` com `register(mcp, client)` e as operações `move_card` (`POST /cards/{id}/move`, `column` como `Literal[...]`, `position` opcional, `force=False`; a descrição explica que dispara os agentes da coluna e quando usar `force`), `retry_card` (`POST /cards/{id}/retry`), `cancel_card` (`POST /cards/{id}/cancel`) e `archive_card` (`POST /cards/{id}/archive`, só para cards em Production). Registrar `kanban.register` em `mcp-server/agentic_mcp/server.py`
- [X] T049 [US3] Rodar `pytest` e `mypy --strict` em `mcp-server/` e confirmar que T046–T047 passam

**Checkpoint**: US1, US2 e US3 funcionam de forma independente.

---

## Phase 6: User Story 4 - Configurar projetos, agentes e pipelines (Priority: P3)

**Goal**: criar e editar projeto, cadastrar, editar e excluir agentes (com confirmação), definir pipelines,
alternar o avanço automático e editar a lista de fases pelo MCP.

**Independent Test**: pelo MCP, cadastrar um agente e colocá-lo no pipeline da coluna Review; conferir na aba
Pipelines da interface web.

### Testes da User Story 4 (escrever primeiro e confirmar que falham)

- [X] T050 [P] [US4] Ampliar `mcp-server/tests/contract/test_tools.py` com as 8 operações da seção "Configuração", fechando o catálogo em exatamente 36 operações: método, caminho e corpo HTTP; `delete_agent` com `destructiveHint: true`, e sem `confirm=true` → `validacao`, sem requisição; a resposta de `create_project` não contém `runner_token` nem `runner_token_prefix` e orienta a gerar o token na aba Runner
- [X] T051 [P] [US4] Adicionar a `mcp-server/tests/integration/test_flows.py` os cenários `test_us4_*`: `create_agent` aparece no catálogo com os mesmos valores, e `set_pipeline` o coloca na coluna Review; `update_phases` com entregas ativas → `conflito/phases_locked`; `update_phases` com `version` desatualizada → `conflito/phases_changed`; nome de fase com mais de 60 caracteres → `validacao`, com o campo; `delete_agent` de um agente em uso → `conflito` com `usages`; uma configuração restrita a admin, feita com o token de um não-admin, é recusada como `sem_permissao`

### Implementação da User Story 4

- [X] T052 [US4] Criar `mcp-server/agentic_mcp/tools/config.py` com `register(mcp, client)` e as operações `create_project` (`POST /projects`; `repo_url` do GitHub, `default_branch="main"`; acrescenta à resposta a orientação sobre a aba Runner), `update_project` (`PATCH /projects/{id}`, só os campos enviados), `create_agent` (`POST /projects/{id}/agents`; `name`, `prompt`, `description?`, `model?`, `skills?`, `command?`, `can_write=False`), `update_agent` (`PATCH /projects/{p}/agents/{a}`) e `delete_agent` (`destructiveHint=True`, `confirm: bool = False`; sem confirmação, `ToolError("validacao", "confirme com confirm=true após verificar com o usuário")` sem chamar a API; com confirmação, `DELETE /projects/{p}/agents/{a}`)
- [X] T053 [US4] Adicionar a `mcp-server/agentic_mcp/tools/config.py` as operações `set_pipeline` (`PUT /projects/{id}/pipeline` com `phases?: {phase_key: [{agent_id, chain_previous?}]}` e `columns?: {column: {steps, auto_advance?}}`; a descrição avisa que substitui só o que for enviado), `set_column_auto_advance` (`PUT /projects/{id}/columns/{c}/auto-advance`) e `update_phases` (`PUT /projects/{id}/phases` com `version` e a lista completa e ordenada `[{key?, name (1–60)}]`; a descrição explica `phases_locked` e `phases_changed`). Registrar `config.register` em `mcp-server/agentic_mcp/server.py`
- [X] T054 [US4] Rodar `pytest` e `mypy --strict` em `mcp-server/` e confirmar que T050–T051 passam

**Checkpoint**: as quatro histórias funcionam e as 36 operações estão no catálogo (SC-002).

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: documentação, CI, desempenho e validação final.

- [X] T055 [P] Adicionar ao `README.md` a seção "Servidor MCP" (FR-014, SC-001): o que é; como gerar o token em `/tokens` (escopos e validade); instalação com `uvx --from "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server" agentic-mcp`; exemplo `claude mcp add agentic-dev -e AGENTIC_MCP_URL=… -e AGENTIC_MCP_TOKEN=… -- uvx --from … agentic-mcp`; exemplos de JSON para Claude Desktop e Cursor; as variáveis `AGENTIC_MCP_URL`, `AGENTIC_MCP_TOKEN` e `AGENTIC_MCP_TIMEOUT`; a lista resumida das operações; e o que fica fora da v1 (excluir entrega ou projeto, desarquivar, token do runner)
- [X] T056 [P] Criar `mcp-server/README.md` com o desenvolvimento local (`uv sync`, `uv run pytest`, `uv run mypy`), um teste manual com `npx @modelcontextprotocol/inspector uv run agentic-mcp`, e um link para a seção do README principal
- [X] T057 [P] Se o repositório tiver CI (ou scripts de verificação na raiz, como um `Makefile`), incluir o `mcp-server` (`uv sync`, `pytest`, `mypy --strict`) junto de `backend` e `runner`; se não houver, registrar os comandos em `mcp-server/README.md`
- [X] T058 Adicionar a `mcp-server/tests/integration/test_flows.py` um teste de desempenho (SC-005): projeto com 50 entregas e 500 cards no SQLite; `list_deliveries`, `get_kanban_board` e `list_delivery_cards` respondem em menos de 2 s e paginam corretamente (`next_offset`)
- [X] T059 Revisão de segurança: confirmar que nenhum log do `mcp-server` (stderr) nem nenhuma resposta MCP contém o PAT ou o `runner_token` (teste em `mcp-server/tests/unit/test_client.py` que captura os logs); confirmar que nada além do protocolo é escrito no stdout; confirmar que o 401 de Bearer não envia `WWW-Authenticate`
- [X] T060 Rodar o roteiro de [quickstart.md](quickstart.md) contra o backend local (gerar o token na interface, conectar o Claude Code e executar US1–US4) e anotar no próprio `quickstart.md` qualquer passo que tenha mudado
- [X] T061 Rodar as suítes completas (`backend`: pytest e mypy strict; `mcp-server`: pytest e mypy strict; `frontend`: test, lint e build) e corrigir as regressões

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup e **bloqueia todas as histórias**. Dentro da fase, o backend
  (T004–T016) e o núcleo do MCP (T017–T023) podem andar em paralelo. T024 (fixture de integração) precisa dos
  dois.
- **US1 (Phase 3)**: depende da Phase 2. É o MVP.
- **US2 (Phase 4)**, **US3 (Phase 5)** e **US4 (Phase 6)**: dependem só da Phase 2. Cada uma cria o próprio
  módulo em `agentic_mcp/tools/`, então podem ser feitas em paralelo. A única edição compartilhada é a linha de
  registro em `server.py` e a lista de nomes em `tests/contract/test_tools.py`, que são pequenas e fáceis de
  mesclar.
- **Polish (Phase 7)**: depende das histórias desejadas.

### User Story Dependencies

- **US1 (P1)**: nenhuma dependência de outra história. Inclui a página `/tokens`, que é o caminho normal para obter
  o token.
- **US2 (P1)**: independente no código. Para o teste manual, usa `get_delivery`/`get_phases` da US1 para obter IDs
  e chaves de fase, mas os testes de integração criam os dados direto pela API.
- **US3 (P2)**: independente no código. Os cenários pressupõem uma entrega com cards, criada nos testes pela
  fixture.
- **US4 (P3)**: independente.

### Within Each User Story

- Testes primeiro, confirmando que falham (Princípio V).
- Backend: modelo → migração → service → middleware/router → `main.py`.
- MCP: `config`/`results` → `client` → `server` → `tools/*`.
- Frontend: tipos/API → hook → componentes → página → rota/navbar.

### Parallel Opportunities

- Phase 1: T002 e T003.
- Phase 2: T004, T005, T006, T017 e T018 (testes); T009, T010, T019 e T020 (implementação); toda a trilha do backend
  em paralelo com a do MCP.
- US1: T025, T026 e T027; no frontend, T032, T033, T035, T036 e T037; a trilha do frontend (T032–T039) em
  paralelo com a do MCP (T028–T031).
- US2, US3 e US4 podem ser feitas ao mesmo tempo por pessoas diferentes, depois da Phase 2.
- Polish: T055, T056 e T057.

---

## Parallel Example: Phase 2 (Foundational)

```bash
# Testes primeiro, todos ao mesmo tempo:
Task: "T004 Caso da migração 0006 em backend/tests/test_migrations.py"
Task: "T005 Testes de /api/v1/tokens em backend/tests/test_personal_tokens.py"
Task: "T006 Testes do AuthMiddleware em backend/tests/test_token_auth.py"
Task: "T017 Testes de tradução de erros em mcp-server/tests/unit/test_client.py"
Task: "T018 Testes de paginação/sanitizador em mcp-server/tests/unit/test_results.py"

# Implementações sem dependência entre si:
Task: "T009 generate_personal_token em backend/app/core/security.py"
Task: "T010 Schemas em backend/app/schemas/personal_token.py"
Task: "T019 Settings em mcp-server/agentic_mcp/config.py"
Task: "T020 paginate/truncate/sanitize em mcp-server/agentic_mcp/results.py"
```

## Parallel Example: User Story 1

```bash
# Testes:
Task: "T025 Testes de contrato das leituras em mcp-server/tests/contract/test_tools.py"
Task: "T026 Cenários US1 em mcp-server/tests/integration/test_flows.py"
Task: "T027 Testes da TokensPage em frontend/src/pages/TokensPage.test.tsx"

# Componentes do frontend:
Task: "T035 TokenList em frontend/src/components/tokens/TokenList.tsx"
Task: "T036 CreateTokenDialog em frontend/src/components/tokens/CreateTokenDialog.tsx"
Task: "T037 TokenRevealDialog e RevokeTokenDialog em frontend/src/components/tokens/"
```

## Parallel Example: US2 + US3 + US4

```bash
# Depois da Phase 2, uma pessoa por história:
Task: "T043–T044 mcp-server/agentic_mcp/tools/deliveries.py"
Task: "T048 mcp-server/agentic_mcp/tools/kanban.py"
Task: "T052–T053 mcp-server/agentic_mcp/tools/config.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup.
2. Phase 2: Foundational (PAT no backend e núcleo do MCP). **Bloqueia todo o resto.**
3. Phase 3: US1 (17 leituras e a página `/tokens`).
4. **PARAR E VALIDAR**: gerar o token, conectar o Claude Code e conferir as leituras e a recusa de escrita com um
   token `read`.
5. Fazer o deploy do backend e do frontend (a migração `0006` roda no deploy) e publicar o `mcp-server` no
   repositório para o `uvx`.

### Incremental Delivery

1. Setup + Foundational → API aceita PAT.
2. US1 → leitura completa pelo assistente (MVP).
3. US2 → a entrega vai da criação até os cards no Kanban pelo assistente (SC-003).
4. US3 → o ciclo do Kanban fica completo.
5. US4 → configuração completa e catálogo com 36 operações.
6. Polish → README, CI, desempenho e quickstart.

### Parallel Team Strategy

1. A equipe toda faz Setup e Foundational (uma pessoa no backend, outra no núcleo do MCP).
2. Depois: A faz US1 (MCP), B faz US1 (frontend `/tokens`), C faz US2 e D faz US3/US4.

---

## Notes

- [P] = arquivos diferentes, sem dependências pendentes.
- O MCP **não** reimplementa regras de negócio: qualquer recusa (fase não aprovada, fases bloqueadas, runner
  offline) vem da API e é repassada sem alteração. As únicas regras próprias são confirmação, paginação,
  truncamento, sanitizador e tradução de erros.
- Não criar `delete_delivery`, `unarchive_delivery`, `delete_project`, nem operações para o token do runner ou para a
  lista de administradores (fora da v1).
- O stdout do `agentic-mcp` é exclusivo do protocolo stdio. Use `logging` no stderr.
- Fazer commit após cada tarefa ou grupo lógico, e parar em cada checkpoint para validar a história.
