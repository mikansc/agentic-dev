---

description: "Lista de tarefas — 027 Handoff entre colunas do Kanban"
---

# Tasks: Handoff entre colunas do Kanban

**Input**: documentos de `/specs/027-kanban-column-handoff/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R16), data-model.md, contracts/ (runner-protocol, rest-api, mcp-tools, ui), quickstart.md, adr-0017-kanban-column-handoff.md

**Pré-condição de branch**: o branch `027-kanban-column-handoff` sai da `main` com a 026 mergeada (protocolo v4, head `0013`). Decisão de 2026-10-30: a 027 entra **antes** da 025 e usa o protocolo v5 e a migração `0014`; a 025 passa a v6 e `0015` (research R13 e R14).

**Tests**: incluídos. O Princípio V da constituição exige pytest para todo protocolo WebSocket, contrato de mensagem e endpoint REST. Os testes do frontend usam Vitest e Testing Library, como os `*.test.tsx` existentes.

**Organization**: as tarefas estão agrupadas pelas user stories da spec:

| História | Prioridade | FRs |
|---|---|---|
| US1 — A coluna seguinte recebe o resumo da anterior | P1 🎯 MVP | FR-005–012, FR-015 |
| US2 — Configurar produção e consumo por coluna | P1 | FR-001–004 |
| US3 — Ver e editar o handoff no card | P2 | FR-016–019 |
| US4 — Coluna consumidora sem handoff disponível | P2 | FR-013 |
| US5 — Ciclo de vida: reexecução, restart, falha, cancelamento | P2 | FR-009, FR-014 |
| US6 — Acesso pelo MCP | P3 | FR-020 |
| US7 — Agente que escreve o corpo do PR | P3 | FR-021, FR-022 |

FR-023 (protocolo v5) fica na fase Foundational.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa pendente)
- **[Story]**: história a que a tarefa pertence (US1…US7)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: conferir a base e preparar os módulos e os casos de teste compartilhados

- [X] T001 Conferir a base. Rodar `cd backend && uv run alembic heads` e anotar a revisão head, que deve ser `0013`. Conferir também que `RUNNER_PROTOCOL_VERSION == 4` em `backend/app/schemas/ws_messages.py` e `PROTOCOL_VERSION == 4` em `runner/agentic_runner/client.py`. Se algo divergir, ajustar os números `0014`/`6` em todas as tarefas abaixo para "head + 1" e "versão atual + 1"
- [X] T002 [P] Criar `backend/tests/fixtures/handoff_cases.json` com casos `{name, output, valid, reason?}` para R1:
  - **Válidos**: bloco simples; texto antes do bloco; dois blocos (vale o último); listas vazias; chaves extras (descartadas).
  - **Inválidos**: sem bloco; JSON inválido; `summary` ausente, vazio ou só espaços; `decisions` ausente; lista com item não string; lista com string vazia; `risks` não lista.
- [X] T003 [P] Copiar o mesmo arquivo para `runner/tests/fixtures/handoff_cases.json`, com um comentário no topo do teste que o usar ("manter igual a backend/tests/fixtures/handoff_cases.json")

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: esquema, modelos, validação do conteúdo e protocolo v5, usados por todas as histórias

**⚠️ CRITICAL**: nenhuma história começa antes desta fase terminar

### Backend — esquema e modelos

- [X] T004 Adicionar `HandoffOrigin(StrEnum)` com `AGENT = "agent"` e `HUMAN = "human"` em `backend/app/models/enums.py`
- [X] T005 Criar `backend/app/models/handoff.py` com `CardHandoff(UUIDPrimaryKey, Timestamps, Base)`, `__tablename__ = "card_handoffs"`:
  - **Campos**: `project_id`, `card_id`, `board_id`, `column_key: String(COLUMN_KEY_MAX)`, `version: Integer`, `content: JSONType`, `origin: str_enum(HandoffOrigin)`, `agent_run_id` (FK `agent_runs.id`, `SET NULL`, nullable) e `edited_by` (FK `users.id`, `SET NULL`, nullable).
  - **Restrições**: `UniqueConstraint(card_id, column_key, version, name="uq_card_handoffs_card_column_version")` e `Index("ix_card_handoffs_card_created", card_id, created_at)`.
  - **Exportação**: em `backend/app/models/__init__.py` (data-model.md).
- [X] T006 [P] Adicionar `handoff_produces: Mapped[bool]` e `handoff_consumes: Mapped[bool]` (`Boolean`, `default=False`) em `BoardColumn`, em `backend/app/models/board.py`
- [X] T007 [P] Adicionar `produced_handoff: Mapped[dict | None]` (`JSONType`, default None) e `consumed_handoff_id: Mapped[uuid.UUID | None]` (FK `card_handoffs.id`, `ondelete="SET NULL"`) em `AgentRun`, em `backend/app/models/agent.py`
- [X] T008 Criar a migração `backend/alembic/versions/0014_card_handoffs.py`, com `down_revision` = head anotado no T001:
  - **Tabela nova**: `card_handoffs`, com FKs, unique e índice.
  - **Colunas em `board_columns`**: `handoff_produces` e `handoff_consumes`, `BOOLEAN NOT NULL server_default sa.false()`.
  - **Colunas em `agent_runs`**: `produced_handoff` (JSON NULL) e `consumed_handoff_id` (FK NULL).
  - **Compatibilidade**: usar `batch_alter_table`, para funcionar no SQLite.
  - **`downgrade`**: remove tudo, na ordem inversa.
- [X] T009 [P] Teste de migração `backend/tests/test_migration_0014.py`: o upgrade deixa os flags `false` em colunas existentes, `card_handoffs` recusa a versão duplicada por `(card_id, column_key, version)` e o downgrade remove tudo. Seguir `backend/tests/test_migration_0010_data.py`

### Backend — conteúdo do handoff

- [X] T010 Criar `backend/app/schemas/handoff.py` com:
  - `NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]`;
  - `HandoffContent`, com `extra="ignore"`, `summary: NonEmptyStr` e `decisions`, `pending` e `risks: list[NonEmptyStr]`, todos obrigatórios;
  - `DispatchHandoff`, com `column_key`, `column_name`, `version` e `content: HandoffContent`;
  - `CardHandoffRead`, `CardHandoffVersionItem`, `CardHandoffColumnRead`, `CardHandoffsRead` e `CardHandoffCreate`, conforme `contracts/rest-api.md`.
- [X] T011 [P] Teste `backend/tests/test_handoff_schema.py`. Para cada caso de `backend/tests/fixtures/handoff_cases.json`, extrair o último `<handoff>…</handoff>` com o mesmo regex do R1, fazer `json.loads` e `HandoffContent.model_validate`, e conferir `valid`. Também verificar que chaves extras somem de `model_dump()`

### Protocolo v5

- [X] T012 Em `backend/app/schemas/ws_messages.py`:
  - **Versão**: `RUNNER_PROTOCOL_VERSION = 5`, com uma linha no comentário de histórico ("v5 would ignore the column handoff (feature 027)").
  - **`JobDispatch`**: `produce_handoff: bool = False` e `handoff: DispatchHandoff | None = None`.
  - **`AgentRunFinished`**: `handoff: dict[str, Any] | None = None`.
  - **Evento novo**: `CardHandoffEvent(type="CARD_HANDOFF", card_id, column_key, version)` (contracts/runner-protocol.md e rest-api.md).
- [X] T013 [P] Em `backend/app/schemas/agents.py`, adicionar `"handoff_truncated"` ao `Literal` de `RunWarning.code` e o campo `consumed_handoff: ConsumedHandoffRead | None = None` em `AgentRunRead`. `ConsumedHandoffRead` tem `column_key`, `column_name` e `version`
- [X] T014 [P] Em `runner/agentic_runner/client.py`, definir `PROTOCOL_VERSION = 5` e atualizar o comentário de histórico
- [X] T015 [P] Teste `backend/tests/test_ws_protocol_v5.py`:
  - um `RUNNER_REGISTER` com `protocol_version=4` é recusado com "protocol 5 required";
  - `JobDispatch` serializa `produce_handoff` e `handoff`;
  - `AgentRunFinished` aceita `handoff`;
  - seguir os testes de registro existentes em `backend/tests/`.

### Runner — módulo de handoff

- [X] T016 Criar `runner/agentic_runner/handoff.py`, só com stdlib:
  - **Instrução**: `HANDOFF_INSTRUCTION`, com o texto de `contracts/runner-protocol.md`.
  - **Erro**: `class HandoffError(Exception)`.
  - **Extração**: `extract_handoff(output: str) -> dict[str, Any]`. Pega o último bloco com `re.findall(r"<handoff>(.*?)</handoff>", output, re.S)`, faz `json.loads`, valida as quatro chaves, faz strip das strings, descarta chaves extras e levanta `HandoffError` com o motivo: `"missing <handoff> block"`, `"invalid JSON: …"` ou `"field 'X' missing or invalid"`.
  - **Renderização**: `render_handoff(handoff: dict) -> str`. Gera `## Handoff da coluna <column_name>` com as subseções `### Resumo`, `### Decisões`, `### Pendências` e `### Riscos`; listas viram itens `- …`, e listas vazias viram `(nenhum)`.
- [X] T017 [P] Teste `runner/tests/test_handoff.py`: roda todos os casos de `runner/tests/fixtures/handoff_cases.json` em `extract_handoff`, e confere a saída de `render_handoff` com listas vazias e cheias

**Checkpoint**: a migração aplica, os dois lados falam v5 e o conteúdo é validado da mesma forma no runner e no backend

---

## Phase 3: User Story 1 — A coluna seguinte recebe o resumo da anterior (Priority: P1) 🎯 MVP

**Goal**: o último agente de uma coluna produtora emite o handoff, o backend grava uma versão quando o job tem sucesso, e a coluna consumidora recebe a versão mais recente no prompt do primeiro agente

**Independent Test**: com flags ligados direto no banco ou via fixture (a UI de configuração vem na US2), rodar Doing até o sucesso, mover para Review e conferir que o prompt do passo 0 de Review contém "Handoff da coluna Doing"

### Tests for User Story 1

- [X] T018 [P] [US1] Teste `runner/tests/test_executor_handoff.py`, seguindo `runner/tests/test_executor.py` (agente fake por `agent_command`):
  - (a) com `produce_handoff=True`, o prompt do último passo contém `HANDOFF_INSTRUCTION`, e o dos outros não;
  - (b) com `handoff` no job, só o passo de `step_index == 0` recebe a seção renderizada;
  - (c) uma saída sem bloco no último passo gera `AGENT_RUN_FINISHED` `failed`, com `error` começando por `"Invalid handoff:"` e o `output` preservado, e o `JOB_FINISHED` sai `failed`;
  - (d) uma saída válida gera `AGENT_RUN_FINISHED.handoff` com o conteúdo limpo;
  - (e) uma seção renderizada maior que `MAX_CHAIN_CHARS` é truncada com o warning `handoff_truncated`;
  - (f) um job sem flags gera prompts idênticos aos atuais.
- [X] T019 [P] [US1] Teste `backend/tests/test_handoff_dispatch.py` (parte US1), seguindo `backend/tests/test_board_dispatch.py`:
  - (a) um `JOB_DISPATCH` de coluna produtora leva `produce_handoff=True`;
  - (b) `AGENT_RUN_FINISHED` com `handoff` válido grava `run.produced_handoff`; com `handoff` inválido, o run fica `failed`;
  - (c) `JOB_FINISHED success` cria a `card_handoffs` v1 (`origin=agent`, `agent_run_id`) e transmite `CARD_HANDOFF`;
  - (d) com `auto_advance` ligado, o job da coluna seguinte (consumidora) já leva a v1 em `handoff`, e o run do passo 0 tem `consumed_handoff_id`;
  - (e) a consumidora recebe só o handoff mais recente de outra coluna (Doing v1 e depois QA v1 → recebe QA);
  - (f) um card que volta de Review (produtora) para Doing (consumidora) recebe o de Review;
  - (g) uma coluna sem flags não muda nada no dispatch;
  - (h) uma coluna produtora com `JOB_FINISHED success` sem nenhum run com `produced_handoff` deixa o card `FAILED` com `last_error` começando por "Handoff inválido".

### Implementation for User Story 1

- [X] T020 [US1] Em `runner/agentic_runner/executor.py`:
  - **Truncamento**: generalizar `chained_input` em `truncate_section(text, warnings, code, label)`, mantendo `chained_input` como wrapper com o código `chain_input_truncated`, para não mudar o comportamento atual.
  - **`build_card_prompt`**: recebe `job` e `step`. Quando `step["step_index"] == 0` e `job.get("handoff")`, acrescenta `render_handoff(job["handoff"])` truncado (código `handoff_truncated`) depois de "Allowed skills" e antes de "Output of the previous agent". Quando `job.get("produce_handoff")` e o passo é o último (`step["step_index"] == job["steps"][-1]["step_index"]`), acrescenta `HANDOFF_INSTRUCTION` no fim.
  - **Warnings**: o warning de truncamento precisa chegar ao `result["warnings"]` do passo. Passar a lista `warnings` de `_run_step` para o `build_prompt`, ou montar a seção em `_run_step` e passá-la ao builder.
- [X] T021 [US1] Em `runner/agentic_runner/executor.py`, em `_run_step` (ou num parâmetro novo `validate_output` passado por `run_card_job`):
  - **Validação**: depois do sucesso do agente e da checagem de `permission_denials`, se o passo é o último e `produce_handoff`, chamar `extract_handoff(parser.output)`.
  - **Sucesso**: grava `result["handoff"]`.
  - **Falha**: um `HandoffError` vira `AgentFailed(f"Invalid handoff: {exc}", parser)`.
  - **Restrição**: os jobs de fase (`run_stage_job`) e de Discover não são afetados.
- [X] T022 [US1] Criar `backend/app/services/handoffs.py` com:
  - `async latest_for_dispatch(session, card) -> CardHandoff | None`: aplica o R5 (`card_id`, `board_id = card.board_id`, `column_key != card.column`, `ORDER BY created_at DESC, version DESC LIMIT 1`).
  - `async create_version(session, card, column_key, content: HandoffContent, *, origin, agent_run_id=None, edited_by=None) -> CardHandoff`: aplica o R9.
    - Trava o card com `select(TaskCard).where(id).with_for_update()`.
    - Calcula `coalesce(max(version), 0) + 1`.
    - Num `IntegrityError`, tenta mais uma vez.
    - Grava `content.model_dump()`.
  - `async to_dispatch(session, card, handoff) -> DispatchHandoff`: usa `board_service.find_column` para o nome atual, inclusive de coluna removida.
  - `async broadcast(project_id, handoff)`: envia `CardHandoffEvent` pelo `ConnectionManager`, seguindo `boards._broadcast`.
- [X] T023 [US1] Em `backend/app/services/orchestrator.py`, em `_dispatch_card_job`:
  - carregar a coluna (`find_column`) antes de `pick_runner`;
  - se `column.handoff_consumes`, chamar `handoffs.latest_for_dispatch`. O caso `None` é tratado na US4 (T036); por ora, se não houver handoff, seguir sem ele;
  - montar `JobDispatch` com `produce_handoff=column.handoff_produces` e `handoff=await handoffs.to_dispatch(...)`;
  - na lista de `runs` pendentes, definir `consumed_handoff_id` no run de `step_index == start_index`, só quando `start_index == 0` e há handoff (R8).
- [X] T024 [US1] Em `backend/app/services/orchestrator.py`, em `handle_agent_run_finished`, quando `msg.handoff is not None` e `msg.status == "success"`:
  - validar com `HandoffContent.model_validate(msg.handoff)`;
  - se for válido, gravar `run.produced_handoff = content.model_dump()`;
  - num `ValidationError`, marcar o run com `status = FAILED` e `error = f"Invalid handoff: {exc.errors()[0]['msg']}"`.
- [X] T025 [US1] Em `backend/app/services/orchestrator.py`, em `handle_job_finished`, no ramo `success`, **antes** do arquivamento e do auto-avanço:
  - se a coluna do card tem `handoff_produces`, buscar o `AgentRun` do `msg.job_id` com `produced_handoff IS NOT NULL` e o maior `step_index`;
  - **Run encontrado**: chamar `handoffs.create_version(..., origin=AGENT, agent_run_id=run.id)` e depois `handoffs.broadcast`.
  - **Nenhum run**: card `FAILED`, `last_error = "Handoff inválido: a cadeia terminou sem um handoff válido."`, commit, broadcast e `return`.
- [X] T026 [US1] Em `backend/app/services/agents.py` (ou onde `AgentRunRead` é montado para `GET /cards/{id}/runs`), preencher `consumed_handoff` a partir de `consumed_handoff_id`, com coluna, nome e versão, num `selectinload` ou numa consulta única por lista

**Checkpoint**: US1 funciona ponta a ponta com flags ligados por fixture; T018 e T019 passam

---

## Phase 4: User Story 2 — Configurar produção e consumo por coluna (Priority: P1)

**Goal**: ligar e desligar "produz" e "consome" por coluna, com as regras de validação, nas colunas padrão e nas customizadas

**Independent Test**: editar as colunas, ligar os flags, recarregar e ver persistido; tentar ligar "produz" sem agentes ou na coluna inicial e ver o erro

### Tests for User Story 2

- [X] T027 [P] [US2] Teste `backend/tests/test_board_columns_handoff.py`, seguindo `backend/tests/test_board_columns.py`:
  - (a) um `GET` das colunas traz os flags `false` por padrão, num quadro novo e num migrado;
  - (b) um `PUT` com `handoff_produces` numa coluna com agentes persiste;
  - (c) `produces` numa coluna sem agentes, inclusive numa coluna nova sem `key`, gera 422 `column_handoff_requires_agents`;
  - (d) qualquer flag na coluna `initial` gera 422 `column_handoff_initial`;
  - (e) `consumes` na coluna `final` com agentes persiste;
  - (f) uma coluna customizada `c_<hex>` aceita os flags;
  - (g) `PUT /boards/{id}/pipeline` com lista vazia para uma coluna `produces` gera 422 `column_handoff_requires_agents`.
- [X] T028 [P] [US2] Teste `frontend/src/components/boards/BoardColumnsEditor.test.tsx`:
  - os toggles aparecem;
  - ficam desabilitados na coluna inicial;
  - "Produz" fica desabilitado em coluna sem agentes, com a dica;
  - o erro `column_handoff_*` do servidor aparece na linha.

### Implementation for User Story 2

- [X] T029 [US2] Em `backend/app/schemas/board.py`, adicionar `handoff_produces: bool` e `handoff_consumes: bool` em `BoardColumnRead`, e `handoff_produces: bool = False` e `handoff_consumes: bool = False` em `BoardColumnWrite`
- [X] T030 [US2] Em `backend/app/services/boards.py`:
  - **`_column_errors`**: recebe também as contagens de passos por coluna, com uma consulta única em `pipeline_steps` por `board_id`, e adiciona os erros `column_handoff_initial` e `column_handoff_requires_agents` (data-model.md, mapa de erros).
  - **`replace_columns`**: copia os flags para `BoardColumn`.
  - **`_new_columns`**: mantém os flags `False`.
  - **Erros**: registrar os códigos novos em `backend/app/services/errors.py`, se os erros forem tipados.
- [X] T031 [US2] Em `backend/app/services/boards.py`, em `update_board_pipeline`: para cada coluna do payload com lista vazia, se `column.handoff_produces`, recusar com `column_handoff_requires_agents`
- [X] T032 [P] [US2] Em `frontend/src/types/api.ts`, adicionar `handoff_produces` e `handoff_consumes` aos tipos de coluna (read e write)
- [X] T033 [US2] Em `frontend/src/hooks/useBoardColumnsAutosave.ts`, incluir os flags no payload do `PUT` e no estado local
- [X] T034 [US2] Em `frontend/src/components/boards/BoardColumnsEditor.tsx`:
  - adicionar os toggles **Produz handoff** e **Consome handoff** por coluna, com Styled Components;
  - desabilitar os dois na coluna `initial`;
  - desabilitar "Produz" quando a coluna não tem agentes, lendo o pipeline do quadro já carregado na tela de Propriedades ou buscando `GET /boards/{id}/pipeline`;
  - exibir os erros `column_handoff_*`;
  - textos conforme `contracts/ui.md`.

**Checkpoint**: US2 está completa; US1 pode ser exercitada pela UI

---

## Phase 5: User Story 4 — Coluna consumidora sem handoff disponível (Priority: P2)

**Goal**: uma coluna consumidora sem handoff não envia o job; o card fica com falha e é destravado com retry depois que existir um handoff

**Independent Test**: arrastar um card do Backlog direto para Review (consumidora), ver o card `failed` "Handoff indisponível…", sem `AgentRun` nem mensagem ao runner

> Esta história vem antes da US3 porque completa a regra de envio da US1 e é pequena. A criação manual que destrava o card está na US3 (T041, T045).

### Tests for User Story 4

- [X] T035 [P] [US4] Em `backend/tests/test_handoff_dispatch.py` (parte US4):
  - (a) um move para a consumidora sem handoff deixa o card `FAILED`, com `last_error` "Handoff indisponível: nenhuma coluna produziu handoff para este card.", nenhum `AgentRun` e nenhuma mensagem no runner fake;
  - (b) um card que só tem handoff da própria coluna também falha;
  - (c) depois de criar uma versão por `handoffs.create_version`, `retry_card` envia o job com ela;
  - (d) o card na fila (sem runner) que é drenado em `on_runner_online` passa pela mesma checagem.

### Implementation for User Story 4

- [X] T036 [US4] Em `backend/app/services/orchestrator.py`, em `_dispatch_card_job`, completar o T023:
  - se `column.handoff_consumes` e `latest_for_dispatch` devolve `None`, definir `card.status = CardStatus.FAILED`, `card.last_error = HANDOFF_UNAVAILABLE`, `card.current_job_id = None` e `card.resume_step_index = None`;
  - fazer commit e `broadcast_card`, e retornar **antes** de `pick_runner` e da criação de runs;
  - definir a constante `HANDOFF_UNAVAILABLE` em `backend/app/services/handoffs.py`.

**Checkpoint**: a regra de envio está completa (R6)

---

## Phase 6: User Story 5 — Ciclo de vida: reexecução, restart, falha e cancelamento (Priority: P2)

**Goal**: reexecuções geram novas versões; falha, cancelamento e restart nunca apagam versões; restart e retry consomem a versão do momento

**Independent Test**: rodar Doing duas vezes (v1 e v2), rodar uma terceira vez e cancelar; a v2 continua a mais recente e é a que Review recebe

### Tests for User Story 5

- [X] T037 [P] [US5] Em `backend/tests/test_handoff_dispatch.py` (parte US5):
  - (a) duas execuções com sucesso de Doing geram v1 e v2;
  - (b) `JOB_FINISHED failed` e `cancelled` não criam versão e não alteram as existentes;
  - (c) o cancelamento depois de um `AGENT_RUN_FINISHED` com `handoff` válido (`produced_handoff` gravado) não cria versão;
  - (d) `restart_step` a partir de N > 0 numa produtora gera uma nova versão ao terminar, e o `JOB_DISPATCH` não leva `handoff` para passos ≠ 0;
  - (e) `restart_step(0)` e `retry_card` numa consumidora, depois de uma versão humana nova, enviam essa versão, e o run do passo 0 registra o `consumed_handoff_id` dela;
  - (f) as versões nunca são apagadas (contagem só cresce).

### Implementation for User Story 5

- [X] T038 [US5] Revisar `backend/app/services/orchestrator.py` (`restart_step`, `retry_card`, `_resume_card_job`, `recover_after_restart`) e confirmar que todos passam por `_dispatch_card_job`, sem atalho que monte `JobDispatch` direto. Corrigir o que não passar. Nenhum caminho pode fazer `DELETE` ou `UPDATE` em `card_handoffs`

**Checkpoint**: R4, R6 e R9 estão cobertos por testes

---

## Phase 7: User Story 3 — Ver e editar o handoff no card (Priority: P2)

**Goal**: aba Handoff no detalhe do card, com a visão formatada, o JSON, as versões, a edição e a criação manual

**Independent Test**: abrir um card com handoff, alternar entre Formatado e JSON, editar uma pendência, salvar, ver a v2 humana e confirmar que a próxima coluna recebe a v2

### Tests for User Story 3

- [X] T039 [P] [US3] Teste `backend/tests/test_card_handoffs.py`:
  - (a) `GET /cards/{id}/handoffs` lista `producers` (colunas ativas com `handoff_produces`) e `columns` (a mais recente e as versões, ordenadas da mais recente para a mais antiga);
  - (b) `GET …/{column_key}/{version}` devolve a versão, e uma versão inexistente devolve 404 `handoff_not_found`;
  - (c) `POST` com o card parado cria a versão `max + 1`, `origin=human`, com `edited_by` igual ao usuário, e transmite `CARD_HANDOFF`;
  - (d) `POST` com o card `running` devolve 409 `card_running`;
  - (e) `POST` para uma coluna sem `produces`, ou removida, devolve 422 `handoff_column_not_producer`;
  - (f) conteúdo inválido devolve 422;
  - (g) `POST` sem versão anterior cria a v1 (criação manual);
  - (h) um usuário sem acesso ao projeto recebe a mesma resposta dos outros endpoints de card.
- [X] T040 [P] [US3] Teste `frontend/src/components/runs/CardHandoff.test.tsx`:
  - renderiza as quatro seções e "Nenhum" para listas vazias;
  - o toggle JSON mostra o conteúdo bruto;
  - a lista de versões abre uma versão antiga só para leitura;
  - Editar fica desabilitado com o card `running`;
  - o formulário salva, chama `POST` e mostra o 409;
  - os estados vazios aparecem com e sem `producers`;
  - o evento `CARD_HANDOFF` refaz a busca.

### Implementation for User Story 3

- [X] T041 [US3] Em `backend/app/services/handoffs.py`, adicionar:
  - `async list_for_card(session, card) -> CardHandoffsRead`;
  - `async get_version(session, card, column_key, version) -> CardHandoff`, que levanta `handoff_not_found`;
  - `async create_human(session, card, data: CardHandoffCreate, user) -> CardHandoff`, que valida:
    - card em execução (`status == RUNNING` ou `current_job_id` não nulo) → `card_running`;
    - coluna ativa do quadro com `handoff_produces`, senão `handoff_column_not_producer`.
  - Registrar os erros em `backend/app/services/errors.py`.
- [X] T042 [US3] Em `backend/app/api/v1/cards.py`, adicionar `GET /cards/{card_id}/handoffs`, `GET /cards/{card_id}/handoffs/{column_key}/{version}` e `POST /cards/{card_id}/handoffs` (201), com a mesma dependência de acesso e de usuário de `PATCH /cards/{card_id}`. O `POST` chama `handoffs.broadcast` depois do commit
- [X] T043 [P] [US3] Em `frontend/src/types/api.ts`, adicionar `HandoffContent`, `CardHandoff`, `CardHandoffs`, o evento `CardHandoffEvent` e `consumed_handoff` em `AgentRun`. Em `frontend/src/services/api.ts`, adicionar `getCardHandoffs`, `getCardHandoffVersion` e `createCardHandoff`
- [X] T044 [US3] Em `frontend/src/hooks/useWebSocket.ts`, tratar `CARD_HANDOFF` invalidando a query de handoffs do card (`['card-handoffs', card_id]`), seguindo o tratamento de `BOARDS_UPDATED`
- [X] T045 [US3] Criar `frontend/src/components/runs/CardHandoff.tsx`, conforme `contracts/ui.md`:
  - seletor de coluna, chip de versão, origem, autor e data, toggle Formatado/JSON e lista de versões recolhível;
  - formulário de edição: textarea do resumo e listas editáveis com adicionar e remover, com validação local de resumo não vazio e itens não vazios;
  - "Criar handoff", com seletor de coluna produtora;
  - estados vazios.
  - Usar Styled Components.
- [X] T046 [US3] Em `frontend/src/components/terminal/LogViewer.tsx`, adicionar a aba **Handoff** ao lado de Respostas e Logs e renderizar `<CardHandoff card={card} />`. O Editar usa `canEdit(card)` e `card.status !== 'running'`
- [X] T047 [P] [US3] Em `frontend/src/components/runs/AgentRunList.tsx`:
  - mostrar "Recebeu handoff de <coluna> (v<N>)" quando `run.consumed_handoff`;
  - mostrar o warning `handoff_truncated` como o `chain_input_truncated`;
  - atualizar `frontend/src/components/runs/AgentRunList.test.tsx`.

**Checkpoint**: US3 está completa; o fluxo "Consumo sem handoff → Criar handoff → Tentar novamente" do quickstart (cenário 6) funciona pela UI

---

## Phase 8: User Story 6 — Acesso pelo MCP (Priority: P3)

**Goal**: ler e gravar o handoff pelo MCP, com as mesmas regras da UI

**Independent Test**: `get_card_handoff` devolve a mais recente por coluna; `update_card_handoff` com o card rodando retorna `conflito`

### Tests for User Story 6

- [X] T048 [P] [US6] Nos testes de tools do MCP (`mcp-server/tests/contract/test_tools.py`, seguindo os testes de `restart_card_agent`):
  - `get_card_handoff` sem e com `column_key` e `version`, e com chave legível + `project_id`;
  - `update_card_handoff`: sucesso, `conflito` (409) e `validacao` (422);
  - `version` sem `column_key` dá erro de validação.

### Implementation for User Story 6

- [X] T049 [US6] Em `mcp-server/agentic_mcp/tools/kanban.py`, registrar `get_card_handoff(card_id, project_id=None, column_key=None, version=None)` e `update_card_handoff(card_id, column_key, summary, decisions, pending, risks, project_id=None)`:
  - usar `resolve_card` e os endpoints do T042;
  - usar as descrições de `contracts/mcp-tools.md`;
  - mapear os erros com os helpers de `_common.py`, `results.py` e `http.py`.
- [X] T050 [US6] Em `mcp-server/agentic_mcp/server.py`, acrescentar às instruções a frase "Colunas podem produzir e consumir handoff (resumo, decisões, pendências, riscos); veja `get_card_handoff` e `update_card_handoff`." Atualizar `mcp-server/README.md` com as duas tools

**Checkpoint**: US6 está completa

---

## Phase 9: User Story 7 — Agente que escreve o corpo do PR (Priority: P3)

**Goal**: preset "PR writer", oferecido ao ligar o consumo na coluna `review`

**Independent Test**: ligar "Consome" em Review, aceitar a oferta, ver o PR writer na posição 0 e, rodando um card com handoff de Doing, ver o corpo do PR atualizado

### Tests for User Story 7

- [X] T051 [P] [US7] Teste `backend/tests/test_agent_presets.py`:
  - `POST /projects/{id}/agents/presets/pr-writer` cria o agente (`name="PR writer"`, `can_write=True`, prompt do preset);
  - uma segunda chamada devolve o mesmo `id`, sem duplicar;
  - um agente de mesmo nome criado pelo usuário é devolvido sem alteração;
  - o endpoint não altera pipelines.
- [X] T052 [P] [US7] Em `frontend/src/components/boards/BoardColumnsEditor.test.tsx`:
  - ligar "Consome" na coluna `review`, sem o PR writer no passo 0, mostra o aviso;
  - **Adicionar** chama o preset e salva o pipeline com ele na posição 0;
  - **Agora não** fecha o aviso sem chamadas;
  - colunas que não são `review` não mostram o aviso.

### Implementation for User Story 7

- [X] T053 [US7] Criar `backend/app/services/agent_presets.py`:
  - **Preset**: `PR_WRITER: AgentCreate`, com `name="PR writer"`, `can_write=True` e `skills=[]`.
  - **Prompt** (em português): ler a seção "Handoff da coluna …" recebida; montar o corpo do PR em Markdown com Resumo, Decisões, Pendências e Riscos; rodar `gh pr edit <branch do card> --body-file -`; **não** alterar arquivos nem fazer commits; responder com a URL do PR.
  - **Função**: `async ensure_preset(session, project_id, preset) -> Agent`. Busca por `(project_id, name)` e, se não achar, chama `agents.create_agent`.
- [X] T054 [US7] Em `backend/app/api/v1/agents.py`, adicionar `POST /projects/{project_id}/agents/presets/pr-writer` → `AgentRead` (200), com a mesma dependência de acesso dos endpoints de agentes. Em `frontend/src/services/api.ts`, adicionar `ensurePrWriterAgent(projectId)`
- [X] T055 [US7] Em `frontend/src/components/boards/BoardColumnsEditor.tsx`:
  - ao ligar "Consome" na coluna de chave `review` cujo passo 0 não é o agente "PR writer", mostrar o aviso inline de `contracts/ui.md`;
  - **Adicionar**: chama `ensurePrWriterAgent` e `PUT /boards/{id}/pipeline`, só para a coluna `review`, com o PR writer na posição 0 (`chain_previous=false`) seguido dos passos atuais, mantendo o `chain_previous` deles. Depois invalida a query do pipeline;
  - **Agora não**: só fecha o aviso.

**Checkpoint**: todas as histórias estão completas

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T056 [P] Atualizar `runner/README.md` (ou o README do repositório, na seção do runner) com o protocolo 5, a nota de upgrade (`uv sync`) e uma explicação curta do bloco `<handoff>`
- [X] T057 [P] Atualizar `specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md` para **Status: Accepted**, com os números finais de migração e protocolo
- [X] T058 Rodar as suítes completas e corrigir regressões. Os comandos estão em `specs/027-kanban-column-handoff/quickstart.md`:
  - backend: `uv run pytest`, mypy/pyright;
  - runner: `uv run pytest`;
  - mcp-server: `uv run pytest`;
  - frontend: `npm test`, `npm run typecheck`, `npm run lint`.
- [ ] T059 Executar os 10 cenários manuais de `specs/027-kanban-column-handoff/quickstart.md` e anotar o resultado no PR
- [ ] T060 Atualizar o graphify (`/graphify`) e commitar os arquivos em `graphify-out/` com a mensagem "chore: update graphify"
- [ ] T061 Abrir o PR com base `main`, título `feat(kanban): handoff entre colunas (027)`, com o link para spec, plan e ADR-0017 e a nota de que runners precisam do protocolo 5

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependência externa (pré-condição de branch).
- **Foundational (Phase 2)**: depende do Setup e **bloqueia todas as histórias**.
- **US1 (Phase 3)**: depende da Foundational. É o MVP.
- **US2 (Phase 4)**: depende da Foundational. O backend (T029–T031) é independente da US1; o frontend só é útil junto com a US1.
- **US4 (Phase 5)**: depende de T022 e T023 (US1).
- **US5 (Phase 6)**: depende da US1. T037 (e) usa `create_version`, que já existe desde o T022.
- **US3 (Phase 7)**: depende de T022 (US1). Não depende de US4 nem de US5.
- **US6 (Phase 8)**: depende do T042 (US3).
- **US7 (Phase 9)**: o backend (T053, T054) só depende da Foundational. O frontend (T055) depende do T034 (US2).
- **Polish (Phase 10)**: depende de todas as histórias.

### Within Each User Story

- Os testes são escritos antes e falham antes da implementação.
- A ordem é schema → serviço → orchestrator e API → UI.
- Tarefas no mesmo arquivo (`orchestrator.py`: T023–T025, T036, T038; `executor.py`: T020–T021; `BoardColumnsEditor.tsx`: T034, T055; `handoffs.py`: T022, T036, T041) são sequenciais.

### Parallel Opportunities

- **Setup**: T002 e T003.
- **Foundational**: T006, T007, T009, T011, T013, T014, T015 e T017 em paralelo, depois dos seus pré-requisitos diretos (T005, T008, T010, T012 e T016).
- **Runner e backend em paralelo**: T018, T020 e T021 (runner) andam junto com T019 e T022–T026 (backend).
- **US2 e US3 em paralelo** depois da US1, se houver duas pessoas. Os arquivos são diferentes, exceto `types/api.ts`, então combinar T032 e T043.
- **US6 e US7**: o backend da US7 (T053, T054) pode rodar em paralelo com a US6.

---

## Parallel Example: User Story 1

```text
# Testes em paralelo (pacotes diferentes):
Task: T018 runner/tests/test_executor_handoff.py
Task: T019 backend/tests/test_handoff_dispatch.py (parte US1)

# Implementação em paralelo por pacote:
Runner:  T020 → T021  (executor.py, sequencial)
Backend: T022 → T023 → T024 → T025 → T026
```

## Parallel Example: User Story 3

```text
Task: T039 backend/tests/test_card_handoffs.py
Task: T040 frontend/src/components/runs/CardHandoff.test.tsx
Task: T043 frontend/src/types/api.ts + services/api.ts
Task: T047 frontend/src/components/runs/AgentRunList.tsx
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Fase 1 (Setup) e Fase 2 (Foundational).
2. Fase 3 (US1), com os flags ligados por fixture nos testes.
3. **Parar e validar**: T018 e T019 passam; o cenário 3 e o 4 do quickstart funcionam com os flags ligados no banco.

### Incremental Delivery

1. US1 + US2: a feature fica usável pela UI de configuração (MVP entregável).
2. US4 + US5: as regras de envio e o ciclo de vida ficam completos.
3. US3: visibilidade e edição humana.
4. US6: MCP.
5. US7: PR writer.
6. Polish: README, ADR Accepted, graphify e PR para `main`.

---

## Notes

- Os flags vêm desligados. Nenhum quadro existente muda de comportamento até alguém ligar um flag (SC-003). O T018 (f) e o T019 (g) garantem isso.
- As versões de `card_handoffs` são imutáveis. Nenhuma tarefa cria UPDATE ou DELETE nelas.
- O handoff entra só em jobs de card. `run_stage_job` e `run_discover_job` não mudam.
- Fazer commit ao fim de cada fase. O PR final inclui os arquivos do graphify (CLAUDE.md do projeto).

## Implementação (2026-10-30)

- T001–T058 feitas. T059 (quickstart manual), T060 (graphify) e T061 (PR) ficam pendentes: o `backend/.env` aponta para um Postgres remoto, então a migração não foi aplicada nem a UI verificada no navegador.
- Desvios do plano:
  - O teste de recusa do runner v4 entrou em `backend/tests/test_websocket_protocol.py`, junto dos testes v2 e v3. `test_ws_protocol_v5.py` cobre só o formato das mensagens.
  - Os toggles de handoff ficaram num componente próprio, `frontend/src/components/boards/ColumnHandoffSettings.tsx` (+ `.test.tsx`), renderizado pelo `BoardColumnsEditor`.
  - `agent_runs.consumed_handoff_id` não tem FK, para evitar o ciclo com `card_handoffs.agent_run_id` (data-model.md).
  - O ESLint não tem configuração no repositório, então `npm run lint` não roda. O typecheck e o Vitest passam.
