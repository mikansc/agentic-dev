---
description: "Task list for feature 034 — Recuperação e Normalização de Saídas Estruturadas Multi-Provedor"
---

# Tasks: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

**Input**: Design documents from `/specs/034-structured-output-recovery/`

**Prerequisites**: [plan.md](plan.md) (required), [spec.md](spec.md) (required for user stories), [research.md](research.md) (`R1`–`R12`), [data-model.md](data-model.md), [contracts/rest-api.md](contracts/rest-api.md), [contracts/runner-protocol.md](contracts/runner-protocol.md), [contracts/ui.md](contracts/ui.md), [quickstart.md](quickstart.md)

**Tests**: Incluídos conforme Constituição v2.0.0 (Princípio V: *Test-First & Real-Time Observability*) e [plan.md](plan.md). Em cada história de usuário, escreva os testes primeiro e valide que falham antes da implementação.

**Organization**: Tarefas organizadas por história de usuário (`US1` e `US2` com prioridade `P1`, `US3` com `P2` e `US4` com `P3`) para permitir entrega e validação independentes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode executar em paralelo (arquivos distintos, sem dependência de tarefa pendente na fase)
- **[Story]**: História de usuário correspondente (`[US1]`, `[US2]`, `[US3]`, `[US4]`) — presente apenas nas fases de histórias de usuário
- Todas as descrições incluem caminhos exatos de arquivos do repositório

## Path Conventions

- **Backend**: `backend/pyproject.toml`, `backend/alembic/versions/`, `backend/app/`, `backend/tests/`
- **Runner**: `runner/agentic_runner/`, `runner/tests/`
- **Frontend**: `frontend/src/`
- **MCP Server**: `mcp-server/agentic_mcp/`, `mcp-server/tests/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Adicionar as dependências multi-provedor do `backend` sem tocar nas dependências enxutas do `runner`.

- [X] T001 Adicionar `instructor` e `litellm` às dependências de produção em `backend/pyproject.toml` e atualizar o lockfile (`cd backend && uv lock && uv sync`), mantendo `runner/pyproject.toml` inalterado (`RNF-04`)
- [X] T002 [P] Atualizar tipos base compartilhados no frontend em `frontend/src/types/api.ts` adicionando `ProviderKind` (`'anthropic' | 'openai' | 'gemini' | 'deepseek' | 'openrouter' | 'ollama' | 'openai_compatible'`), `ModelHarness` (`'claude' | 'litellm'`), `InstructorMode` (`'auto' | 'tools' | 'json' | 'md_json'`), estendendo `UsageSource` com `'backend'` e adicionando os tipos `StructuredOutputTestRequest` e `StructuredOutputTestResult` conforme `contracts/rest-api.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Esquema de banco (`0030`), enums centrais, gravação de `UsageRecord` da plataforma e serviço núcleo `structured_output.py` — pré-requisitos compartilhados por `US1`, `US2`, `US3` e `US4`.

**⚠️ CRITICAL**: Nenhuma história de usuário deve iniciar antes da conclusão desta fase.

- [X] T003 Estender `backend/app/models/enums.py` com `ProviderKind` (7 opções + conjuntos `CLOUD_DEFAULT_URL_PROVIDERS` e `REQUIRED_URL_PROVIDERS`), `ModelHarness` (`CLAUDE = "claude"`, `LITELLM = "litellm"`), `InstructorMode` (`AUTO`, `TOOLS`, `JSON`, `MD_JSON`) e `UsageSource.BACKEND = "backend"`, reexportando-os em `backend/app/models/__init__.py`
- [X] T004 [P] Atualizar os modelos SQLAlchemy em `backend/app/models/provider_profile.py` (`provider: Mapped[str]` com default `"anthropic"` e `base_url: Mapped[str | None]` nullable), `backend/app/models/model_catalog.py` (`instructor_mode: Mapped[str]` com default `"auto"`), `backend/app/models/app_settings.py` (`structured_output_model_id: Mapped[uuid.UUID | None]` com `ForeignKey("model_catalog.id", ondelete="SET NULL")`) e `backend/app/models/discover.py` (`DiscoverTurn.envelope_normalized: Mapped[bool]` com default `False`, `server_default=false()`)
- [X] T005 Criar a migração `backend/alembic/versions/0030_structured_output_recovery.py` (`revision = "0030"`, `down_revision = "0029"`) usando `op.batch_alter_table` (compatível com PostgreSQL e SQLite) para adicionar `provider_profiles.provider` (`server_default="anthropic"`, `nullable=False`), tornar `provider_profiles.base_url` `nullable=True`, adicionar `model_catalog.instructor_mode` (`server_default="auto"`, `nullable=False`), adicionar `app_settings.structured_output_model_id` (`FK model_catalog.id ON DELETE SET NULL`) e adicionar `discover_turns.envelope_normalized` (`sa.Boolean()`, `server_default=sa.false()`, `nullable=False`), com `downgrade()` reverso
- [X] T006 [P] Criar `backend/tests/test_migration_0030.py` validando `upgrade()` e `downgrade()` sobre dados pré-existentes (perfis antigos preservam URL e ganham `provider='anthropic'`, modelos ganham `instructor_mode='auto'`, `app_settings` ganha `structured_output_model_id=NULL` e `discover_turns` ganha `envelope_normalized=False`)
- [X] T007 Implementar `record_backend_usage_safely` (e helper `record_backend_usage`) em `backend/app/services/usage.py` gravando `UsageRecord` com `source=UsageSource.BACKEND`, `stage_kind="structured_fallback"`, `stage_key="structured_fallback"`, `stage_label="Normalização estruturada"`, `agent_id=None`, `agent_name="Normalização estruturada"`, cálculo de custo prioritário pelo catálogo (`cost_source="calculated"`) ou fallback do provedor (`cost_source="cli"`), e ajustar `AgentKey` / `summarize` / `list_agent_options` em `backend/app/services/usage.py` para que registros `UsageSource.BACKEND` tenham `deleted=False` (não marcados como agente excluído)
- [X] T008 Criar o serviço central `backend/app/services/structured_output.py` com `litellm.telemetry = False` e `litellm.suppress_debug_info = True`, constantes `DEFAULT_TIMEOUT_SECONDS = 30.0` e `PROBE_TIMEOUT_SECONDS = 15.0`, mapeamento `ProviderKind -> custom_llm_provider` (`ollama -> "ollama_chat"`, `openai_compatible -> "openai"`, demais literais), resolução `InstructorMode.AUTO` por provedor (`research.md` R4), resolução de modelo/credencial (`AppSettings.structured_output_model_id` → fallback para `ModelCatalogEntry` + `ProviderProfile` do agente → `None` se indisponível), união discriminada `ExtractedResult[T] | UnrecoverableOutput`, `complete_structured(..., timeout: float = DEFAULT_TIMEOUT_SECONDS)` assíncrono via `instructor.from_litellm(acompletion, mode=...)` (`create_with_completion`, `temperature=0`, `max_retries=2`, redaction de token em exceções) e `probe_structured_output(session, model_id, *, timeout: float = PROBE_TIMEOUT_SECONDS)` (`max_retries=1`, sem gravar `UsageRecord`)
- [X] T009 Criar `backend/tests/test_structured_output.py` cobrindo resolução de modelo global vs. fallback do agente vs. inativo sem perfil, mapeamento dos 7 provedores e modos `auto`/explícitos, retorno `ExtractedResult` vs. `UnrecoverableOutput` (`SC-002`), sobrescrita rápida de `timeout` com redaction do token em erros (`FR-017`) e `probe_structured_output`

**Checkpoint**: Fundação pronta (`pytest backend/tests/test_migration_0030.py backend/tests/test_structured_output.py` passando) — as histórias `US1` a `US4` já podem ser executadas de forma independente.

---

## Phase 3: User Story 1 - Recuperar Handoff de coluna sem perder o trabalho do card (Priority: P1) 🎯 MVP

**Goal**: Garantir que desvios no bloco `<handoff>` final de colunas produtoras tentem primeiro 1 retomada `--resume` somente leitura no `runner` (preservando texto original e somando consumo) e, se persistirem inválidos ou sem sessão, preservem `commit_hash`/`pr_url` encaminhando a resposta ao `backend` para normalização antes de falhar o card.

**Independent Test**: Executar `cd runner && uv run pytest tests/test_handoff.py tests/test_executor_handoff.py` e `cd backend && uv run pytest tests/test_handoff_dispatch.py`; validar que handoff sem `"risks"` é recuperado sem alterar arquivos no retry, resposta original e `commit_hash` são mantidos, e resposta vazia falha o card mantendo o `commit_hash` (`SC-001`, `SC-002`, `SC-003`).

### Tests for User Story 1 ⚠️

> **NOTE: Escreva estes testes PRIMEIRO e confirme que falham antes de implementar.**

- [X] T010 [P] [US1] Expandir `runner/tests/test_executor_handoff.py` cobrindo: (a) 1 retry `--resume <session_id>` somente leitura quando `extract_handoff` falha, revertendo tentativas de escrita via `WorkspaceGuard` mesmo quando `step["can_write"]` é `True` (`FR-002`); (b) preservação da resposta original + `<handoff>` reparado, soma de `merge_usage` e emissão do warning `handoff_retried` (`FR-003`); (c) pulo do `--resume` quando `step["command"]` está definido, `session_id` é `None`, ocorre `SessionNotFound` ou o template customizado não tem `{session_flags}`; (d) emissão de `AGENT_RUN_FINISHED(status="success", handoff=None, warnings=[handoff_unparsed])` e `JOB_FINISHED(status="success", commit_hash=...)` quando o handoff permanece inválido (`FR-004`, `SC-003`)
- [X] T011 [P] [US1] Expandir `backend/tests/test_handoff_dispatch.py` (semeando `ProviderProfile` / `ModelCatalogEntry` / `AppSettings` diretamente via ORM sem depender das rotas REST da `US3`) cobrindo: (a) em coluna `handoff_produces=True` com `produced_handoff=None`, o `orchestrator` chama `handoff_service.normalize_handoff_output` sobre `last_run.output`, preenche listas omitidas (`decisions`, `pending`, `risks`) com `[]` quando há resumo real (`FR-008`), salva `produced_handoff`, adiciona warning `handoff_normalized`, grava `UsageRecord` (`UsageSource.BACKEND`), cria `CardHandoff` e avança o card; (b) quando `UnrecoverableOutput` ou nenhum perfil existe, marca `last_run` e `card` como `FAILED` (`Invalid handoff: ...`) bloqueando `auto_advance`, mas mantendo `card.commit_hash` e `card.pr_url` salvos (`FR-015`, `SC-003`)

### Implementation for User Story 1

- [X] T012 [US1] Atualizar `DEFAULT_AGENT_COMMAND` e `render_command` em `runner/agentic_runner/executor.py` adicionando `{session_flags}` com compatibilidade retroativa para templates customizados sem `{session_flags}` conforme `contracts/runner-protocol.md`
- [X] T013 [US1] Implementar o retry único `--resume` somente leitura (`read_only_tool_flags` + `workspace_guard.snapshot`/`restore`) e o encaminhamento `handoff=None` com warning `handoff_unparsed` (sem abortar a captura de `commit_hash` em `run_card_job`) em `runner/agentic_runner/executor.py` (`_run_step` / `handoff_finisher`)
- [X] T014 [P] [US1] Implementar `normalize_handoff_output` em `backend/app/services/handoffs.py` delegando a `structured_output.complete_structured` (permitindo `[]` para `decisions`, `pending` e `risks` apenas quando houver resumo real do trabalho e retornando `UnrecoverableOutput` em respostas vazias ou recusas, `FR-008`) e acionando `usage.record_backend_usage_safely`
- [X] T015 [US1] Atualizar `backend/app/services/orchestrator.py` (`_finish_card_job`) para acionar `handoff_service.normalize_handoff_output` quando `column.handoff_produces` for verdadeiro e `produced_handoff` estiver ausente, gravando `produced_handoff` + warning `handoff_normalized` em caso de sucesso ou marcando `last_run` e `card` como `FAILED` (preservando `card.commit_hash` e `card.pr_url`) e transmitindo ambos via WebSocket em caso de falha (`FR-015`)
- [X] T016 [US1] Executar `cd runner && uv run pytest tests/test_handoff.py tests/test_executor_handoff.py && uv run mypy agentic_runner` e `cd backend && uv run pytest tests/test_handoff_dispatch.py` garantindo aprovação total do MVP

**Checkpoint**: `US1` completa e testável isoladamente (Handoffs recuperados no `runner` e no `backend`, zero perda de `commit_hash`).

---

## Phase 4: User Story 2 - Normalizar fechamentos de Discover, decisões técnicas, cards gerados e perguntas do chat (Priority: P1)

**Goal**: Recuperar no `backend` respostas estruturalmente malformadas em `PrdEnvelope` (`close`), `DecisionsEnvelope` (`tech_close`), `CardsEnvelope` (`generate_cards`) e seletivamente em `DiscoverTurnKind.CHAT` (somente quando houver tentativa explícita de JSON inválida), sem tocar em Markdown puro e sem mascarar violações de regras de negócio pós-leitura.

**Independent Test**: Executar `cd backend && uv run pytest tests/test_discover_envelope.py tests/test_discover_orchestration.py tests/test_epic_execution.py`; confirmar recuperação nos 4 cenários, zero chamadas em chat Markdown puro (`SC-004`), recusa em conteúdo vazio (`SC-002`) e falha direta em erro de negócio pós-parse (`FR-006`).

### Tests for User Story 2 ⚠️

- [X] T017 [P] [US2] Adicionar testes unitários em `backend/tests/test_discover_envelope.py` para `looks_like_json_attempt(output)`: retorna `False` para respostas conversacionais em Markdown livre (incluindo blocos de código `python`/`bash`/`ts`) e `True` para blocos ```` ```json ```` ou saída aparada iniciando com `{` contendo estrutura de envelope inválida (`FR-007`, `SC-004`)
- [X] T018 [P] [US2] Expandir `backend/tests/test_discover_orchestration.py` (semeando `ProviderProfile` / `ModelCatalogEntry` / `AppSettings` diretamente via ORM sem depender das rotas REST da `US3`) cobrindo: (a) recuperação de `PrdEnvelope` em `CLOSE` e `DecisionsEnvelope` em `TECH_CLOSE` com `turn.envelope_normalized is True` e gravação de `UsageRecord(BACKEND)` (`FR-014`); (b) fronteira `FR-006`: quando `DecisionsEnvelope` já é estruturalmente válido mas `epic_technical.apply_decisions` rejeita por regra de negócio (ex.: falta de `summary` na rodada inicial ou alteração fora de `review_scope`), o normalizador **não** é chamado (`turn.envelope_normalized is False`) e o turno falha com o erro de negócio; (c) em `CHAT`, Markdown puro faz **zero** chamadas ao normalizador (`turn.envelope_normalized is False`), tentativa inválida de `questions` (ex.: 5 opções) é normalizada para `QuestionsEnvelope` (`turn.envelope_normalized is True`), e `UnrecoverableOutput` em `CLOSE`/`TECH_CLOSE` falha com `INVALID_CLOSE_REPLY` sem inventar dados (`SC-002`, `SC-004`)
- [X] T019 [P] [US2] Expandir `backend/tests/test_epic_execution.py` (semeando modelos/perfis diretamente via ORM) cobrindo recuperação de `CardsEnvelope` em `generate_cards` quando `parse_cards_envelope` retorna `None` (criando os cards na ordem, anexando warning `envelope_normalized` ao último `AgentRun` do job e gravando `UsageRecord(BACKEND)` vinculado ao `epic_id`) e falha `PREPARE_FAILED` (`INVALID_CARDS`) quando `UnrecoverableOutput`

### Implementation for User Story 2

- [X] T020 [US2] Implementar `looks_like_json_attempt(output: str) -> bool` e o tipo `ChatStructuredEnvelope = Annotated[QuestionsEnvelope | TextEnvelope, Field(discriminator="type")]` em `backend/app/services/discover_envelope.py`
- [X] T021 [US2] Implementar `normalize_discover_envelope` (`PrdEnvelope`, `DecisionsEnvelope`, `ChatStructuredEnvelope`) e `normalize_cards_envelope` (`CardsEnvelope`) em `backend/app/services/discover_envelope.py` delegando a `structured_output.complete_structured` com prompts anti-alucinação específicos por contrato (`FR-008`) e registro automático via `usage.record_backend_usage_safely`
- [X] T022 [US2] Integrar o fallback assíncrono `normalize_discover_envelope` em `backend/app/services/discover.py` (`CLOSE`, `TECH_CLOSE` estritamente antes de `epic_technical.apply_decisions`, e `_add_agent_reply` em `CHAT` somente quando `looks_like_json_attempt(output)` for `True`), marcando `turn.envelope_normalized = True` sempre que o envelope for recuperado via normalização (`FR-014`)
- [X] T023 [US2] Integrar o fallback assíncrono `normalize_cards_envelope` (de `discover_envelope.py`) em `backend/app/services/epic_execution.py` quando `parse_cards_envelope(msg.output or "")` retornar `None`, adicionando o warning `envelope_normalized` ao último `AgentRun` do `job_id` quando recuperado
- [X] T024 [US2] Executar `cd backend && uv run pytest tests/test_discover_envelope.py tests/test_discover_orchestration.py tests/test_epic_execution.py` garantindo 100% de aprovação

**Checkpoint**: `US2` completa e testável isoladamente (Discover, Refinamento Técnico e Geração de Cards resilientes a erros de formatação).

---

## Phase 5: User Story 3 - Configurar provedores, modelos exclusivos da plataforma e testar extração estruturada (Priority: P2)

**Goal**: Permitir administrar os 7 provedores em `ProviderProfile` (com `base_url` condicional e trava de edição para modelos `claude`), cadastrar modelos `harness="litellm"` e `instructor_mode` em `ModelCatalog`, proteger `Agent` contra modelos exclusivos da plataforma, configurar opcionalmente `structured_output_model_id` em `AppSettings` (com regras de "em uso" e `reset`) e executar "Testar extração estruturada" nas abas Modelos e Geral.

**Independent Test**: Executar as suítes `pytest` de perfis/modelos/settings/agentes/MCP e os testes `Vitest` dos componentes de configurações; validar fluxo completo de cadastro + diagnóstico `< 30s` (`SC-005`).

### Tests for User Story 3 ⚠️

- [X] T025 [P] [US3] Expandir `backend/tests/test_provider_profiles_service.py` e `backend/tests/test_provider_profiles_api.py` cobrindo os 7 valores de `ProviderKind`, `base_url` opcional (`None`) nas 5 nuvens padrão vs. obrigatória (`422`) em `ollama` e `openai_compatible`, `agent_envs` omitindo `ANTHROPIC_BASE_URL` quando `base_url is None` e bloqueio `409 Conflict` ao mudar `provider` de `"anthropic"` para outro enquanto houver modelos `harness="claude"` vinculados (`FR-009`)
- [X] T026 [P] [US3] Expandir `backend/tests/test_model_catalog_schemas.py` e `backend/tests/test_models_api.py` cobrindo criação com `harness="litellm"` (exigindo `provider_profile_id`), recusa `422` de perfil não-`anthropic` em `harness="claude"`, imutabilidade de `harness` no `PATCH`, CRUD de `instructor_mode`, bloqueio `409` ao remover perfil de modelo selecionado em `AppSettings`, flag `used_in_settings` + exclusão exigindo `confirm_title` que limpa `AppSettings.structured_output_model_id`, e recusa `422` ao vincular modelo `litellm` em `POST/PATCH /projects/{id}/agents` (`FR-010`, `FR-011`, `FR-012`)
- [X] T027 [P] [US3] Criar/expandir `backend/tests/test_app_settings.py` cobrindo `GET/PUT /api/v1/settings` com `structured_output_model_id` (incluindo `422` quando modelo não existe ou não tem perfil), `POST /api/v1/settings/reset` limpando `structured_output_model_id` e `POST /api/v1/settings/structured-output/test` validando permissão `settings.manage`, retorno de `ok`/`effective_mode`/`tokens`/`latency_ms`, redaction de segredo em falha e ausência de `UsageRecord` (`FR-012`, `FR-013`, `FR-017`)
- [X] T028 [P] [US3] Atualizar/adicionar testes unitários e de componentes no frontend em `frontend/src/components/settings/providerRules.test.ts`, `frontend/src/components/settings/ProviderProfileFormDialog.test.tsx` e `frontend/src/components/settings/ProviderProfileList.test.tsx` cobrindo os 7 provedores, URL opcional vs. obrigatória e exibição de `"Padrão oficial"`
- [X] T029 [P] [US3] Atualizar/adicionar testes no frontend em `frontend/src/components/settings/modelRules.test.ts`, `frontend/src/components/settings/ModelFormDialog.test.tsx`, `frontend/src/components/settings/ModelCatalog.test.tsx`, `frontend/src/components/settings/ModelDeleteDialog.test.tsx` e `frontend/src/components/settings/GlobalSettingsForm.test.tsx` cobrindo seleção de `harness` na criação (desabilitado na edição), `instructor_mode`, botão **Testar** em `/settings/models` e ao lado do seletor em `/settings` (antes e depois de salvar), confirmação de exclusão quando `used_in_settings=true` e limpeza no `Restaurar padrões`

### Implementation for User Story 3

- [X] T030 [US3] Adicionar novas exceções de domínio em `backend/app/services/errors.py` (`ProviderProfileClaudeModelsError` e `ModelProfileRequiredBySettingsError`, estendendo `ConflictError`, além de ampliar `ModelInUseError` com `used_in_settings: bool = False`)
- [X] T031 [US3] Atualizar `backend/app/schemas/provider_profiles.py` e `backend/app/services/provider_profiles.py` com `provider: ProviderKind = ProviderKind.ANTHROPIC`, validação condicional de `base_url` (`None` aceito nas 5 nuvens, obrigatório em `ollama`/`openai_compatible`), trava `409` ao trocar `provider` de `anthropic` quando houver modelos `claude` vinculados e ajuste em `agent_envs()` para omitir `ANTHROPIC_BASE_URL` quando `base_url is None`
- [X] T032 [US3] Atualizar `backend/app/schemas/model_catalog.py`, `backend/app/services/model_catalog.py` e `backend/app/api/v1/models.py` suportando `harness: ModelHarness` na criação (imutável no `PATCH`), `instructor_mode: InstructorMode`, validação cruzada `harness` × `provider`, campo `used_in_settings` em `ModelRead`, bloqueio `409` ao limpar `provider_profile_id` de modelo usado em `AppSettings` e limpeza transacional de `AppSettings.structured_output_model_id` mediante `confirm_title` em `delete_model`
- [X] T033 [US3] Atualizar `_find_model` em `backend/app/services/agents.py` recusando (`422 ValidationFailed`) modelos com `entry.harness != ModelHarness.CLAUDE` (`FR-011`)
- [X] T034 [US3] Atualizar `backend/app/schemas/app_settings.py`, `backend/app/services/app_settings.py` e `backend/app/api/v1/settings.py` adicionando `structured_output_model_id` / `structured_output_model` em `GET/PUT /settings`, limpeza em `POST /settings/reset` e o novo endpoint `POST /settings/structured-output/test` delegando a `structured_output.probe_structured_output`
- [X] T035 [P] [US3] Atualizar cliente HTTP `frontend/src/services/api.ts` com os novos campos de `ProviderProfile`, `CatalogModel`, `AppSettings` e o método `testStructuredOutput(modelId: string)`
- [X] T036 [P] [US3] Atualizar `frontend/src/components/settings/providerRules.ts`, `frontend/src/components/settings/ProviderProfileFormDialog.tsx` e `frontend/src/components/settings/ProviderProfileList.tsx` (Styled Components) com o seletor das 7 opções de provedor, obrigatoriedade condicional de `URL base`, coluna `Provedor` e exibição de `"Padrão oficial"` conforme `contracts/ui.md`
- [X] T037 [P] [US3] Atualizar `frontend/src/components/settings/modelRules.ts` e `frontend/src/components/settings/ModelFormDialog.tsx` com seletor de `Tipo de execução` (`claude` | `litellm`, editável só na criação), filtro de perfis compatíveis (`anthropic` para `claude`, perfil obrigatório para `litellm`) e seletor de `Modo de extração estruturada` (`instructor_mode`)
- [X] T038 [US3] Atualizar `frontend/src/components/settings/ModelCatalog.tsx` e `frontend/src/components/settings/ModelDeleteDialog.tsx` adicionando exibição do modo, botão **Testar** por linha com perfil (mostrando resultado inline com status, modo efetivo, tokens e latência) e fluxo de confirmação pelo título quando `model.used_in_settings === true`
- [X] T039 [US3] Atualizar `frontend/src/components/settings/GlobalSettingsForm.tsx` adicionando a seção **Saídas estruturadas** com `<Select>` de modelos com perfil, botão **Testar extração estruturada** habilitado antes/depois de salvar e aviso atualizado no modal de **Restaurar padrões**
- [X] T040 [P] [US3] Filtrar `catalog.filter((m) => m.harness === 'claude')` no seletor de modelos de Agente em `frontend/src/components/agents/AgentForm.tsx` (e adicionar teste correspondente na suíte de `AgentForm`)
- [X] T041 [P] [US3] Atualizar `MODEL_FIELDS` (`+ "instructor_mode"`) e as descrições das tools `list_models`, `get_global_settings`, `create_agent` e `update_agent` em `mcp-server/agentic_mcp/tools/read.py` e `mcp-server/agentic_mcp/tools/config.py` (esclarecendo que apenas modelos `harness="claude"` são aceitos por agentes de projeto), ajustando os testes em `mcp-server/tests/`
- [X] T042 [US3] Executar as suítes de backend, frontend e `mcp-server` referentes à `US3` garantindo 100% de aprovação

**Checkpoint**: `US3` completa e testável isoladamente (Administração multi-provedor e diagnóstico operacional de ponta a ponta).

---

## Phase 6: User Story 4 - Acompanhar acionamentos e custos de normalização no Painel de Consumo (Priority: P3)

**Goal**: Exibir de forma individualizada e filtrável no Painel de Consumo (global, projeto e épico) os registros `UsageSource.BACKEND` (`Normalização estruturada`) com tokens e custos calculados, além de apresentar de forma legível os avisos de recuperação no histórico de execuções.

**Independent Test**: Executar `cd backend && uv run pytest tests/test_usage_recording.py` e `cd frontend && npm test -- ProjectUsagePanel AgentRunList`; validar filtro `Plataforma` (`backend`), soma correta em `epic_usage` e exibição legível dos warnings de recuperação (`SC-006`).

### Tests for User Story 4 ⚠️

- [X] T043 [P] [US4] Expandir `backend/tests/test_usage_recording.py` validando filtro `source=backend` em `/api/v1/usage` e `/api/v1/projects/{id}/usage`, inclusão de `UsageSource.BACKEND` nos totais de `epic_usage()`, listagem em `/api/v1/projects/{id}/usage/calls` (`stage_kind="structured_fallback"`, `agent_name="Normalização estruturada"`, `deleted=False`) e cálculo de custo via `ModelCatalogEntry` vs. provedor (`SC-006`)
- [X] T044 [P] [US4] Expandir `frontend/src/components/usage/ProjectUsagePanel.test.tsx` e `frontend/src/components/runs/AgentRunList.test.tsx` validando a opção de filtro `Plataforma` (`source='backend'`) e a exibição clara dos avisos `handoff_retried`, `handoff_unparsed`, `handoff_normalized` e `envelope_normalized`

### Implementation for User Story 4

- [X] T045 [P] [US4] Atualizar `SOURCE_LABELS` em `frontend/src/components/usage/UsageFilters.tsx` adicionando `backend: 'Plataforma'`
- [X] T046 [P] [US4] Mapear rótulos amigáveis em português para os códigos de warning `handoff_retried`, `handoff_unparsed`, `handoff_normalized` e `envelope_normalized` na renderização de avisos em `frontend/src/components/runs/AgentRunList.tsx` (`US-04.2`)
- [X] T047 [US4] Executar `cd backend && uv run pytest tests/test_usage_recording.py` e `cd frontend && npm test -- ProjectUsagePanel AgentRunList` garantindo aprovação total

**Checkpoint**: `US4` completa — todas as 4 histórias de usuário estão funcionais e verificadas.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentação operacional, validação completa de tipagem/testes nos 4 pacotes e atualização obrigatória do grafo `graphify`.

- [X] T048 [P] Criar nota de release e implantação gradual em `docs/releases/saidas-estruturadas-instructor.md` (seguindo o padrão de `docs/releases/cadastro-de-modelos.md`: o que muda, compatibilidade com perfis `Anthropic` existentes, novo `harness="litellm"` e convivência do protocolo `v9` durante atualização dos runners) e atualizar `README.md` na seção de Modelos / Perfis de Provedor / Consumo
- [X] T049 Executar verificação completa de tipos e suítes automatizadas nos quatro pacotes (`cd backend && uv run mypy app && uv run pytest`, `cd runner && uv run mypy agentic_runner && uv run pytest`, `cd mcp-server && uv run pytest`, `cd frontend && npx tsc --noEmit && npm test`)
- [X] T050 Atualizar o grafo de conhecimento do repositório executando `graphify update .` na raiz do projeto (regra obrigatória de `AGENTS.md` após modificar arquivos de código) e validar os cenários de [quickstart.md](quickstart.md)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1 — `T001`–`T002`)**: Sem dependências — inicia imediatamente.
- **Foundational (Phase 2 — `T003`–`T009`)**: Depende da Phase 1 — **BLOQUEIA** todas as histórias de usuário.
- **User Stories (Phases 3 a 6)**: Todas dependem exclusivamente da conclusão da Phase 2 (`Foundational`):
  - **US1 (Phase 3 — P1 🎯 MVP)** e **US2 (Phase 4 — P1)** podem rodar totalmente em paralelo sem conflito de arquivos (`US1` toca apenas `runner/...`, `services/handoffs.py` e `services/orchestrator.py`; `US2` toca apenas `services/discover_envelope.py`, `services/discover.py` e `services/epic_execution.py`).
  - **US3 (Phase 5 — P2)** e **US4 (Phase 6 — P3)** também podem iniciar logo após a Phase 2 ou seguir a ordem de prioridade `P1 → P2 → P3`.
- **Polish (Phase 7 — `T048`–`T050`)**: Depende da conclusão de todas as histórias desejadas.

### User Story Dependencies

```text
Phase 1 (Setup)
      │
      ▼
Phase 2 (Foundational: Migration 0030 + Enums + structured_output core + record_backend_usage)
      ├──► Phase 3: US1 (P1 🎯 MVP — Runner --resume + Backend Handoff Fallback)
      ├──► Phase 4: US2 (P1 — Backend Discover / Tech / Cards Envelope Normalization)
      ├──► Phase 5: US3 (P2 — Multi-Provider Profiles, litellm Harness, Global Settings & Probe UI)
      └──► Phase 6: US4 (P3 — Consumption Dashboard Source Filter & Run Warning Labels)
                │
                ▼
         Phase 7 (Polish, Release Note, Full Test/Type Gates & graphify update)
```

---

## Parallel Opportunities & Examples

### Parallel Example: User Story 1 (`Phase 3`)

```bash
# Testes do runner e do backend em paralelo (pacotes distintos):
Task T010: "Expandir runner/tests/test_executor_handoff.py"
Task T011: "Expandir backend/tests/test_handoff_dispatch.py"
```

### Parallel Example: User Story 2 (`Phase 4`)

```bash
# Três arquivos de teste independentes em paralelo:
Task T017: "Testes de looks_like_json_attempt em backend/tests/test_discover_envelope.py"
Task T018: "Testes de Discover/Tech Close/Chat em backend/tests/test_discover_orchestration.py"
Task T019: "Testes de CardsEnvelope em backend/tests/test_epic_execution.py"
```

### Parallel Example: User Story 3 (`Phase 5`)

```bash
# Testes backend + frontend em paralelo:
Task T025: "Testes de ProviderProfile em backend/tests/test_provider_profiles_api.py"
Task T026: "Testes de ModelCatalog em backend/tests/test_models_api.py"
Task T027: "Testes de AppSettings + /test em backend/tests/test_app_settings.py"
Task T028: "Testes de UI de Perfis em frontend/src/components/settings/ProviderProfileFormDialog.test.tsx"
Task T029: "Testes de UI de Modelos e Geral em frontend/src/components/settings/GlobalSettingsForm.test.tsx"

# Componentes frontend e MCP independentes após T035:
Task T036: "Formulário e lista de Perfis de Provedor em frontend/src/components/settings/"
Task T037: "Formulário de Modelos em frontend/src/components/settings/ModelFormDialog.tsx"
Task T040: "Filtro harness === 'claude' em frontend/src/components/agents/AgentForm.tsx"
Task T041: "Atualização das tools em mcp-server/agentic_mcp/tools/"
```

### Parallel Example: User Story 4 (`Phase 6`)

```bash
Task T045: "Adicionar 'Plataforma' em frontend/src/components/usage/UsageFilters.tsx"
Task T046: "Rótulos de warnings de recuperação em frontend/src/components/runs/AgentRunList.tsx"
```

---

## Implementation Strategy

### MVP First (`User Story 1` — Solução direta das Issues `#115` e `#122`)

1. Concluir **Phase 1: Setup** (`T001`–`T002`)
2. Concluir **Phase 2: Foundational** (`T003`–`T009`)
3. Concluir **Phase 3: User Story 1** (`T010`–`T016`)
4. **PARAR E VALIDAR**: mesmo sem abrir novas telas na UI, qualquer agente já usa `--resume` read-only no `runner` e, se tiver `ProviderProfile` `anthropic` já cadastrado hoje, já conta com o fallback automático do `Instructor` no `backend` preservando `commit_hash`!

### Incremental Delivery

1. **Setup + Foundational** → Infraestrutura `0030` + `structured_output` pronta.
2. **+ US1 (P1)** → Handoffs resilientes no Kanban (MVP imediato).
3. **+ US2 (P1)** → Fechamentos de PRD, decisões técnicas, geração de cards e chat de Discover resilientes.
4. **+ US3 (P2)** → UI completa para os 7 provedores, `harness="litellm"`, `instructor_mode`, modelo global em `/settings` e botão **Testar extração estruturada**.
5. **+ US4 (P3) + Polish** → Filtro `Plataforma` no Painel de Consumo, avisos legíveis nas execuções, nota de release e atualização do `graphify`.
