# Tasks: Suporte Extensível a Múltiplos Harnesses CLI

**Input**: Design documents from `/specs/035-multi-cli-harnesses/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/rest-api.md](./contracts/rest-api.md), [contracts/runner-protocol.md](./contracts/runner-protocol.md), [contracts/ui.md](./contracts/ui.md), [quickstart.md](./quickstart.md)

**Tests**: Incluídos por história de usuário em conformidade com o Princípio V da Constituição (suítes `pytest` para contratos REST/WebSocket/Runner e `vitest` para UI).

**Organization**: Tarefas agrupadas por História de Usuário (`US1`–`US4`) em ordem de prioridade (`P1` → `P2`) para permitir implementação e validação independentes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode executar em paralelo (arquivos distintos, sem dependência de tarefa incompleta)
- **[Story]**: História de usuário correspondente (`[US1]`, `[US2]`, `[US3]`, `[US4]`)
- Todos os caminhos são relativos à raiz do repositório (`backend/`, `runner/`, `frontend/`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Preparar a migração de banco de dados e o esqueleto do pacote modular de adaptadores no Runner.

- [X] T001 Create Alembic migration replacing `UNIQUE(identifier)` with `UniqueConstraint("harness", "identifier", name="uq_model_catalog_harness_identifier")` via `batch_alter_table` (SQLite + PostgreSQL compatible) in `backend/alembic/versions/0031_multi_cli_harnesses.py`
- [X] T002 [P] Create runner harnesses package initializer exporting adapter registry symbols in `runner/agentic_runner/harnesses/__init__.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Infraestrutura compartilhada que bloqueia todas as histórias: registro declarativo de harnesses no Backend, contrato `GET /api/v1/harnesses`, atualização de schemas centrais (`ModelHarness`, `ModelCatalogEntry`, `Agent.snapshot`, `StepSpec`), protocolos base de adaptador no Runner e hook `useHarnesses()` no Frontend.

**⚠️ CRITICAL**: Nenhuma história de usuário deve iniciar antes da conclusão desta fase.

- [X] T003 Add `AGY = "agy"` to `ModelHarness` enum in `backend/app/models/enums.py`
- [X] T004 Create declarative `HarnessSpec` dataclass, `HARNESS_REGISTRY` (`claude`, `agy`, `litellm`), `get_harness()`, `cli_harnesses()`, `required_harnesses()`, and PT-BR missing-harness error formatter in `backend/app/core/harnesses.py`
- [X] T005 Update `ModelCatalogEntry` table constraints to `UniqueConstraint("harness", "identifier", name="uq_model_catalog_harness_identifier")` (removing column-level `unique=True` on `identifier`) in `backend/app/models/model_catalog.py`
- [X] T006 [P] Update `Agent.snapshot()` to include `"harness"` (defaulting to `"claude"` when `self.model is None`) in `backend/app/models/agent.py`
- [X] T007 [P] Add `harness: str = ModelHarness.CLAUDE.value` to `StepSpec` in `backend/app/schemas/agents.py`
- [X] T008 [P] Create `HarnessRead` Pydantic response schema in `backend/app/schemas/harnesses.py`
- [X] T009 Create `GET /api/v1/harnesses` endpoint returning ordered `HARNESS_REGISTRY` specs in `backend/app/api/v1/harnesses.py` and register its router in `backend/app/main.py`
- [X] T010 [P] Define `OutputParser` and `HarnessAdapter` protocols plus shared command/env helpers in `runner/agentic_runner/harnesses/base.py`
- [X] T011 [P] Add `HarnessInfo`, extend `ModelHarness` with `'agy'`, add `harness` to `ModelRef`, and add `harnesses: string[]` to `RunnerMachine` in `frontend/src/types/api.ts`
- [X] T012 Add `api.listHarnesses()` (`GET /api/v1/harnesses`) in `frontend/src/services/api.ts`, add `harnesses` query key in `frontend/src/hooks/useWebSocket.ts`, and expose `useHarnesses()` in `frontend/src/hooks/useModels.ts`

**Checkpoint**: Fundação pronta — registro declarativo, migração `0031`, endpoint `/harnesses`, snapshot/StepSpec, protocolos base do Runner e cliente Frontend prontos.

---

## Phase 3: User Story 1 - Cadastrar modelos de diferentes harnesses CLI sem configuração técnica extra (Priority: P1) 🎯 MVP

**Goal**: Permitir cadastrar modelos em qualquer harness pré-cadastrado (incluindo `agy`) com formulário dirigido dinamicamente por `GET /api/v1/harnesses`, unicidade composta `(harness, identifier)`, atribuição a agentes para todos os harnesses `kind == "cli"` e exclusão automática de harnesses sem suporte a `structured_output` das Configurações Globais.

**Independent Test**: Cadastrar modelo `agy` reutilizando um `identifier` já cadastrado em `litellm` (com título distinto), verificar bloqueio de `provider_profile_id` para `agy`, selecionar o modelo em um `Agent` com badge discreto e confirmar ausência do modelo `agy` no seletor de normalização estruturada global.

### Tests for User Story 1

- [X] T013 [P] [US1] Write contract & service tests for `GET /api/v1/harnesses`, `(harness, identifier)` uniqueness, declarative `profile_policy` validation (`claude`, `agy`, `litellm`), `Agent` CLI-harness acceptance, `AppSettings.structured_output_model_id` guard, and `ProviderProfile` provider-change guard in `backend/tests/test_harnesses.py`
- [X] T014 [P] [US1] Update/add frontend tests for dynamic `ModelFormDialog` (`agy` hides/disables provider profile and `instructor_mode`), `modelRules`, and `AgentForm` showing all `kind === 'cli'` models with harness label in `frontend/src/components/settings/ModelFormDialog.test.tsx`, `frontend/src/components/settings/modelRules.test.ts`, and `frontend/src/components/agents/AgentForm.test.tsx`

### Implementation for User Story 1

- [X] T015 [P] [US1] Update `ModelCreate` validator (declarative check via `HARNESS_REGISTRY`) and add `harness: ModelHarness` to `ModelRef` in `backend/app/schemas/model_catalog.py`
- [X] T016 [US1] Refactor `_validate_profile_for_harness()` and `_ensure_free()` to enforce `HARNESS_REGISTRY` policies and composite `(harness, identifier)` uniqueness in `backend/app/services/model_catalog.py`
- [X] T017 [P] [US1] Generalize provider-change conflict check and update `agent_envs()` to resolve credentials by `(harness, identifier)` using `HarnessSpec.env_mapping` in `backend/app/services/provider_profiles.py`
- [X] T018 [P] [US1] Update `_find_model()` to accept any model whose `HarnessSpec.kind == "cli"` (while keeping `model_id = None` allowed) in `backend/app/services/agents.py`
- [X] T019 [P] [US1] Validate `HarnessSpec.supports_structured_output` in `update()` for `structured_output_model_id` in `backend/app/services/app_settings.py`
- [X] T020 [P] [US1] Disambiguate `resolve_structured_model()` by `(agent_harness, agent_model_identifier)` and enforce `supports_structured_output` in `backend/app/services/structured_output.py`
- [X] T021 [P] [US1] Refactor `modelRules.ts` to derive harness options, compatible profiles, and profile errors dynamically from `HarnessInfo` list instead of hardcoded constants in `frontend/src/components/settings/modelRules.ts`
- [X] T022 [US1] Update `ModelFormDialog.tsx` to load harnesses via `useHarnesses()`, hide/clear `providerProfileId` when `profile_policy === 'none'`, and hide `instructor_mode` when `!supports_structured_output` in `frontend/src/components/settings/ModelFormDialog.tsx`
- [X] T023 [P] [US1] Update `ModelCatalog.tsx` to display dynamic harness labels from `useHarnesses()` and guard "Testar extração estruturada" by `supports_structured_output && provider_profile_id` in `frontend/src/components/settings/ModelCatalog.tsx`
- [X] T024 [P] [US1] Update `GlobalSettingsForm.tsx` to filter structured output model options by `supports_structured_output && provider_profile_id` in `frontend/src/components/settings/GlobalSettingsForm.tsx`
- [X] T025 [P] [US1] Update `AgentForm.tsx` and `AgentCatalog.tsx` to list all `kind === 'cli'` models formatted with harness indication (e.g. `Título · agy`) without blocking when runners are offline in `frontend/src/components/agents/AgentForm.tsx` and `frontend/src/components/agents/AgentCatalog.tsx`

**Checkpoint**: User Story 1 funcional e testável de forma independente — MVP de cadastro e seleção de modelos multi-harness completo.

---

## Phase 4: User Story 2 - Executar agentes de diferentes harnesses no Runner com observabilidade, sessões e segurança (Priority: P1)

**Goal**: Implementar adaptadores modulares `ClaudeAdapter` e `AgyAdapter` no Runner com streaming em tempo real (`text_delta` e tool calls), tradução best-effort de permissões (`--settings`, `--sandbox`, `--mode accept-edits`) + `WorkspaceGuard` obrigatório em read-only, retomada de sessões (`conversation_id ↔ session_id`) com detecção de `SessionNotFound` inclusive em exit `0`, invalidação automática no Discover ao trocar de harness e desambiguação de cálculo de custo no catálogo.

**Independent Test**: Rodar testes unitários do `AgyAdapter` (`build_command`, `--settings`, `AgyOutputParser`, `usage`, `session_not_found` em exit `0`), testes de `Executor` (read-only + `WorkspaceGuard`, write + retry de handoff, Discover com `agy`) e testes backend de invalidação de sessão no Discover e custo calculado em `(harness, identifier)`.

### Tests for User Story 2

- [X] T026 [P] [US2] Write comprehensive unit tests for `AgyAdapter` and `AgyOutputParser` (command flags `-p <prompt>` without `--mode plan`, read-only `--sandbox` + `--settings` deny/allow rules, write `--mode accept-edits` + deny rules, NDJSON `init`/`step_update`/`result` streaming, tool summaries, `RunUsage` normalization with `cost_usd=None`, and `SessionNotFound` on stderr warning or `conversation_id` mismatch with exit `0`) in `runner/tests/test_agy_adapter.py`
- [X] T027 [P] [US2] Write unit tests for `HARNESS_ADAPTERS` registry, `detect_available_harnesses()`, missing-binary `AgentFailed`, and `Executor` running `agy` steps (read-only `WorkspaceGuard` revert, handoff retry via `--resume`, and Discover session reset on silent new `conversation_id`) in `runner/tests/test_harness_registry.py`
- [X] T028 [P] [US2] Add backend tests verifying Discover session invalidation on `harness` change (while preserving legacy snapshots without `harness` key as `"claude"`) and catalog cost calculation disambiguated by `(harness, identifier)` in `backend/tests/test_discover_orchestration.py` and `backend/tests/test_usage_pricing.py`

### Implementation for User Story 2

- [X] T029 [P] [US2] Implement `ClaudeAdapter` encapsulating existing Claude CLI command building, `read_only_tool_flags`/`write_tool_flags`, `ANTHROPIC_*` env/redaction, `AgentOutputParser`, and `"No conversation found"` detection in `runner/agentic_runner/harnesses/claude.py`
- [X] T030 [P] [US2] Extend `summarize_target()` in `runner/agentic_runner/tools/step_summary.py` to summarize `agy` tool inputs (`run_command`, `view_file`/`read_file`, `write_to_file`/`write_file`, `replace_file_content`/`multi_replace_file_content`/`edit_file`, `list_dir`/`find_by_name`/`grep_search`)
- [X] T031 [US2] Implement `AgyAdapter` and `AgyOutputParser` (command assembly via `shlex.join`, `--settings` best-effort translation of `CommandPolicy` and MCP denies, NDJSON streaming/steps/usage normalization reusing `merge_usage` conventions, and dual `SessionNotFound` detection) in `runner/agentic_runner/harnesses/agy.py`
- [X] T032 [US2] Implement `HARNESS_ADAPTERS` registry, `get_adapter()`, and `detect_available_harnesses()` (`shutil.which`) in `runner/agentic_runner/harnesses/registry.py`
- [X] T033 [US2] Refactor `Executor` (`_run_agent`, `_run_step`, `_retry_handoff`, `_handoff_finisher`, `_discover_attempt`) to dispatch via `get_adapter(step.get("harness") or "claude")`, validate binary availability, apply per-adapter env/secret redaction, check `adapter.is_session_not_found()` even on exit code `0`, and always enforce `WorkspaceGuard` on read-only runs in `runner/agentic_runner/executor.py`
- [X] T034 [P] [US2] Update `resumed_session_id()` to compare normalized `("harness", "model", "provider_profile_id")` (treating missing `"harness"` in legacy snapshots as `"claude"`) in `backend/app/services/discover.py`
- [X] T035 [P] [US2] Update catalog price resolution in `backend/app/services/usage.py` to qualify `ModelCatalogEntry` lookups by `(harness, identifier)` using the run/turn `agent_snapshot["harness"]` (with safe fallback for legacy records)

**Checkpoint**: User Story 2 completa — `claude` e `agy` executam ponta a ponta em Kanban, Épicos, Handoff e Discover com streaming, segurança e telemetria unificada.

---

## Phase 5: User Story 3 - Detectar disponibilidade no Runner e rotear trabalhos automaticamente entre máquinas (Priority: P2)

**Goal**: Detectar automaticamente os CLIs disponíveis no `PATH` no `RUNNER_REGISTER` e no `RUNNER_RESCAN` (`RUNNER_REPOS`), exibir badges dos harnesses em `/runner`, rotear trabalhos (inclusive cadeias mistas) apenas para máquinas compatíveis, falhar rapidamente com mensagem clara quando falta harness e filtrar confirmações de clone apenas para máquinas compatíveis.

**Independent Test**: Conectar máquina A (`["claude"]`) e máquina B (`["agy", "claude"]`), verificar chips em `/runner`, testar atualização via `RUNNER_RESCAN`, confirmar roteamento de cadeia mista (`agy` + `claude`) somente para máquina B, confirmar falha rápida `< 2s` com mensagem PT-BR quando só máquina A está online e confirmar oferta de clone filtrada apenas para máquina compatível.

### Tests for User Story 3

- [X] T036 [P] [US3] Write backend integration tests for protocol v10 `RUNNER_REGISTER.harnesses`, `RUNNER_RESCAN` → `RUNNER_REPOS.harnesses` updates, `GET /api/v1/runners/me` returning `harnesses`, mixed-harness chain routing, fail-fast on missing harness (card, epic `generate_cards`, discover), and `CloneRequest` filtering to harness-compatible machines in `backend/tests/test_runner_harness_routing.py`
- [X] T037 [P] [US3] Add runner client tests verifying `PROTOCOL_VERSION = 10`, `harnesses` sent in `RUNNER_REGISTER`, and refreshed `harnesses` sent in `RUNNER_REPOS` on `RUNNER_RESCAN` in `runner/tests/test_client.py`
- [X] T038 [P] [US3] Add frontend tests verifying `RunnerPage` renders detected CLI harness chips and empty-state text in `frontend/src/pages/RunnerPage.test.tsx`

### Implementation for User Story 3

- [X] T039 [P] [US3] Update WebSocket message schemas with `MIN_RUNNER_PROTOCOL_VERSION = 9`, `RUNNER_PROTOCOL_VERSION = 10`, and optional `harnesses: list[str] | None = None` on `RunnerRegister` and `RunnerRepos` in `backend/app/schemas/ws_messages.py`
- [X] T040 [P] [US3] Update `RunnerClient` to `PROTOCOL_VERSION = 10`, detect and send `harnesses` in `RUNNER_REGISTER`, and re-detect/include `harnesses` when `report_repos(always=True)` handles `RUNNER_RESCAN` in `runner/agentic_runner/client.py`
- [X] T041 [P] [US3] Add `harnesses: list[str]` to `RunnerRead` in `backend/app/schemas/runner.py` and persist/read `harnesses` in `Runner.system_info` (`_system_info`, `stored_harnesses`, `set_repos`, `read_runners`) in `backend/app/services/runners.py`
- [X] T042 [US3] Update `RunnerConnection` with `harnesses: frozenset[str]`, `protocol_version: int`, `supports(required)`, and optional `harnesses` filtering across `candidates()`, `has_runner_for()`, `needs_clone()`, `has_compatible_runner()`, and `pick_runner()` in `backend/app/services/connection_manager.py`
- [X] T043 [US3] Update `_authenticate()` and `update_repos()` in `backend/app/api/websocket.py` to normalize `msg.harnesses` (accepting `protocol_version >= MIN_RUNNER_PROTOCOL_VERSION`), update `conn.harnesses` on rescan, notify `RUNNER_STATUS`, and drain queued work when new harnesses appear
- [X] T044 [US3] Update `open_for_dispatch()` and `confirmation()` in `backend/app/services/clones.py` to accept optional `required_harnesses` so clone pre-selection and confirmation modal options include only harness-compatible machines
- [X] T045 [US3] Update card, epic (`generate_cards`), and discover dispatch paths in `backend/app/services/orchestrator.py` to compute `required_harnesses(steps)`, fail fast with the PT-BR missing-harness message when online runners lack required harnesses, and pass `required_harnesses` into `ConnectionManager` and `clone_service`
- [X] T046 [P] [US3] Render CLI harness badges (`<dt>Harnesses CLI</dt>`) per machine card (with empty-state fallback) in `frontend/src/pages/RunnerPage.tsx`

**Checkpoint**: User Story 3 completa — detecção zero-config, `/runner` com harnesses visíveis, roteamento heterogêneo, falha rápida e clones compatíveis funcionando.

---

## Phase 6: User Story 4 - Preservar compatibilidade com Runners em operação e comandos personalizados (Priority: P2)

**Goal**: Garantir retrocompatibilidade total com Runners v9 (aceitos sem desconexão como `harnesses = {"claude"}`), preservar `Agent.command` como escape hatch independente de harness no roteamento e na execução, e isolar `--agent-command` da CLI do Runner exclusivamente ao harness `claude`.

**Independent Test**: Conectar cliente WebSocket simulando `protocol_version = 9` sem campo `harnesses` (executa `claude`, falha rapidamente em `agy` sem desconectar); despachar agente com `Agent.command` vinculado a modelo `agy` em runner que só tem `claude` (executa com sucesso); iniciar `Executor(agent_command="custom ...")` e confirmar que aplica apenas a steps `claude` e não afeta steps `agy`.

### Tests for User Story 4

- [X] T047 [P] [US4] Add backend tests covering v9 runner handshake (`harnesses` absent → treated as `{"claude"}`, remains connected when `agy` job fails fast) and `Agent.command` steps bypassing harness requirement in `backend/tests/test_runner_harness_routing.py`
- [X] T048 [P] [US4] Add runner tests verifying `step["command"]` bypasses adapter binary check and parses raw output, and `Executor.agent_command` / `discover_command` overrides affect only `claude` steps while leaving `agy` steps untouched in `runner/tests/test_harness_registry.py`

### Implementation for User Story 4

- [X] T049 [US4] Verify and harden v9 fallback (`protocol_version == 9` or `msg.harnesses is None` → `frozenset({"claude"})`, rejecting `< 9` with `WS_RUNNER_OUTDATED`) in `backend/app/api/websocket.py` and `Agent.command` exclusion in `required_harnesses()` in `backend/app/core/harnesses.py`
- [X] T050 [P] [US4] Ensure `Executor` passes `command_override` only to `ClaudeAdapter` and executes explicit `step["command"]` directly without requiring adapter binary availability in `runner/agentic_runner/executor.py`

**Checkpoint**: User Story 4 completa — atualização gradual sem downtime de runners v9 e 100% de compatibilidade com comandos customizados.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentação OpenAPI, validação completa das suítes de testes e tipagem, atualização do grafo Graphify e verificação contra `quickstart.md`.

- [X] T051 [P] Add `"harnesses"` tag description (if applicable) in `backend/app/core/openapi.py` and verify OpenAPI schema reflects `GET /api/v1/harnesses` and updated `ModelRef`/`RunnerRead` schemas
- [X] T052 Run full automated test suites and typechecks (`cd backend && rtk pytest`, `cd runner && rtk pytest`, `cd frontend && rtk vitest run && rtk tsc --noEmit`) and fix any regressions
- [X] T053 Update repository knowledge graph (`graphify update .`) and run validation scenarios from `specs/035-multi-cli-harnesses/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: T001, T002 — sem dependências, podem iniciar imediatamente em paralelo.
- **Foundational (Phase 2)**: T003–T012 — depende de Phase 1; **BLOQUEIA** todas as histórias de usuário (`US1`–`US4`).
  - Dentro de Phase 2: T003 → T004 → T008 → T009; T005, T006, T007, T010, T011 em paralelo; T011 → T012.
- **User Story 1 (Phase 3 — P1 🎯 MVP)**: depende apenas de Phase 2.
- **User Story 2 (Phase 4 — P1)**: depende apenas de Phase 2 (paralelizável com US1 se houver múltiplos agentes/devs).
- **User Story 3 (Phase 5 — P2)**: depende de Phase 2 e de `detect_available_harnesses()` (T032 de US2 para a integração no `RunnerClient`).
- **User Story 4 (Phase 6 — P2)**: depende de US2 (T033) e US3 (T043, T045) para validar as bordas de retrocompatibilidade v9 e `Agent.command`.
- **Polish (Phase 7)**: depende da conclusão de US1–US4.

### User Story Dependencies

```text
Phase 1 (Setup)
  └── Phase 2 (Foundational)
        ├── Phase 3: US1 (P1 - Catálogo & UI Dinâmica) 🎯 MVP
        └── Phase 4: US2 (P1 - Adaptadores Runner, agy, Discover & Uso)
              └── Phase 5: US3 (P2 - Detecção PATH, Protocolo v10 & Roteamento)
                    └── Phase 6: US4 (P2 - Retrocompatibilidade v9 & Comandos Customizados)
                          └── Phase 7: Polish & Validation
```

### Parallel Opportunities

- **Phase 1**: T001 (backend migration) e T002 (runner package) em paralelo.
- **Phase 2**: T006, T007, T008, T010, T011 em paralelo após T003/T004.
- **US1 (Phase 3)**:
  - Testes T013 (backend) e T014 (frontend) em paralelo.
  - Serviços T015, T017, T018, T019, T020 em paralelo; UI T021, T023, T024, T025 em paralelo.
- **US2 (Phase 4)**:
  - Testes T026, T027, T028 em paralelo.
  - Adaptadores/helpers T029 (`claude.py`), T030 (`step_summary.py`), T034 (`discover.py`), T035 (`usage.py`) em paralelo antes de integrar em T031/T032/T033.
- **US3 (Phase 5)**:
  - Testes T036, T037, T038 em paralelo.
  - Schemas/UI T039 (`ws_messages.py`), T040 (`client.py`), T041 (`runners.py`), T046 (`RunnerPage.tsx`) em paralelo.
- **US4 (Phase 6)**:
  - Testes T047 e T048 em paralelo; T049 e T050 em paralelo.

---

## Parallel Example: User Story 2

```bash
# 1. Testes primeiro (em paralelo):
Task: "T026 [P] [US2] Unit tests for AgyAdapter & AgyOutputParser in runner/tests/test_agy_adapter.py"
Task: "T027 [P] [US2] Unit tests for harness registry & Executor agy flows in runner/tests/test_harness_registry.py"
Task: "T028 [P] [US2] Backend tests for Discover harness invalidation & catalog pricing in backend/tests/test_discover_orchestration.py"

# 2. Implementações independentes (em paralelo):
Task: "T029 [P] [US2] Implement ClaudeAdapter in runner/agentic_runner/harnesses/claude.py"
Task: "T030 [P] [US2] Extend summarize_target() for agy tools in runner/agentic_runner/tools/step_summary.py"
Task: "T034 [P] [US2] Update resumed_session_id() in backend/app/services/discover.py"
Task: "T035 [P] [US2] Disambiguate _catalog_prices() in backend/app/services/usage.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2)
1. Completar Phase 1 (Setup) + Phase 2 (Foundational).
2. Completar Phase 3 (**US1** — cadastro de modelos `agy`, `GET /api/v1/harnesses`, UI dinâmica e agentes multi-harness) → **Checkpoint 1**: catálogo e agentes funcionais.
3. Completar Phase 4 (**US2** — adaptadores `claude` e `agy` no Runner, Discover e custo) → **Checkpoint 2**: execução real ponta a ponta com `agy`.

### Incremental Delivery
4. Completar Phase 5 (**US3** — detecção automática `PATH`, protocolo v10, `/runner` com chips, roteamento heterogêneo e fail-fast).
5. Completar Phase 6 (**US4** — garantias de retrocompatibilidade v9, `Agent.command` e isolamento de `--agent-command`).
6. Completar Phase 7 (Polish, suíte completa, `graphify update .` e `quickstart.md`).
