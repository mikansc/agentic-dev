---

description: "Task list for 007-editable-delivery-phases"
---

# Tasks: Fases de Entrega Editáveis

**Input**: Design documents from `/specs/007-editable-delivery-phases/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md), [ADR-0005](adr-0005-editable-delivery-phases.md)

**Tests**: Incluídos. A constituição (princípio V) exige testes pytest para toda rota REST e contrato WebSocket, e o [quickstart.md](quickstart.md#testes-automatizados) lista a cobertura mínima.

**Organization**: Tarefas agrupadas por história de usuário (US1–US3 de [spec.md](spec.md)), todas P1.

- A fase Foundational troca o enum `DeliveryPhase` por fases configuráveis **sem mudar o comportamento**.
- A US1 adiciona a edição.
- A US2 adiciona o bloqueio por entregas ativas.
- A US3 adiciona o arquivamento permanente e o snapshot.

US1 e US2 só podem ir para produção juntas: sem o bloqueio, a edição é insegura. Elas ficam separadas para facilitar teste e revisão.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1–US3)

## Path Conventions

Três projetos na raiz: `backend/`, `frontend/` e `runner/` (este com uma mudança mínima). Os comandos de teste estão em [quickstart.md](quickstart.md#testes-automatizados).

---

## Phase 1: Setup

**Purpose**: Partir de uma base verde.

- [X] T001 Criar a branch `007-editable-delivery-phases` a partir de `main`. Depois, rodar:
  - `cd backend && uv run pytest && uv run mypy app`;
  - `cd frontend && npm test && npm run typecheck`;
  - `cd runner && uv run pytest`.

  Tudo precisa passar. Se algo falhar, registrar a falha e parar.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tabela `delivery_phases` com seed, e o enum `DeliveryPhase` substituído por keys `str` em todo o backend e no frontend. Nenhum comportamento visível muda: os projetos continuam com as 5 fases padrão. Fazer em um commit separado, que é um refactor puro (plan, Implementation Notes 1).

**⚠️ CRITICAL**: Nenhuma história começa antes do fim desta fase.

- [X] T002 Em `backend/app/models/enums.py`:
  - remover `class DeliveryPhase` e `REFINEMENT_PHASES`;
  - acrescentar `TASK_BREAKDOWN = "task_breakdown"`, `EXECUTION = "execution"`, `FIXED_PHASES = (TASK_BREAKDOWN, EXECUTION)` e `DEFAULT_PHASES: tuple[tuple[str, str], ...] = (("discovery", "Discovery"), ("technical_studies", "Estudos Técnicos"), ("technical_decisions", "Decisões Técnicas"), (TASK_BREAKDOWN, "Lista de Tarefas"), (EXECUTION, "Execução"))`;
  - acrescentar `PHASE_KEY_MAX = 40` e `PHASE_NAME_MAX = 60`.

  Manter `DeliveryArchiveAction.UNARCHIVE`. Atualizar os exports em `backend/app/models/__init__.py`.
- [X] T003 [P] Criar `backend/app/models/delivery_phase.py` com `DeliveryPhaseConfig(UUIDPrimaryKey, Timestamps, Base)`, `__tablename__ = "delivery_phases"`:
  - `project_id`: FK para `projects.id`, `ON DELETE CASCADE`, indexada;
  - `key`: `String(40)`;
  - `name`: `String(60)`;
  - `position`: `Integer`;
  - `__table_args__ = (UniqueConstraint("project_id", "key"), UniqueConstraint("project_id", "position"))`;
  - uma property `fixed`, que vale `self.key in FIXED_PHASES`.

  Exportar em `backend/app/models/__init__.py`. Ver [data-model.md](data-model.md#tabela-nova-delivery_phases).
- [X] T004 Em `backend/app/models/project.py`:
  - acrescentar `phases_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")`;
  - acrescentar `phases: Mapped[list["DeliveryPhaseConfig"]] = relationship(cascade="all, delete-orphan", order_by="DeliveryPhaseConfig.position")`.
- [X] T005 Trocar `Mapped[DeliveryPhase]` por `Mapped[str]` (`String(32)`, mesmo tamanho do `str_enum` atual) em `Delivery.phase` e `DeliveryStageData.phase`, em `backend/app/models/delivery.py`, e em `DeliveryArchiveEvent.phase`, em `backend/app/models/delivery_archive.py`. O default de `Delivery.phase` passa a ser `"discovery"`. Em `delivery.py`, acrescentar também `report_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)`, com o comentário "Immutable audit copy of the report, written when archived (ADR-0005)".
- [X] T006 Criar `backend/alembic/versions/0004_editable_delivery_phases.py` (`revision = "0004"`, `down_revision = "0003"`). O upgrade:
  - cria `delivery_phases` com os dois `UniqueConstraint`;
  - adiciona `projects.phases_version` (`server_default="0"`) e `deliveries.report_snapshot` (JSON, com variante JSONB no PostgreSQL, nullable), usando `op.batch_alter_table` para o SQLite;
  - lê todos os `projects.id` e faz `op.bulk_insert` das 5 linhas de `DEFAULT_PHASES` por projeto, com `uuid.uuid4()` gerado em Python e `created_at`/`updated_at = now`. Os valores de seed ficam copiados literalmente na migração, sem importar `app.models.enums`, porque migrações ficam congeladas.

  O downgrade remove tudo na ordem inversa. `backend/tests/test_migrations.py` precisa continuar passando.
- [X] T007 [P] Criar `backend/tests/test_migration_0004_data.py`, seguindo o padrão de `backend/tests/test_migration_0002_data.py`. Ele migra até `0003`, insere 2 projetos e 1 entrega arquivada, migra até `0004` e verifica:
  - 5 fases por projeto, com os nomes e as posições de `DEFAULT_PHASES`;
  - `phases_version = 0`;
  - `report_snapshot IS NULL`.
- [X] T008 Criar `backend/app/services/delivery_phases.py` com as funções de leitura abaixo. Essas funções são a única fonte da ordem das fases.
  - `async def ordered_phases(session, project_id) -> list[DeliveryPhaseConfig]`: ordenadas por `position`;
  - `async def phase_names(session, project_id) -> dict[str, str]`: key → nome;
  - `def next_phase(phases, current_key) -> DeliveryPhaseConfig | None`;
  - `def seed_defaults(project) -> None`: acrescenta as 5 `DeliveryPhaseConfig` de `DEFAULT_PHASES` a `project.phases`.
- [X] T009 Em `backend/app/services/projects.py`:
  - `create_project` chama `seed_defaults(project)` antes do commit (FR-002);
  - `get_pipeline` passa a iterar `ordered_phases`, excluindo `EXECUTION`;
  - `_validate_agents` e `update_pipeline` passam a tratar `data.phases` como `dict[str, list[StepWrite]]`;
  - remover o import de `DeliveryPhase`.

  A validação de keys desconhecidos fica para T021.
- [X] T010 Em `backend/app/schemas/stage_config.py`:
  - trocar `DeliveryPhase` por `str`;
  - `PipelineRead.phases` vira `list[PhasePipelineRead]`, com `key: str`, `name: str` e `steps: list[StepRead]`, conforme [contracts/rest-api.md](contracts/rest-api.md#pipeline-alterado);
  - `PipelineUpdate.phases` continua `dict[str, list[StepWrite]]`.

  Ajustar `get_pipeline` (T009) para montar a lista.
- [X] T011 Em `backend/app/services/deliveries.py`:
  - `create_delivery` usa a fase `position = 0` de `ordered_phases` como `phase` e como primeira etapa;
  - `stage_of` recebe `phase: str`;
  - `update_stage` e `approve_stage` comparam com `TASK_BREAKDOWN`;
  - `advance_delivery` usa `next_phase(await ordered_phases(...), delivery.phase)` e compara o próximo key com `EXECUTION`;
  - atualizar a docstring do módulo ("Delivery lifecycle: the project's configured phases, ending in Task Breakdown -> Execution").
- [X] T012 [P] Em `backend/app/schemas/delivery.py`, trocar `DeliveryPhase` por `str` e acrescentar `phase_name: str` a `DeliverySummary` e `DeliveryRead`. Preencher o campo nas rotas de `backend/app/api/v1/deliveries.py` com `phase_names(session, project_id)`, por um helper `_with_phase_name(summary, names)`, para não fazer uma consulta por entrega.
- [X] T013 [P] Em `backend/app/schemas/ws_messages.py`, trocar `DeliveryPhase` por `str` com `Field(max_length=40)` em `StageDispatch`, `StageLogEvent`, `DeliveryEvent` e nas mensagens runner → cloud que carregam `phase` (`LogStream`, `StageFinished`).
- [X] T014 Em `backend/app/api/v1/deliveries.py`, trocar o path param `phase: DeliveryPhase` por `phase: str` nas 4 rotas `…/stages/{phase}`. Cada rota chama `service.stage_of`, que já responde 404 para uma etapa inexistente. Na listagem de runs, comparar `AgentRun.target == phase`.
- [X] T015 [P] Em `backend/app/services/orchestrator.py`, trocar `stage.phase.value` por `stage.phase` e `DeliveryPhase.TASK_BREAKDOWN` por `TASK_BREAKDOWN`. Por enquanto, manter `context` indexado por key. A mudança para nomes vem na T027.
- [X] T016 [P] Em `backend/app/services/agents.py`, substituir `_TARGET_ORDER` por uma ordem calculada por projeto: as keys de `ordered_phases(session, agent.project_id)` e depois as de `KanbanColumn`. Acrescentar `target_name: str` a `Usage` em `backend/app/schemas/agents.py`: nome da fase, ou `target` para as colunas, já que o rótulo da coluna é do frontend.
- [X] T017 [P] Em `backend/app/services/delivery_report.py` e `backend/app/schemas/delivery_report.py`:
  - trocar `DeliveryPhase` por `str`;
  - `build_report` itera `ordered_phases` do projeto da entrega, exceto `EXECUTION`, e acrescenta no fim as etapas cujo key não está na configuração, com `name = key`;
  - acrescentar `name: str` e `position: int` a `StageReport`, `target_name: str` a `RunResult` e `RunSummaryItem`, e `phase_name: str` a `ArchiveEventRead`;
  - `TARGET_ORDER` passa a vir da ordem do projeto, depois as colunas.

  Os nomes saem de um único `phase_names(...)`, e o número fixo de consultas é mantido.
- [X] T018 Ajustar os testes existentes que importam `DeliveryPhase`, com strings literais: `backend/tests/test_delivery_report.py`, `test_deliveries.py`, `test_projects.py`, `test_websocket_protocol.py` e `test_delivery_archive.py`. Atualizar `backend/tests/conftest.py` se ele criar projetos sem passar por `create_project`, para que tenham as fases padrão. Toda a suíte e `uv run mypy app` precisam ficar verdes, sem mudar nenhuma asserção de comportamento.
- [X] T019 Frontend, em `frontend/src/types/api.ts`:
  - remover `DELIVERY_PHASES`, `PHASE_LABELS` e `RefinementPhase`;
  - `type DeliveryPhase = string`;
  - acrescentar `interface ProjectPhase { key: string; name: string; position: number; fixed: boolean; agent_count: number }` e `interface PhaseConfig { version: number; editable: boolean; active_deliveries: number; phases: ProjectPhase[] }`;
  - acrescentar `phase_name: string` a `DeliverySummary`;
  - `Pipeline.phases` vira `{ key: string; name: string; steps: PipelineStep[] }[]`;
  - acrescentar `target_name: string` a `AgentUsage` e aos tipos de relatório;
  - `usageLabel` usa `usage.target_name` para `scope === 'phase'`.

  Em `frontend/src/services/api.ts`, acrescentar `getPhases(projectId)`. Criar `frontend/src/hooks/useProjectPhases.ts` (`useQuery`, chave `['phases', projectId]`).
- [X] T020 Frontend: trocar os usos de `PHASE_LABELS` e `DELIVERY_PHASES` pelos dados do servidor.
  - `frontend/src/components/delivery/PhaseStepper.tsx`, `DeliveriesView.tsx` e `StageEditor.tsx` usam `useProjectPhases`.
  - `frontend/src/components/delivery/DeliveryReport.tsx` usa `stage.name`, `target_name` e `phase_name` do próprio relatório.
  - `frontend/src/components/settings/PipelineSettings.tsx` itera `pipeline.phases` (lista) e usa `DraftKey = \`phase:${string}\``.

  Atualizar os testes desses componentes e os mocks em `frontend/src/test/` para incluir `phases`. `npm test && npm run typecheck` precisam ficar verdes.

- [X] T020a Adiantado da US1 (T023/T025/T026), porque T019/T020 dependem dele: `GET /projects/{id}/phases` somente leitura, com `backend/app/schemas/phases.py` (`PhaseRead`, `PhaseConfigRead`), `get_config` e `active_delivery_count` em `backend/app/services/delivery_phases.py` (já com `editable`/`active_deliveries` reais), a rota em `backend/app/api/v1/phases.py` e testes em `backend/tests/test_delivery_phases.py`. Inclui também um teste de frontend do stepper com uma fase customizada (`DeliveriesView.test.tsx`).

**Checkpoint**: Suítes de backend, frontend e runner verdes, e a aplicação se comporta exatamente como antes. As fases vêm de `delivery_phases`.

**Notas da implementação**:
- `PipelineRead.phases` deixa de incluir `execution`, cujo pipeline de fase nunca rodava; os agentes de Execução ficam nas colunas.
- O relatório continua listando `execution` como etapa, igual à feature 004.
- O relatório passou de 5 para 6 consultas fixas (fases do projeto). O teste de desempenho foi ajustado de `<= 5` para `<= 6`.

---

## Phase 3: User Story 1 - Editar as fases de entrega do projeto (Priority: P1) 🎯 MVP (junto com a US2)

**Goal**: Adicionar, renomear e remover fases na aba "Fases da entrega", com salvamento atômico. As fases fixas só podem ser renomeadas. Novas entregas seguem a nova sequência.

**Independent Test**: Em um projeto sem entregas, salvar uma lista com uma fase nova depois de Discovery, outra renomeada e uma removida. Recarregar e conferir. Criar uma entrega e avançar até Execution, passando pela fase nova e gerando os cards ao sair de "Lista de Tarefas".

### Tests for User Story 1

- [X] T021 [P] [US1] Criar `backend/tests/test_delivery_phases.py` cobrindo as linhas "Edição" e "Fluxo" de [quickstart.md](quickstart.md#testes-automatizados):
  - **`GET /phases`**: formato do contrato, `fixed` e `agent_count`;
  - **PUT que adiciona, renomeia e remove**: a resposta, os `pipeline_steps` da removida apagados e o agente ainda presente em `GET /agents`;
  - **casos 422**: nome vazio ou com só espaços; 61 caracteres; duplicado por `casefold`; sem `task_breakdown`; `execution` fora do fim; fase nova depois de `task_breakdown`; 13 itens; fases existentes reordenadas; key desconhecido ou repetido;
  - **só as 2 fixas**: 200;
  - **`phases_version`**: incrementa a cada PUT;
  - **`PUT /pipeline` com key inexistente ou `execution`**: 422 `unknown_phase`;
  - **entrega nova**: percorre as fases configuradas, e sair de `task_breakdown` renomeada gera os cards.
- [X] T022 [P] [US1] Em `backend/tests/test_websocket_protocol.py`, acrescentar dois testes:
  - `PUT /phases` emite `PHASES_UPDATED{project_id, version}`;
  - `STAGE_DISPATCH` de uma fase nova traz `phase` = key, `phase_name` = nome e `context` indexado pelos nomes das fases aprovadas.

### Implementation for User Story 1

- [X] T023 [P] [US1] Acrescentar a `backend/app/schemas/phases.py` (que já tem `PhaseRead`/`PhaseConfigRead` desde a T020a) conforme [contracts/rest-api.md](contracts/rest-api.md#fases-do-projeto), com `extra="forbid"` nos modelos de escrita:
  - `PhaseRead`: `key`, `name`, `position`, `fixed`, `agent_count`;
  - `PhaseConfigRead`: `version`, `editable`, `active_deliveries`, `phases`;
  - `PhaseWrite`: `key: str | None = None`, `name: str`, com `strip` e de 1 a 60 caracteres;
  - `PhaseConfigUpdate`: `version: int`, `phases: list[PhaseWrite]`, com no mínimo 2 e no máximo 12 itens.
- [X] T024 [P] [US1] Em `backend/app/services/errors.py`, acrescentar `PhasesChangedError(ConflictError)`, com `code = "phases_changed"` e `extra` com `version`, e `UnknownPhaseError(ValidationFailed)`, com `code = "unknown_phase"`.
- [X] T025 [US1] Em `backend/app/services/delivery_phases.py`, implementar:
  - `get_config` já existe (T020a).
  - **`async def replace_phases(session, project_id, data) -> PhaseConfigRead`**, nesta ordem:
    1. carrega o projeto;
    2. se `data.version != project.phases_version`, lança `PhasesChangedError`;
    3. valida as regras de [research.md](research.md) R3 e lança `ValidationFailed` com `errors[].loc = ["body", "phases", i, "name"]` ou `["body", "phases"]`;
    4. gera `p_{secrets.token_hex(4)}` para itens sem key;
    5. apaga as `DeliveryPhaseConfig` do projeto, faz `flush` e reinsere com as novas posições;
    6. apaga os `PipelineStep` com `scope=PHASE` e `target` nos keys removidos;
    7. faz `phases_version += 1`, commit e broadcast de `PhasesUpdatedEvent`.
- [X] T026 [US1] Acrescentar `PUT /projects/{project_id}/phases` (`response_model=PhaseConfigRead`) a `backend/app/api/v1/phases.py`, onde o `GET` já existe (T020a). Acrescentar `class PhasesUpdatedEvent(_Msg)` (`type="PHASES_UPDATED"`, `project_id`, `version`) em `backend/app/schemas/ws_messages.py`.
- [X] T027 [US1] Em `backend/app/services/projects.py`, `_validate_agents` passa a rejeitar chaves de `data.phases` que não sejam keys do projeto ou que sejam `EXECUTION`, com `UnknownPhaseError` e `loc = ["phases", key]`. Em `backend/app/services/orchestrator.py`, no `STAGE_DISPATCH`:
  - preencher `phase_name`;
  - indexar `context` pelo nome das fases aprovadas, na ordem de `ordered_phases`.

  Acrescentar `phase_name: str | None = None` a `StageDispatch` em `backend/app/schemas/ws_messages.py`.
- [X] T028 [P] [US1] Em `runner/agentic_runner/executor.py`, usar `job.get("phase_name") or job["phase"]` no cabeçalho `## Current phase:`. Manter a comparação `job["phase"] == "task_breakdown"`. Acrescentar a `runner/tests/test_executor.py` um caso com `phase_name` e outro sem, para garantir a compatibilidade.
- [X] T029 [P] [US1] Em `frontend/src/services/api.ts`, acrescentar `updatePhases(projectId, body: { version: number; phases: { key?: string; name: string }[] })`. Em `frontend/src/hooks/useWebSocket.ts`, tratar `PHASES_UPDATED` invalidando `['phases', projectId]`, `['pipeline', projectId]` e `['agents', projectId]`, e acrescentar o tipo ao `ServerEvent` em `frontend/src/types/api.ts`.
- [X] T030 [US1] Criar `frontend/src/components/settings/PhaseListEditor.tsx`, em Styled Components, sem Tailwind:
  - edita uma cópia local de `PhaseConfig.phases`;
  - nome editável inline, com contador até 60 caracteres e erros de validação por campo;
  - botão "Remover" apenas para `!fixed`, com diálogo de confirmação "Esta fase tem N agentes configurados; essa configuração será perdida. Os agentes continuam no catálogo.";
  - botão "Adicionar fase", com nome e seletor de posição limitado a "antes de …" para as posições de 0 a `N-2`;
  - "Salvar" envia a lista inteira com `version`, e "Descartar" restaura;
  - mapeia o `422` para os campos e o `409 phases_changed` para o aviso "A configuração de fases mudou. Recarregue para continuar".

  Quando chega um `PHASES_UPDATED` com outra `version` e há rascunho sujo, o rascunho é mantido e o mesmo aviso aparece.
- [X] T031 [US1] Em `frontend/src/components/settings/PipelineSettings.tsx`, renderizar `PhaseListEditor` no topo da aba "Fases da entrega", com o editor de agentes por fase abaixo, iterando as fases da configuração.
- [X] T032 [P] [US1] Criar `frontend/src/components/settings/PhaseListEditor.test.tsx` cobrindo:
  - adicionar, renomear e remover, e o corpo enviado no PUT;
  - fases fixas sem "Remover";
  - posição de uma fase nova limitada a antes de "Lista de Tarefas";
  - erro 422 exibido no campo;
  - 409 `phases_changed` mostrando o aviso.

  Atualizar `frontend/src/hooks/useWebSocket.test.ts` com o novo evento.

**Checkpoint**: Fases editáveis de ponta a ponta. **Ainda não é seguro implantar**: falta o bloqueio por entregas ativas (US2).

**Notas da implementação**:
- O `PhaseListEditor` também aparece quando o projeto ainda não tem agentes, acima do aviso "Nenhum agente cadastrado", porque editar fases não depende de agentes.
- Validado no app real (backend em SQLite descartável): adicionar, renomear e remover fases, salvar (pipeline da fase removida apagado) e o aviso de configuração alterada chegando via `PHASES_UPDATED`.

---

## Phase 4: User Story 2 - Bloquear a edição enquanto houver entregas ativas (Priority: P1)

**Goal**: Adicionar, remover e renomear fases só é aceito sem entregas ativas, sem corrida com a criação de entrega. A configuração de agentes continua livre.

**Independent Test**: Com uma entrega ativa, os controles ficam desabilitados com a mensagem, e um PUT direto recebe 409 `phases_locked`. Ao arquivar a entrega, a aba é liberada sem recarregar a página.

### Tests for User Story 2

- [X] T033 [P] [US2] Em `backend/tests/test_delivery_phases.py`, acrescentar:
  - **com 1 entrega ativa**: `GET` devolve `editable=false` e `active_deliveries=1`, e o `PUT` responde 409 `phases_locked` com `active_deliveries` e nenhuma mudança (fases, `phases_version`, `pipeline_steps`);
  - **com a entrega arquivada ou excluída**: `editable=true`;
  - **ordem dos erros**: com entrega ativa e `version` errado, a resposta é `phases_locked`;
  - **`PUT /pipeline` com entrega ativa**: 200 (FR-011).
- [X] T034 [P] [US2] Criar em `backend/tests/test_delivery_phases.py` um teste de corrida marcado para rodar só em PostgreSQL. Seguir o padrão de skip usado na suíte, ou `pytest.mark.skipif` sem `DATABASE_URL` postgres. O teste dispara `create_delivery` e `replace_phases` em sessões concorrentes e verifica que, ou a entrega existe e o PUT falhou com `phases_locked`, ou o PUT aplicou e a entrega começou na fase `position=0` da nova configuração.

### Implementation for User Story 2

- [X] T035 [P] [US2] Em `backend/app/services/errors.py`, acrescentar `PhasesLockedError(ConflictError)`, com `code = "phases_locked"` e `extra` com `active_deliveries`.
- [X] T036 [US2] Em `backend/app/services/delivery_phases.py`:
  - acrescentar `async def lock_project(session, project_id) -> Project`, com `select(Project).where(...).with_for_update()` (`active_delivery_count` já existe, T020a);
  - `replace_phases` passa a começar com `lock_project` e, se `active_delivery_count > 0`, lança `PhasesLockedError` antes da checagem de versão;
- [X] T037 [US2] Em `backend/app/services/deliveries.py`, `create_delivery` passa a chamar `lock_project` como primeira consulta, antes de ler `ordered_phases` (research R4).
- [X] T038 [P] [US2] Em `frontend/src/hooks/useWebSocket.ts`, invalidar também `['phases', projectId]` em `DELIVERY_UPDATED` e `DELIVERY_DELETED`. Em `frontend/src/components/delivery/` (criação de entrega), invalidar `['phases', projectId]` no `onSuccess` da mutação de criação.
- [X] T039 [US2] Em `frontend/src/components/settings/PhaseListEditor.tsx`, quando `editable === false`:
  - desabilitar renomear, remover, adicionar e salvar;
  - mostrar o aviso "Arquive ou exclua as {active_deliveries} entregas ativas para editar as fases" (singular para 1);
  - mapear o `409 phases_locked` do salvamento para o mesmo aviso, recarregando a configuração.

  O editor de agentes em `PipelineSettings.tsx` continua habilitado.
- [X] T040 [P] [US2] Em `frontend/src/components/settings/PhaseListEditor.test.tsx`, acrescentar:
  - controles desabilitados e mensagem com contagem quando `editable=false`;
  - liberação após `DELIVERY_UPDATED` com nova resposta do `GET`;
  - 409 `phases_locked` no salvamento.

**Checkpoint**: US1 + US2 podem ir para produção.

**Notas da implementação**:
- A corrida da T034 roda só com `AGENTIC_TEST_DATABASE_URL` apontando para PostgreSQL. Foi validada num banco descartável: passa com o lock e falha sem ele (a entrega nascia em `discovery`, já removida).
- Não existe evento de criação de entrega no WebSocket, então outras abas só percebem a nova entrega ativa ao salvar: o `409 phases_locked` marca a configuração como bloqueada na hora e recarrega o `GET /phases`. O rascunho é mantido, e só "Descartar" fica habilitado.
- Arquivar ou excluir a última entrega ativa libera a aba ao vivo, via `DELIVERY_UPDATED`/`DELIVERY_DELETED`.

---

## Phase 5: User Story 3 - Fim do desarquivamento e registro de auditoria do relatório (Priority: P1)

**Goal**: Arquivar passa a ser permanente e grava, atomicamente, um snapshot completo e imutável do relatório, que é a fonte do relatório exibido. Entregas já arquivadas recebem o snapshot ao subir o app.

**Independent Test**: Arquivar uma entrega e conferir que o snapshot existe e é igual ao `GET …/report`. Renomear e remover fases e conferir que o relatório e o snapshot não mudam. `unarchive` responde 409 para qualquer usuário, e não há botão "Desarquivar".

### Tests for User Story 3

- [X] T041 [P] [US3] Em `backend/tests/test_delivery_archive.py`:
  - **substituir** os testes de desarquivamento por: `POST …/unarchive` responde 409 `delivery_archive_permanent` para admin e não admin, e a entrega continua arquivada; `GET /me` de admin devolve `permissions == ["delivery.delete"]`;
  - **snapshot ao arquivar**: `report_snapshot` tem `schema_version=1`, `backfilled=false`, `generated_at` e `report` igual ao `GET …/report`;
  - **atomicidade**: com `build_report` forçado a lançar exceção via `monkeypatch`, o arquivamento falha e a entrega continua ativa, sem evento `archive`;
  - **imutabilidade**: depois de `PUT /phases` (renomear e remover), `PUT /pipeline`, `PATCH` de projeto e edição de agente, o `report_snapshot` continua igual ao original (comparação de `dict`);
  - **relatório após o renomeio**: `GET …/report` mostra os nomes antigos;
  - **exclusão**: excluir a entrega remove o snapshot junto.
- [X] T042 [P] [US3] Em `backend/tests/test_delivery_archive.py`, testar `backfill_report_snapshots`:
  - uma entrega arquivada com `report_snapshot = NULL`, gravado direto no banco, recebe o snapshot com `backfilled=true`;
  - uma segunda execução não altera nada;
  - uma falha forçada em uma entrega não impede as outras;
  - `GET …/report` de uma arquivada sem snapshot gera e grava o snapshot na hora.
- [X] T043 [P] [US3] Em `backend/tests/test_delivery_report.py`, testar:
  - `stages[]` com `name` e `position` na ordem do projeto;
  - etapa órfã (key fora da configuração) no fim com `name = key`;
  - `target_name` em `run_summary` e `latest_runs`;
  - `phase_name` no histórico de arquivamento.

### Implementation for User Story 3

- [X] T044 [P] [US3] Em `backend/app/core/permissions.py`, remover `DELIVERY_UNARCHIVE`. Em `backend/app/services/errors.py`, acrescentar `ArchivePermanentError(ConflictError)`, com `code = "delivery_archive_permanent"`.
- [X] T045 [US3] Em `backend/app/services/delivery_archive.py`:
  - **remover** `unarchive_delivery`;
  - **em `archive_delivery`**, depois de `session.add(DeliveryArchiveEvent(...))`, fazer `await session.flush()`, `report = await build_report(session, delivery.id)` e `UPDATE deliveries SET report_snapshot = :env WHERE id = :id AND report_snapshot IS NULL`. Só então fazer o commit, deixando que qualquer exceção desfaça tudo;
  - **criar `def snapshot_envelope(report, *, backfilled: bool) -> dict`** com `schema_version=1`, `generated_at=utcnow().isoformat()`, `backfilled` e `report=report.model_dump(mode="json")`;
  - **criar `async def backfill_report_snapshots(session_factory) -> int`**, que percorre os ids com `archived_at IS NOT NULL AND report_snapshot IS NULL`, usa uma sessão e um commit por entrega e loga as falhas com `logging.getLogger(__name__)`. A função devolve quantas preencheu.

  Evitar o import circular com `delivery_report` (import local, se necessário).
- [X] T046 [US3] Em `backend/app/api/v1/deliveries.py`:
  - **`POST …/unarchive`** passa a lançar sempre `ArchivePermanentError("Archived deliveries are permanent")` e perde a dependência `require(Permission.DELIVERY_UNARCHIVE)`;
  - **`GET …/report`** de uma entrega arquivada: se houver `report_snapshot`, devolve `SNAPSHOT_SCHEMAS[snapshot["schema_version"]].model_validate(snapshot["report"])`. Se não houver, gera com `snapshot_envelope(..., backfilled=True)`, grava com o mesmo `UPDATE` condicional e devolve. Uma entrega ativa continua montada na hora.

  Acrescentar `SNAPSHOT_SCHEMAS: dict[int, type[DeliveryReport]] = {1: DeliveryReport}` em `backend/app/schemas/delivery_report.py`.
- [X] T047 [US3] Em `backend/app/main.py`, no `lifespan`, depois de `orchestrator.recover_after_restart()`, chamar `await backfill_report_snapshots(db.session_factory)` (ou o nome equivalente da fábrica de sessão em `backend/app/core/database.py`) e logar a quantidade.
- [X] T048 [P] [US3] Frontend:
  - em `frontend/src/types/api.ts`, remover `'delivery.unarchive'` de `Permission`;
  - em `frontend/src/services/api.ts`, remover `unarchiveDelivery`;
  - em `frontend/src/components/delivery/DeliveryActions.tsx`, remover a mutação e o item "Desarquivar";
  - em `frontend/src/components/delivery/DeliveryReport.tsx`, manter o rótulo `ACTION_LABELS.unarchive` ("Desarquivada"), porque eventos antigos continuam no histórico.

  Atualizar `DeliveryActions.test.tsx` e `frontend/src/hooks/usePermissions.test.tsx`: nenhum usuário, nem admin, vê "Desarquivar".

**Checkpoint**: As três histórias funcionam. Arquivamento permanente, e relatórios estáveis diante de mudanças de fases.

**Notas da implementação**:
- O snapshot é gravado com `UPDATE … WHERE report_snapshot IS NULL` por `save_snapshot`, usado no arquivamento, no backfill do `lifespan` e no backfill sob demanda do `GET …/report`.
- A coluna usa `JSON` simples, que grava `None` do Python como JSON `null`. Linhas migradas e entregas novas têm SQL `NULL`. Os testes que simulam entregas antigas usam `sqlalchemy.null()`.
- A T043 já passava com o relatório autossuficiente da Foundational; os testes agora cobrem esse comportamento.
- Removidos também `onUnarchived` (`DeliveryReport`, `ReportView`) e `onShowActive` (`DeliveriesView`, `DeliveriesPage`), que só serviam ao desarquivamento.
- Fora do plano: o diálogo de arquivamento passou a avisar "O arquivamento é permanente: não é possível desarquivar depois."
- Validado em SQLite e no PostgreSQL (banco descartável). No app real: arquivar, `unarchive` com 409, backfill ao reiniciar o servidor e relatório com os nomes antigos depois de renomear e remover fases.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T049 [P] Em `README.md`, documentar: fases configuráveis por projeto (regras e bloqueio), arquivamento permanente (sem desarquivar) e o snapshot de auditoria (`deliveries.report_snapshot`, imutável, com backfill na subida).
- [X] T050 [P] Marcar o [ADR-0005](adr-0005-editable-delivery-phases.md) como `Accepted` e acrescentar uma nota ao [ADR-0003](../004-archive-delete-deliveries/adr-0003-delivery-archive-and-permissions.md): "Desarquivamento e `delivery.unarchive` revogados pelo ADR-0005".
- [X] T051 Rodar `grep -rn "DeliveryPhase\b\|PHASE_LABELS\|DELIVERY_PHASES\|REFINEMENT_PHASES\|delivery.unarchive" backend/app frontend/src runner` e eliminar resíduos. Pode restar o tipo `DeliveryPhase = string` no frontend, se ainda for usado.
- [X] T052 Rodar a validação completa de [quickstart.md](quickstart.md): os três comandos de teste, `uv run mypy app` e `npm run typecheck`, e os cenários manuais 1 a 8 com o runner conectado, incluindo o banco com uma entrega arquivada antes da migração.

**Notas da implementação**:
- T051: só resta o alias `DeliveryPhase = string` no frontend (permitido). Também saíram o `default="discovery"` de `Delivery.phase`, inválido para projetos que removem Discovery (sem mudança de schema; `alembic check` limpo), e ganhou comentário o mapa de dicas do `StageEditor`, indexado pelas chaves padrão, que não mudam no renomeio.
- T052: validação num PostgreSQL descartável, levado até a `0003`, com uma entrega arquivada (e um desarquivamento antigo no histórico) e uma ativa; depois `upgrade head`. O backfill marcou a antiga com `backfilled = true`. Cenários 1 a 8 passaram, com o runner real conectado usando `--agent-command 'printf %s {prompt}'` (o "agente" devolve o prompt recebido, sem chamar o Claude): `## Current phase: Revisão de Segurança` e `## Approved artifact — Discovery`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** → **Foundational (Phase 2)** → US1 → US2. A US3 depende só da Foundational.
- **US1 (Phase 3)**: depende da Foundational.
- **US2 (Phase 4)**: depende da US1, porque estende `replace_phases`, `get_config` e `PhaseListEditor`.
- **US3 (Phase 5)**: depende só da Foundational e pode rodar em paralelo com US1 e US2. O teste de imutabilidade diante de `PUT /phases` (parte da T041) depende da T025; até lá, ele cobre renomeio via `PUT /pipeline` e `PATCH` de projeto.
- **Polish (Phase 6)**: depende de todas.

### Within Phases

- **Foundational**:
  - T002 → T003, T004 e T005 → T006 → T007;
  - T008 depende de T003 e T004;
  - T009 a T017 dependem de T008;
  - T018 fecha o backend;
  - T019 → T020 fecha o frontend.
- **US1**: T023 e T024 → T025 → T026 → T027. Em paralelo: T028 (runner) e T029 (frontend). Depois, T029 → T030 → T031 → T032.
- **US2**: T035 → T036 → T037. Em paralelo: T038, e depois T039 → T040.
- **US3**: T044 → T045 → T046 → T047. Em paralelo: T048.

### Parallel Opportunities

- Foundational: T003, T012, T013, T015, T016 e T017 tocam arquivos diferentes depois de T008.
- US1: T021, T022, T023, T024, T028 e T029 em paralelo.
- US3 inteira em paralelo com US1 e US2, por outra pessoa ou agente, depois da Foundational.

---

## Parallel Example: User Story 1

```bash
# Depois da Foundational, em paralelo:
Task: "T021 [US1] testes de /phases em backend/tests/test_delivery_phases.py"
Task: "T023 [US1] schemas em backend/app/schemas/phases.py"
Task: "T024 [US1] erros em backend/app/services/errors.py"
Task: "T028 [US1] phase_name no runner/agentic_runner/executor.py"
Task: "T029 [US1] updatePhases + PHASES_UPDATED no frontend"
```

## Parallel Example: User Story 3

```bash
# Em paralelo com US1/US2, depois da Foundational:
Task: "T041 [US3] testes de snapshot e unarchive 409 em backend/tests/test_delivery_archive.py"
Task: "T044 [US3] remover DELIVERY_UNARCHIVE + ArchivePermanentError"
Task: "T048 [US3] remover Desarquivar no frontend"
```

---

## Implementation Strategy

### MVP

1. Phase 1 e Phase 2: refactor puro, num commit separado.
2. Phase 3 (US1) e Phase 4 (US2): edição de fases com bloqueio. **Pare e valide** os cenários manuais 1 a 6 do quickstart.
3. Phase 5 (US3) antes do merge final. Sem ela, renomear e remover fases altera relatórios antigos, e o desarquivamento poderia reativar uma entrega numa sequência que não existe mais.

Recomendação: **US1 + US2 + US3 em um único merge**. As três são P1 e se protegem mutuamente.

### Incremental Delivery

- Commit 1: Foundational (refactor puro, suíte verde).
- Commit 2: US3 (pode ir primeiro, porque é segura sozinha: arquivamento permanente e snapshot).
- Commit 3: US1 + US2.
- Commit 4: Polish.

---

## Notes

- `[P]` = arquivos diferentes, sem dependência pendente.
- Testes antes da implementação em cada história. Confirmar que falham antes de implementar.
- O snapshot nunca é reescrito. Qualquer evolução do `DeliveryReport` exige uma nova entrada em `SNAPSHOT_SCHEMAS` e um adaptador de leitura (research R6).
- O padrão de commit do projeto, `chore: update graphify`, vale para os arquivos do graphify ao abrir o PR (CLAUDE.md).
