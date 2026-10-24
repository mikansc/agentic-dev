---
description: "Task list for 002-agent-catalog"
---

# Tasks: Catálogo de Agentes e Execuções Sem Escrita no Repositório

**Input**: Design documents from `/specs/002-agent-catalog/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md), [ADR-0001](adr-0001-agent-catalog-readonly-runs.md)

**Tests**: Incluídos. A constituição (princípio V) exige suítes pytest para todo endpoint REST e contrato WebSocket. As tarefas de teste de cada história vêm antes da implementação e devem falhar primeiro.

**Organization**: As tarefas são agrupadas por história de usuário. A Fase 2 troca o modelo inline pelo catálogo de ponta a ponta (dados, migração, dispatch e runner), para que o sistema continue funcionando depois dela. Cada história seguinte acrescenta uma capacidade que pode ser testada sozinha.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história de usuário da [spec](spec.md) (US1…US5)

## Path Conventions

Monorepo: `backend/app/`, `backend/tests/`, `backend/alembic/versions/`, `runner/agentic_runner/`, `runner/tests/`, `frontend/src/`.

Comandos de verificação:
- backend: `cd backend && uv run pytest && uv run mypy app`
- runner: `cd runner && uv run pytest && uv run mypy agentic_runner`
- frontend: `cd frontend && npm test && npm run typecheck`

---

## Phase 1: Setup

**Purpose**: Preparar o branch. Não há dependências novas (ver plan.md, Technical Context).

- [X] T001 Criar o branch `002-agent-catalog` a partir de `main` (mais recente que `001-core-platform`) e confirmar que as três suítes (backend, runner, frontend) passam antes de qualquer mudança.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Substituir os agentes inline por `agents` + `pipeline_steps` e trocar o protocolo para a v2, mantendo o comportamento atual: tudo continua rodando como antes, só que lendo do catálogo.

**⚠️ CRITICAL**: Nenhuma história começa antes do fim desta fase. A migração remove `stage_configs` e `column_configs.agents`.

- [X] T002 [P] Adicionar os enums `PipelineScope` (`phase`, `column`) e `AgentRunStatus` (`pending`, `running`, `success`, `failed`, `cancelled`, `skipped`) em `backend/app/models/enums.py`.
- [X] T003 Criar `backend/app/models/agent.py` com os modelos `Agent`, `PipelineStep` e `AgentRun`, seguindo os campos, constraints (`UNIQUE(project_id, name)`, `UNIQUE(project_id, scope, target, position)`, FK `agent_id` `RESTRICT` em steps e `SET NULL` em runs, `CHECK` de exatamente um entre `card_id` e `delivery_id`) e índices de [data-model.md](data-model.md). Use os mixins `UUIDPrimaryKey`/`Timestamps`, `JSONType` e `str_enum`.
- [X] T004 Remover a classe `StageConfig` e a coluna `ColumnConfig.agents` de `backend/app/models/stage_config.py`. Em `backend/app/models/project.py`, trocar a relação `stage_configs` por `agents` e `pipeline_steps` (cascade delete-orphan) e exportar os modelos novos em `backend/app/models/__init__.py`.
- [X] T005 Escrever a migração `backend/alembic/versions/0002_agent_catalog.py` (down_revision = a revisão de `0001_initial_schema.py`), em Python puro com `sa.table`, sem SQL de dialeto. O upgrade:
  - cria as 3 tabelas;
  - lê o JSON de `stage_configs.agents` e `column_configs.agents` por projeto;
  - deduplica pela tupla `(name, model, prompt, sorted(skills), command)`;
  - renomeia colisões para `"<name> (2)"`, `"(3)"`…;
  - liga `can_write=true` nos agentes que aparecem em alguma coluna;
  - insere os passos com `chain_previous = scope=='phase' and position>0`;
  - remove `column_configs.agents` e `stage_configs`.

  O downgrade recria `stage_configs` e `column_configs.agents` a partir de `pipeline_steps`+`agents` e remove as tabelas novas. Ver [research.md](research.md) R9.
- [X] T006 [P] Em `backend/app/schemas/agents.py`, substituir `AgentSpec` por:
  - `AgentSummary` (`name`, `model`, `skills`, `can_write`);
  - `StepWrite` (`agent_id`, `chain_previous=False`, `extra="forbid"`, aceitando e ignorando `agent`);
  - `StepRead` (`agent_id`, `chain_previous`, `agent: AgentSummary`);
  - `StepSpec` para o dispatch (`step_index`, `agent_id`, `version`, `name`, `model`, `prompt`, `skills`, `command`, `can_write`, `chain_previous`).
- [X] T007 Reescrever `backend/app/schemas/stage_config.py`: `PipelineRead.phases: dict[DeliveryPhase, list[StepRead]]`, `ColumnPipelineRead {steps: list[StepRead], auto_advance}`, `PipelineUpdate` com `StepWrite`. Validar que `chain_previous` é falso no índice 0 (erro com `loc` do passo). Ver [contracts/rest-api.md](contracts/rest-api.md).
- [X] T008 Em `backend/app/services/projects.py`:
  - remover a criação de `StageConfig` em `create_project`;
  - reescrever `get_pipeline` lendo `pipeline_steps` com join em `agents`, ordenado por `position`;
  - reescrever `update_pipeline` para substituir os passos de cada `(scope, target)` enviado, numa única transação;
  - adicionar `get_steps(session, project_id, scope, target) -> list[tuple[PipelineStep, Agent]]` para o orquestrador;
  - remover `get_stage_config` e ajustar `get_column_config`.
- [X] T009 Em `backend/app/schemas/ws_messages.py`:
  - adicionar `protocol_version: int = 1` a `RunnerRegister` e a constante `RUNNER_PROTOCOL_VERSION = 2`;
  - trocar `agents: list[AgentSpec]` por `steps: list[StepSpec]` em `JobDispatch` e `StageDispatch`.

  Ver [contracts/ws-protocol.md](contracts/ws-protocol.md).
- [X] T010 Em `backend/app/api/websocket.py`, recusar `RUNNER_REGISTER` com `protocol_version < RUNNER_PROTOCOL_VERSION`: enviar `ERROR` com `"Runner outdated: upgrade agentic-runner (protocol 2 required)"` e fechar com o código 4426.
- [X] T011 Em `backend/app/services/orchestrator.py`, fazer `trigger_column`, `_dispatch_card_job` e `run_stage` usarem `project_service.get_steps(...)` e montar `steps=[StepSpec(...)]` com o snapshot do agente (incluindo `version`). A condição "há agentes" passa a ser "há passos".
- [X] T012 [P] Em `runner/agentic_runner/client.py`, enviar `"protocol_version": 2` no `RUNNER_REGISTER` e logar de forma legível o `ERROR` de runner desatualizado antes de encerrar.
- [X] T013 Em `runner/agentic_runner/executor.py`, consumir `job["steps"]` no lugar de `job["agents"]` em `run_card_job` e `run_stage_job`:
  - incluir `## Output of the previous agent` só quando `step["chain_previous"]` for verdadeiro (inclusive em jobs de card);
  - fazer `run_stage_job` também usar `self._repo_lock`, conforme R2.
- [X] T014 [P] Atualizar os fixtures e o uso de `AGENT`/`agents` em `backend/tests/conftest.py`, `backend/tests/test_projects.py`, `backend/tests/test_deliveries.py` e `backend/tests/test_websocket_protocol.py` para criar agentes no banco e configurar pipelines por `agent_id`. Enquanto a API de agentes da US1 não existe, use um helper `make_agent()` que insere direto via sessão. Fazer `register()` enviar `protocol_version: 2`.
- [X] T015 [P] Atualizar `runner/tests/conftest.py` (`card_job` → `steps`) e `runner/tests/test_executor.py` para o formato `steps`, incluindo um teste de `chain_previous` ligado/desligado.
- [X] T016 Adicionar em `backend/tests/test_websocket_protocol.py` um teste de runner com `protocol_version` ausente → `ERROR` + close 4426. Rodar as suítes backend e runner e garantir que `test_migrations.py` (upgrade/check/downgrade) passa.

**Checkpoint**: Pipelines existentes rodam como antes, a partir do catálogo. As suítes backend e runner estão verdes. O frontend de pipelines está quebrado até a US2 (esperado).

---

## Phase 3: User Story 1 - Cadastro de Agentes em uma Tela Própria (Priority: P1) 🎯 MVP

**Goal**: Criar, listar, editar e excluir agentes do projeto numa aba própria, com `can_write` e proteção contra exclusão de agente em uso.

**Independent Test**: Na aba *Agentes*, criar, editar, listar e excluir um agente. Nome duplicado → erro. Agente em uso → exclusão bloqueada com a lista de usos. O agente não aparece em outro projeto (quickstart, cenários 1 e 6).

### Tests for User Story 1

- [X] T017 [P] [US1] Criar `backend/tests/test_agents.py` cobrindo:
  - POST 201 com `can_write=false` por padrão;
  - GET lista ordenada com `usage_count`;
  - GET por id com `usages`;
  - PATCH sobe `version` só em campo de execução;
  - nome duplicado → 409;
  - nome ou prompt vazio → 422;
  - agente de outro projeto → 404;
  - DELETE em uso → 409 com `usages`;
  - DELETE livre → 204.
- [X] T018 [P] [US1] Criar `frontend/src/components/agents/AgentCatalog.test.tsx`: lista agentes com selo "pode gravar"; criar abre `AgentForm` e envia POST; erro 409 aparece no formulário; excluir agente em uso mostra os usos retornados.

### Implementation for User Story 1

- [X] T019 [P] [US1] Adicionar a `backend/app/schemas/agents.py` os schemas `AgentCreate`, `AgentUpdate` (parcial), `AgentRead` (com `usage_count`), `AgentDetail` (com `usages: list[Usage]`) e `Usage`, com `extra="forbid"`, strip de nome e prompt e skills sem duplicatas.
- [X] T020 [US1] Criar `backend/app/services/agents.py`:
  - `list_agents`, `get_agent` (404 se for de outro projeto), `create_agent` e `update_agent` (sobe `version` quando muda `model`/`prompt`/`skills`/`command`/`can_write`);
  - conflito de nome → `ConflictError`;
  - `delete_agent` → `ConflictError` com `usages` se houver passos;
  - `usages_for(agent_id)`.

  Estender `backend/app/services/errors.py` se o `ConflictError` precisar carregar dados extras.
- [X] T021 [US1] Criar `backend/app/api/v1/agents.py` com as 5 rotas de [contracts/rest-api.md](contracts/rest-api.md), registrá-lo no router em `backend/app/main.py` e transmitir `AGENTS_CHANGED` (novo modelo em `backend/app/schemas/ws_messages.py`) após criar, editar ou excluir.
- [X] T022 [P] [US1] Adicionar os tipos `Agent`, `AgentInput`, `AgentUsage` e `AgentDetail` em `frontend/src/types/api.ts`, as funções `listAgents`, `getAgent`, `createAgent`, `updateAgent` e `deleteAgent` em `frontend/src/services/api.ts`, e `queryKeys.agents(projectId)` em `frontend/src/hooks/useWebSocket.ts`, invalidando-a no evento `AGENTS_CHANGED`.
- [X] T023 [P] [US1] Criar `frontend/src/components/agents/AgentForm.tsx`, um modal baseado em `frontend/src/components/layout/Modal.tsx` com os campos nome, descrição, modelo, prompt (TextArea), skills (entrada separada por vírgula, como em `AgentEditor`) e o toggle "Pode gravar no repositório" (desligado por padrão, com texto de ajuda). `command` fica numa seção "Avançado" recolhida. Mostra os erros 409/422 da API.
- [X] T024 [US1] Criar `frontend/src/components/agents/AgentCatalog.tsx`: lista os agentes (nome, modelo, skills, selo "pode gravar", contagem de uso), com botões de criar, editar e excluir. A exclusão bloqueada mostra "Usado em: Discovery #1, Doing #2…" a partir de `usages`. Use Styled Components e `styles/ui`.
- [X] T025 [US1] Adicionar a aba "Agentes" (ícone `Bot`, `TabId` `'agents'`) entre "Pipelines" e "Runner" em `frontend/src/components/layout/AppShell.tsx`, renderizando `AgentCatalog`.

**Checkpoint**: O catálogo funciona sozinho, e os testes de agents (backend e frontend) passam.

---

## Phase 4: User Story 2 - Montar Pipelines Selecionando Agentes (Priority: P1)

**Goal**: A tela de pipelines escolhe agentes por select, sem campo de prompt, mantendo a reordenação.

**Independent Test**: Com 2 agentes, adicionar ambos a uma fase via select, reordenar, salvar e recarregar: a ordem é mantida. Projeto sem agentes mostra o estado vazio com atalho (quickstart, cenário 2).

### Tests for User Story 2

- [X] T026 [P] [US2] Em `backend/tests/test_projects.py`, testar:
  - PUT do pipeline com `steps` e GET com `agent` embutido;
  - reordenação;
  - mesmo agente repetido no pipeline;
  - `agent_id` de outro projeto ou inexistente → 422 com `loc` do passo (FR-010);
  - atualização parcial preserva fases e colunas não enviadas.
- [X] T027 [P] [US2] Reescrever `frontend/src/components/settings/PipelineSettings.test.tsx`: o select lista os agentes do projeto; adicionar e reordenar passos e salvar envia `{agent_id}` na ordem; não existe campo de prompt; sem agentes, aparece o estado vazio com o botão "Cadastrar agente".

### Implementation for User Story 2

- [X] T028 [US2] Em `backend/app/services/projects.py` (`update_pipeline`), validar que todos os `agent_id` pertencem ao projeto antes de gravar, levantando um erro de validação mapeado para 422 com `loc` `["phases"|"columns", target, index, "agent_id"]`. O tratamento de erro deve ficar em `backend/app/api/v1/projects.py` ou num handler em `backend/app/main.py`.
- [X] T029 [P] [US2] Atualizar em `frontend/src/types/api.ts` os tipos `Pipeline`, `ColumnPipeline` e `PipelineStep` (`agent_id`, `chain_previous`, `agent: AgentSummary`) e remover `AgentSpec`.
- [X] T030 [US2] Criar `frontend/src/components/settings/StepEditor.tsx` (sortable via `useSortable`, como `AgentEditor`): handle de arrasto, número da ordem, `<select>` com os agentes do projeto, resumo (modelo e skills), selo "pode gravar" quando `agent.can_write`, link "abrir agente" que leva à aba Agentes, e botão de remover.
- [X] T031 [US2] Refatorar `frontend/src/components/settings/PipelineSettings.tsx` para usar `StepEditor` e a query `queryKeys.agents`: o botão "adicionar passo" cria um passo com o primeiro agente; salvar envia só `{agent_id, chain_previous}`; sem agentes, mostra o estado vazio com o atalho para a aba Agentes. Passar um callback `onOpenAgents` de `AppShell.tsx` para trocar de aba.
- [X] T032 [US2] Remover `frontend/src/components/settings/AgentEditor.tsx` e suas importações.

**Checkpoint**: US1 e US2 juntas entregam o fluxo "cadastrar uma vez, usar em vários pipelines". O frontend volta a passar no typecheck e nos testes.

---

## Phase 5: User Story 3 - Execução de Agente Sem Escrita no Repositório (Priority: P1)

**Goal**: Agentes sem `can_write` não deixam alterações no repositório. A resposta final, as skills chamadas, o status e os avisos de cada passo ficam registrados e visíveis no app.

**Independent Test**: Um agente sem escrita, com o prompt "crie NOTES.md", roda; `git status --porcelain` fica vazio; o app mostra a resposta e o aviso `write_attempt`. Um agente com escrita em `Doing` mantém as alterações e também mostra a resposta (quickstart, cenários 3 e 4).

### Tests for User Story 3

- [X] T033 [P] [US3] Criar `runner/tests/test_workspace_guard.py` com repositórios git temporários. Cenários:
  - arquivo novo é apagado;
  - arquivo rastreado modificado volta;
  - arquivo apagado volta;
  - alteração prévia do dev (suja antes) é preservada e volta ao conteúdo de antes;
  - arquivo staged pelo agente sai do índice;
  - commit do agente é desfeito (HEAD original);
  - troca de branch é desfeita;
  - caminhos ignorados pelo `.gitignore` não são tocados;
  - diretório sem git → `NotAGitRepository`.
- [X] T034 [P] [US3] Criar `runner/tests/test_agent_output.py` para o parser de stream-json: extrai `result` como resposta; coleta skills de `tool_use` com `name == "Skill"`, em ordem e com repetições; repassa texto do assistant como log; com `is_error` verdadeiro → falha; saída que não é JSON → fallback para stdout inteiro com skills vazio.
- [X] T035 [P] [US3] Estender `runner/tests/test_executor.py`:
  - passo sem `can_write` sob o guard emite `AGENT_RUN_FINISHED` com warning `write_attempt` e o repositório fica limpo;
  - passo com `can_write` mantém as alterações;
  - `AGENT_RUN_STARTED`/`FINISHED` saem em ordem por passo;
  - falha no passo 0 não emite nada para o passo 1;
  - o comando padrão recebe `--disallowedTools "Edit,Write,NotebookEdit"` só quando `can_write` for falso.
- [X] T036 [P] [US3] Em `backend/tests/test_websocket_protocol.py`, testar:
  - o dispatch cria linhas `pending` em `agent_runs` e transmite `AGENT_RUN_UPDATED`;
  - `AGENT_RUN_STARTED` → `running`;
  - `AGENT_RUN_FINISHED` persiste `output`, `skills_called`, `warnings`, `chained_input` e status;
  - `JOB_FINISHED` com falha marca os passos restantes como `skipped`;
  - runner desconectado marca o run `running` como `failed` com `runner_disconnected`;
  - `GET /cards/{id}/runs` e `GET …/stages/{phase}/runs` retornam os runs.
- [X] T037 [P] [US3] Criar `frontend/src/components/runs/AgentRunList.test.tsx`: mostra os passos agrupados por `job_id`, com nome do agente, status, resposta (expansível), skills e aviso `write_attempt` destacado, e atualiza ao receber `AGENT_RUN_UPDATED`.

### Implementation for User Story 3

- [X] T038 [P] [US3] Criar `runner/agentic_runner/tools/workspace_guard.py`, seguindo [research.md](research.md) R1:
  - `async snapshot(repo) -> Snapshot` guarda HEAD, branch, `git write-tree` e um mapa caminho → blob/ausente via `git status --porcelain=v1 -z --untracked-files=all` + `git hash-object -w`;
  - `async restore(repo, snap) -> list[str]` devolve os caminhos revertidos;
  - `NotAGitRepository` quando não for repositório.

  Reutilize `run_capture` de `runner/agentic_runner/tools/process.py`, estendendo-o se precisar passar stdin ou bytes.
- [X] T039 [P] [US3] Criar `runner/agentic_runner/tools/agent_output.py`: uma classe `AgentOutputParser` que recebe linhas de stdout, devolve o texto a logar, acumula `skills_called` e `final_output`/`is_error`, e cai para o modo stdout bruto quando a primeira linha não é JSON com `type`. Ver R3.
- [X] T040 [US3] Em `runner/agentic_runner/executor.py`:
  - trocar `DEFAULT_AGENT_COMMAND` para `claude -p --output-format stream-json --verbose {tool_flags} {prompt}`, com `render_command` preenchendo `tool_flags` com `--disallowedTools "Edit,Write,NotebookEdit"` quando `can_write` for falso (vazio caso contrário; `command` personalizado não recebe flags);
  - em `_run_agent`, usar `AgentOutputParser` sobre o stdout;
  - envolver passos sem `can_write` com `snapshot`/`restore`, falhando o passo com `"Read-only agent requires a git repository"` sem git;
  - emitir `AGENT_RUN_STARTED` e `AGENT_RUN_FINISHED` (`output`, `skills_called`, `warnings`, `chained_input`, `error`, timestamps);
  - usar `final_output` como resposta encadeada e como `STAGE_FINISHED.output`;
  - garantir a restauração também em cancelamento (`finally`).
- [X] T041 [US3] Em `backend/app/schemas/ws_messages.py`, adicionar `AgentRunStarted` e `AgentRunFinished` à união `RunnerMessage`, e criar o evento de navegador `AgentRunUpdated`. Em `backend/app/schemas/agents.py`, adicionar `AgentRunRead`.
- [X] T042 [US3] Em `backend/app/services/orchestrator.py`:
  - no dispatch (`_dispatch_card_job`, `run_stage`), criar uma linha `AgentRun` `pending` por passo, com `agent_snapshot`, e transmitir `AgentRunUpdated`;
  - adicionar `handle_agent_run_started`/`handle_agent_run_finished`, validando `job_id` e projeto, persistindo e transmitindo;
  - em `handle_job_finished`/`handle_stage_finished`, marcar os passos ainda `pending` como `skipped`;
  - em `on_runner_lost`/`recover_after_restart`, marcar os `running` como `failed` com `error="runner_disconnected"`.
- [X] T043 [US3] Em `backend/app/api/websocket.py`, rotear `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED` para os handlers novos do orquestrador.
- [X] T044 [US3] Adicionar `GET /cards/{card_id}/runs` em `backend/app/api/v1/cards.py` e `GET /projects/{project_id}/deliveries/{delivery_id}/stages/{phase}/runs` em `backend/app/api/v1/deliveries.py`, ordenados por `started_at desc, step_index asc`.
- [X] T045 [P] [US3] Adicionar o tipo `AgentRun` em `frontend/src/types/api.ts`, `getCardRuns`/`getStageRuns` em `frontend/src/services/api.ts` e `queryKeys.cardRuns`/`queryKeys.stageRuns` em `frontend/src/hooks/useWebSocket.ts`, com o tratamento de `AGENT_RUN_UPDATED` (upsert por `id`).
- [X] T046 [US3] Criar `frontend/src/components/runs/AgentRunList.tsx`: os runs agrupados por `job_id` (o mais recente primeiro), cada passo com agente (`agent_snapshot.name`, versão), `StatusBadge`, resposta expansível (texto pré-formatado), skills chamadas e avisos (`write_attempt` em destaque, com os caminhos revertidos).
- [X] T047 [US3] Integrar `AgentRunList` em `frontend/src/components/terminal/LogViewer.tsx` (detalhe do card), com as abas "Respostas" e "Logs", e em `frontend/src/components/delivery/StageEditor.tsx` (execuções da fase).

**Checkpoint**: Execuções sem escrita protegidas e registradas. Quickstart, cenários 3 e 4, passam manualmente.

---

## Phase 6: User Story 4 - Encadear o Resultado de um Agente no Próximo (Priority: P2)

**Goal**: Cada passo, exceto o primeiro, liga ou desliga o recebimento da resposta do passo anterior.

**Independent Test**: Num pipeline A → B, com o encadeamento ligado, o `chained_input` de B é a resposta de A. Com ele desligado, `chained_input` é nulo (quickstart, cenário 5).

### Tests for User Story 4

- [X] T048 [P] [US4] Em `backend/tests/test_projects.py`, testar `chain_previous=true` no passo 0 → 422 e a persistência e leitura do flag nos demais passos.
- [X] T049 [P] [US4] Em `runner/tests/test_executor.py`, testar o truncamento em `MAX_CHAIN_CHARS` com o warning `chain_input_truncated`, uma resposta anterior vazia encadeada sem falhar, e `chained_input` ausente quando o encadeamento está desligado.
- [X] T050 [P] [US4] Em `frontend/src/components/settings/PipelineSettings.test.tsx`, testar que o toggle "usar resposta do passo anterior" não aparece no primeiro passo, que ligá-lo envia `chain_previous: true`, e que reordenar e mover para a posição 0 zera o flag.

### Implementation for User Story 4

- [X] T051 [US4] Em `runner/agentic_runner/executor.py`, adicionar `MAX_CHAIN_CHARS = 100_000` e truncar a resposta encadeada com o warning `chain_input_truncated`. A resposta completa continua no `output` do passo anterior.
- [X] T052 [US4] Em `frontend/src/components/settings/StepEditor.tsx`, adicionar o toggle "Usar resposta do passo anterior" (oculto quando `index === 0`). Em `PipelineSettings.tsx`, forçar `chain_previous=false` no passo que ficar na posição 0 após reordenar ou remover.
- [X] T053 [US4] Em `frontend/src/components/runs/AgentRunList.tsx`, mostrar a "Entrada recebida do passo anterior" (`chained_input`, recolhida) e o aviso `chain_input_truncated`.

**Checkpoint**: Encadeamento configurável e visível.

---

## Phase 7: User Story 5 - Migração dos Pipelines Existentes (Priority: P3)

**Goal**: Garantir com testes que dados no formato antigo passam para o catálogo sem perda. A migração em si foi escrita na T005.

**Independent Test**: Semear o JSON antigo, rodar `alembic upgrade head` e verificar o catálogo, os passos, `can_write` e `chain_previous` (quickstart, cenário 7).

### Tests for User Story 5

- [X] T054 [P] [US5] Criar `backend/tests/test_migration_0002_data.py`: upgrade até `0001`; inserir dois projetos com `stage_configs.agents`/`column_configs.agents` em JSON (definições idênticas repetidas, mesmo nome com conteúdo diferente, agente só em fase, agente em fase e coluna); upgrade até `head`. Verificar:
  - deduplicação por projeto e isolamento entre projetos;
  - renomeação `"(2)"`;
  - `can_write` verdadeiro só nos agentes que aparecem em coluna;
  - ordem dos passos;
  - `chain_previous` ligado nas fases (exceto na posição 0) e desligado nas colunas;
  - downgrade reconstrói o JSON equivalente.

### Implementation for User Story 5

- [X] T055 [US5] Corrigir em `backend/alembic/versions/0002_agent_catalog.py` o que a T054 revelar e validar a migração contra PostgreSQL com `AGENTIC_TEST_DATABASE_URL=postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_test uv run pytest tests/test_migrations.py tests/test_migration_0002_data.py`.

**Checkpoint**: SC-005 verificado. Todas as histórias completas.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T056 [P] Atualizar `README.md`: protocolo v2 (`protocol_version`, `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED`), o comando padrão novo do runner, a aba Agentes, a regra "pode gravar no repositório" e a limitação de caminhos ignorados pelo `.gitignore`.
- [X] T057 [P] Mudar o status do ADR para `Accepted` em `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md` e registrar desvios de implementação, se houver.
- [X] T058 Remover restos do modelo antigo (`AgentSpec`, `AGENTIC_SKILLS`/`AGENTIC_PROMPT` mantidos só se ainda forem usados), procurando com `grep -rn "AgentSpec\|\"agents\"" backend runner frontend/src`.
- [X] T059 Rodar as três suítes e os typechecks (`uv run mypy app`, `uv run mypy agentic_runner`, `npm run typecheck`) e executar manualmente os cenários 1–8 de [quickstart.md](quickstart.md).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Fase 1)**: sem dependências.
- **Foundational (Fase 2)**: depende da Setup e bloqueia todas as histórias.
- **US1 (Fase 3)**: depende da Fase 2.
- **US2 (Fase 4)**: depende da Fase 2. No frontend, usa a query e os tipos de agentes da US1 (T022), então é melhor começar depois da T022.
- **US3 (Fase 5)**: depende da Fase 2. É independente de US1 e US2 no backend e no runner. No frontend, só toca `LogViewer`/`StageEditor`.
- **US4 (Fase 6)**: depende da Fase 2 (o runner já honra o flag desde a T013). A T052 depende da T030 (US2), e a T053 depende da T046 (US3).
- **US5 (Fase 7)**: depende só da T005. Pode rodar em paralelo com qualquer história.
- **Polish (Fase 8)**: depende de todas as histórias.

### User Story Dependencies

```text
Setup ─▶ Foundational ─┬─▶ US1 ─▶ US2 ─┐
                       ├─▶ US3 ────────┼─▶ US4 ─▶ Polish
                       └─▶ US5 ────────┘
```

### Within Each User Story

- Os testes vêm primeiro e devem falhar antes da implementação.
- Ordem: schemas → serviços → rotas/WS → tipos do frontend → componentes → integração.

### Parallel Opportunities

- Fase 2: T002, T006, T012 em paralelo; T014 e T015 em paralelo depois de T011/T013.
- US1: T017, T018, T019, T022, T023 em paralelo.
- US3: todos os testes (T033–T037) em paralelo; T038 e T039 em paralelo (runner) enquanto T041–T044 andam no backend.
- US5 pode ser feita por outra pessoa em paralelo a US1–US3.

---

## Parallel Example: User Story 3

```bash
# Testes primeiro, todos em arquivos diferentes:
Task: "T033 runner/tests/test_workspace_guard.py"
Task: "T034 runner/tests/test_agent_output.py"
Task: "T036 backend/tests/test_websocket_protocol.py (agent_runs)"
Task: "T037 frontend/src/components/runs/AgentRunList.test.tsx"

# Depois, runner e backend em paralelo:
Task: "T038 runner/agentic_runner/tools/workspace_guard.py"
Task: "T039 runner/agentic_runner/tools/agent_output.py"
Task: "T041 backend/app/schemas/ws_messages.py"
```

---

## Implementation Strategy

### MVP First

1. Fase 1 + Fase 2: catálogo no banco, migração e protocolo v2. O sistema funciona como antes.
2. Fase 3 (US1): aba Agentes.
3. Fase 4 (US2): pipelines por select. **Parar e validar**: o pedido de interface ("selecionar o agente via select") está atendido.

O MVP precisa de US1 + US2 juntas, porque a Fase 2 deixa o frontend de pipelines quebrado até a US2.

### Incremental Delivery

1. MVP (US1 + US2) → deploy.
2. US3 (execução sem escrita + registro de respostas) → deploy. O runner precisa ser atualizado junto.
3. US4 (encadeamento configurável na UI) → deploy.
4. US5 garante a migração com testes. Rode antes do primeiro deploy em produção com dados reais.

### Atenção no deploy

A Fase 2 já sobe o protocolo para v2: o runner de cada desenvolvedor precisa ser atualizado no mesmo deploy do backend (ver ADR-0001).

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Faça um commit por tarefa ou por grupo lógico, com a suíte do subsistema verde.
- Mudanças de protocolo ou schema fora do que o ADR-0001 descreve exigem atualizar o ADR.
