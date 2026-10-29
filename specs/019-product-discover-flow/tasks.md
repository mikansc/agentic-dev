---

description: "Lista de tarefas da feature 019: Fluxo de Discover de produto"
---

# Tasks: Fluxo de Discover de produto

**Input**: documentos de design em `/specs/019-product-discover-flow/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R17), data-model.md, contracts/discover-api.md, contracts/runner-protocol.md, contracts/agent-envelope.md, contracts/ui-discover.md, contracts/mcp-tools.md, quickstart.md, adr-0012-discover-sessions.md

**Tests**: INCLUÍDOS.
- A constituição (V) exige pytest para rotas REST, mensagens WebSocket e migrações.
- O plano (R17) lista os testes de backend, runner, MCP e frontend.
- Escreva ou ajuste cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário da spec, em ordem de prioridade:
- P1: US1, US2 e US3;
- P2: US4;
- P3: US5.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta).
- **[Story]**: história à qual a tarefa pertence.
- Os caminhos são relativos à raiz do repositório.

### Convenções

- **Idioma.** Textos de interface, mensagens de erro e descrições de tools MCP ficam em português. Código, identificadores, comentários e nomes de teste ficam em inglês, como no resto do repositório.
- **Erros no backend.** Usar `backend/app/services/errors.py`: subclasses de `ConflictError` com `code` próprio, no padrão de `JobRunningError`. Os códigos são os de `contracts/discover-api.md`:
  - `idea_not_refining`, `turn_in_progress`, `questions_pending`;
  - `runner_offline`, `discover_agent_missing`;
  - `not_retryable`, `turn_not_running`, `no_draft`, `answers_invalid`.
- **Testes de backend.**
  - Reaproveitar `client`, `make_project` e `issue`/`bearer` de `backend/tests/conftest.py`, além do runner falso e de `run_db` de `backend/tests/test_websocket_protocol.py`.
  - Helpers usados por mais de um arquivo novo vão para `conftest.py`. Exemplos: `make_idea`, `finish_discover_turn(idea, envelope)` e "runner online para o projeto".
- **Frontend.** styled-components (sem Tailwind), ícones de `lucide-react` (`Lightbulb`, `Square`, `RotateCcw`, `Send`) e componentes base de `frontend/src/styles/ui`.
- **Fonte de verdade da espera.** O estado "turno em andamento" vem sempre de `idea.active_turn` da API, nunca de estado local (R12).
- **Fluxos existentes.** Os fluxos de card (`JOB_DISPATCH`) e de fase (`STAGE_DISPATCH`) não mudam de comportamento.

---

## Phase 1: Setup (governança e dependências)

**Purpose**: registrar a mudança de esquema e de protocolo e preparar as dependências (constituição, Governança; R13, R16).

- [X] T001 Revisar `specs/019-product-discover-flow/adr-0012-discover-sessions.md` contra o plano final e mudar o status de "Proposto" para "Aceito". Ele precisa cobrir:
  - as tabelas `discover_*` e `PipelineScope.discover` (migração `0010`);
  - o protocolo v4 (`DISCOVER_DISPATCH`/`DISCOVER_FINISHED`, `LOG_STREAM.idea_id`, `JOB_CANCEL.task_id` opcional, recusa 4426 da v3);
  - `--resume` com fallback;
  - a worktree fora do `_repo_lock`.
- [X] T002 [P] Adicionar `react-markdown@^9` e `remark-gfm@^4` em `frontend/package.json` (`npm install` atualiza `frontend/package-lock.json`).

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: modelos, migração, protocolo v4 (cloud e runner), worktree, sessão, envelope, orquestração de turnos, agente padrão semeado e a base do frontend. Bloqueia todas as histórias.

**⚠️ CRITICAL**: nenhuma história começa antes desta fase.

### Tests (escrever primeiro)

- [X] T003 [P] Teste de protocolo em `backend/tests/test_websocket_protocol.py`. Cobrir:
  - registro com protocolo 3 fechado com 4426 e protocolo 4 aceito;
  - `DISCOVER_FINISHED` interpretado pela união `RunnerMessage`;
  - `JOB_CANCEL` serializado com `task_id=None`;
  - `LOG_STREAM` com `idea_id` aceito.
- [X] T004 [P] Testes do envelope em `backend/tests/test_discover_envelope.py`, conforme `contracts/agent-envelope.md`:
  - JSON puro; último bloco ```` ```json ````;
  - `text` vazio leva ao fallback; `questions` com 1 ou 5 opções leva ao fallback; rótulo duplicado leva ao fallback; mais de 4 perguntas leva ao fallback;
  - normalização de `recommended` múltiplo;
  - `prd` em turno `chat` leva ao fallback; `prd` em turno `close` é aceito; envelope não-`prd` em `close` gera erro.
- [X] T005 [P] Testes de orquestração em `backend/tests/test_discover_orchestration.py`:
  - `DISCOVER_FINISHED` com sucesso grava a mensagem do agente, zera `active_turn_id`, atualiza `agent_session_id` e faz broadcast de `DISCOVER_UPDATED`;
  - `failed` marca a mensagem de origem como `failed` e cria uma mensagem `system/error`;
  - finalização obsoleta é ignorada;
  - `session_reset` fica registrado no turno;
  - `on_runner_lost` falha os turnos ativos;
  - `LOG_STREAM` com `idea_id` gera broadcast de `DISCOVER_LOG`.
- [X] T006 [P] Teste de migração em `backend/tests/test_migration_0010_data.py`:
  - projeto sem agente "Discover" recebe o agente padrão e o passo `discover`;
  - projeto com "Discover" compatível só ganha o vínculo;
  - projeto com "Discover" `can_write` recebe "Discover (padrão)";
  - downgrade remove as tabelas.

  Também adicionar `0010` a `backend/tests/test_migrations.py`.
- [X] T007 [P] Teste de semente em `backend/tests/test_projects.py` (ou no arquivo de projetos existente): `create_project` cria o agente "Discover" (`can_write=false`, `command=None`) e o `PipelineStep(scope=discover, target=discover)`.
- [X] T008 [P] Teste em `runner/tests/test_agent_output.py`: o evento `{"type":"system","subtype":"init","session_id":"abc"}` expõe `parser.session_id == "abc"`, e os eventos existentes continuam iguais.
- [X] T009 [P] Testes em `runner/tests/test_discover_worktree.py`, com repositório git temporário e `origin` local:
  - a worktree é criada em `<data>/worktrees/<project_id>/discover`, em checkout destacado de `origin/main`;
  - um commit novo no origin aparece depois do `prepare()`;
  - com um turno ativo, o `prepare()` não atualiza;
  - falha de `fetch` emite aviso e não lança exceção;
  - caminho estável entre chamadas.
- [X] T010 [P] Testes em `runner/tests/test_executor.py`:
  - `submit` roteia `DISCOVER_DISPATCH` para `run_discover_job`;
  - sem `session_id`, o prompt traz as instruções do agente e a mensagem, sem `--resume`;
  - com `session_id`, o comando tem `--resume <id>` e o prompt é só a mensagem;
  - erro "No conversation found" leva a uma nova tentativa com o transcript e `session_reset=true`;
  - não adquire `_repo_lock` (roda em paralelo com um job de card bloqueado);
  - cancelamento envia `DISCOVER_FINISHED{status: cancelled}`;
  - `--disallowedTools` inclui as tools `*idea*`.
- [X] T011 [P] Teste em `runner/tests/test_client.py`: `PROTOCOL_VERSION == 4`, e `DISCOVER_DISPATCH` é entregue ao executor.

### Implementation — backend

- [X] T012 Adicionar os enums `IdeaStatus`, `DiscoverAuthor`, `DiscoverMessageKind`, `DiscoverMessageState`, `DiscoverTurnKind` e `DiscoverTurnStatus`, e `PipelineScope.DISCOVER = "discover"`, em `backend/app/models/enums.py`.
- [X] T013 Criar `DiscoverIdea`, `DiscoverMessage` e `DiscoverTurn` em `backend/app/models/discover.py`, conforme `data-model.md`:
  - FKs e `ondelete`; `use_alter` em `active_turn_id`;
  - unique `(idea_id, seq)`, unique `delivery_id` e `job_id`;
  - índice `(project_id, updated_at)`.

  Também registrar em `backend/app/models/__init__.py` e adicionar a relação `source_idea` (viewonly) em `backend/app/models/delivery.py`.
- [X] T014 Criar `backend/app/services/discover_defaults.py` com `DEFAULT_DISCOVER_AGENT` e `DISCOVER_CLOSE_INSTRUCTION`.
  - `DEFAULT_DISCOVER_AGENT` tem `name="Discover"`, `description`, `can_write=False`, `command=None`, `skills=[]` e `prompt` com as regras de "Instruções do agente padrão" de `contracts/agent-envelope.md`, incluindo o contrato do envelope e o template de PRD com as 8 seções.
  - `DISCOVER_CLOSE_INSTRUCTION` segue o texto do contrato.
  - Exportar também `ensure_discover_defaults(session, project)`, que é idempotente, segue a regra de conflito de nome de R10 e é usada por `create_project` e pela migração.
- [X] T015 Criar a migração `backend/alembic/versions/0010_discover.py`, com `revision="0010"` e `down_revision="0009"`, no estilo de `0009_card_resume_step.py`:
  - cria as 3 tabelas;
  - semente de dados por projeto, com SQL ou core, sem importar modelos ORM, replicando a regra de `ensure_discover_defaults`;
  - downgrade remove os passos `discover`, as tabelas e os agentes padrão sem uso.

  Depende de T012–T014.
- [X] T016 Chamar `ensure_discover_defaults` em `create_project` em `backend/app/services/projects.py`, depois de `seed_defaults`.
- [X] T017 [P] Adicionar ao `backend/app/schemas/ws_messages.py`:
  - os modelos `DiscoverDispatch` e `DiscoverFinished`, com os campos de `contracts/runner-protocol.md`;
  - `DiscoverFinished` na união `RunnerMessage`;
  - `LogStreamMsg.idea_id: uuid.UUID | None = None`;
  - `JobCancel.task_id: uuid.UUID | None = None`;
  - os eventos de navegador `DiscoverUpdatedEvent` e `DiscoverLogEvent`;
  - `RUNNER_PROTOCOL_VERSION = 4`.
- [X] T018 [P] Criar `backend/app/schemas/discover.py` com os schemas Pydantic de `contracts/discover-api.md`:
  - `DiscoverOption`, `DiscoverQuestion`, `DiscoverAnswer`;
  - `IdeaMessageRead`, `IdeaTurnRead`, `IdeaSummary`, `IdeaRead` (com `draft` e `active_turn`), `IdeaPage`;
  - as requisições `IdeaCreate{text}` (1 a 20.000 caracteres depois do `strip`), `IdeaMessageCreate{text}`, `IdeaAnswersCreate` e `IdeaConfirm{title, objective, prd}`.
- [X] T019 [P] Criar `backend/app/services/discover_envelope.py`, conforme R5 e `contracts/agent-envelope.md`, com:
  - os modelos `TextEnvelope`, `QuestionsEnvelope` e `PrdEnvelope` (união discriminada);
  - `parse_envelope(output, kind) -> Envelope | None`, com `None` significando fallback;
  - `render_answers(questions, answers) -> str`, no formato de R8;
  - `render_transcript(messages, limit=200_000) -> str`, no formato de `contracts/runner-protocol.md`.
- [X] T020 Adicionar as classes de conflito com os códigos listados nas Convenções em `backend/app/services/errors.py`.
- [X] T021 Criar o núcleo de `backend/app/services/discover.py`:
  - `_lock_idea(session, idea_id)` com `SELECT … FOR UPDATE`;
  - `_check_can_start_turn(idea, *, answering=False)`, com as pré-condições de `data-model.md`, incluindo runner online via `manager` e passo `discover` configurado;
  - `_next_seq`, `_add_message`;
  - `start_turn(session, idea, kind, message, content)`: cria o `DiscoverTurn` com `agent_snapshot`, define `active_turn_id` e toca `updated_at`;
  - `get_idea_read(session, idea_id)`, que monta `IdeaRead` com mensagens ordenadas, `active_turn` e `draft`.
- [X] T022 Implementar em `backend/app/services/orchestrator.py`:
  - **`dispatch_discover_turn(idea, turn, message)`:** monta `DiscoverDispatch` com `step_specs` do passo `discover`, `session_id=idea.agent_session_id`, `transcript` e `base_branch=project.default_branch`, e registra `active_jobs[job_id] = None`. Se `send_to_runner` devolver `false`, finaliza o turno como `failed`.
  - **`handle_discover_finished(msg)`:** segue as transições de turno de `data-model.md`, usando `parse_envelope` para `chat` e `close`. Para `close`, grava `draft_*` e atualiza a mensagem `prd_status`. Faz broadcast de `DISCOVER_UPDATED`.
  - **`on_runner_lost`:** passa a finalizar como `failed` os turnos de discover dos jobs do runner perdido, com erro "Runner desconectado".
- [X] T023 Em `backend/app/api/websocket.py`, adicionar `case DiscoverFinished()`, que chama `orchestrator.handle_discover_finished`. No `case LogStreamMsg`, quando houver `idea_id`, fazer broadcast de `DiscoverLogEvent` para o projeto da ideia.

### Implementation — runner

- [X] T024 [P] Em `runner/agentic_runner/tools/agent_output.py`, tratar o evento `system`/`init` e expor `session_id`. Expor também o texto de erro do `result` para detectar a sessão inexistente.
- [X] T025 [P] Criar `runner/agentic_runner/discover_worktree.py` com a classe `DiscoverWorktree(data_dir, repo_path, project_id)`:
  - `path`;
  - `async prepare(base_branch, log)`: cria via `git worktree add --detach` se faltar; atualiza com `fetch` + `checkout --detach --force origin/<base>` só quando `active == 0`; falha de `fetch` vira aviso;
  - context manager `turn()`, que incrementa e decrementa `active` sob um `asyncio.Lock`.

  O diretório de dados vem da configuração da CLI (`runner/agentic_runner/cli.py`). Se não existir, adicionar a opção `--data-dir` com default `~/.agentic-runner`.
- [X] T026 Em `runner/agentic_runner/executor.py`, implementar:
  - `DISCOVER_AGENT_COMMAND`;
  - `build_discover_prompt(job, with_context: bool)` (R11);
  - `run_discover_job(job)`: worktree → `WorkspaceGuard` (somente leitura) → `_run_agent` com `cwd` na worktree e `session_flags` → fallback único sem `--resume` em caso de sessão inexistente → emite `DISCOVER_FINISHED`. Em `CancelledError`, emite `status=cancelled`. `LOG_STREAM` sai com `job_id` e `idea_id`.
  - `submit` passa a despachar por `job["type"]`;
  - `--disallowedTools` acrescenta `mcp__agentic-dev__*idea*` nos turnos de discover.

  Depende de T024 e T025.
- [X] T027 Em `runner/agentic_runner/client.py`, definir `PROTOCOL_VERSION = 4` e rotear `DISCOVER_DISPATCH` para `executor.submit`. Garantir que `DISCOVER_FINISHED` entra na fila de reenvio offline.

### Implementation — frontend base

- [X] T028 [P] Adicionar os tipos de `contracts/discover-api.md` em `frontend/src/types/api.ts`:
  - `IdeaStatus`, `IdeaSummary`, `Idea`, `IdeaMessage`, `IdeaTurn`, `DiscoverQuestion`, `DiscoverOption`, `DiscoverAnswer`;
  - os eventos `DiscoverUpdatedEvent` e `DiscoverLogEvent`;
  - `Delivery.source_idea_id`;
  - `Pipeline.discover`.
- [X] T029 Em `frontend/src/services/api.ts`, adicionar ao objeto `api`:
  - `listIdeas`, `getIdea`, `createIdea`, `sendIdeaMessage`, `answerIdeaQuestions`;
  - `retryIdeaMessage`, `cancelIdeaTurn`, `closeIdea`, `confirmIdea`, `discardIdea`.

  Depende de T028.
- [X] T030 Em `frontend/src/hooks/useWebSocket.ts`:
  - adicionar `queryKeys.ideas(projectId)` e `queryKeys.idea(ideaId)`;
  - `DISCOVER_UPDATED` invalida as duas chaves;
  - `DISCOVER_LOG` é publicado num emissor consumido por `frontend/src/hooks/useDiscoverLog.ts` (novo; últimas 200 linhas por ideia).

  Cobrir com teste em `frontend/src/hooks/useWebSocket.test.ts`.
- [X] T031 [P] Criar `frontend/src/components/common/Markdown.tsx` com `react-markdown` + `remark-gfm`, sem HTML bruto e com a tipografia do tema (títulos, listas, tabelas, código).
- [X] T032 Registrar a seção `discover` em `frontend/src/routes/paths.ts` (`SECTION_LABELS.discover = "Discover"`) e as três rotas de `contracts/ui-discover.md` em `frontend/src/routes/AppRoutes.tsx`, com páginas placeholder. Adicionar o item "Discover" (`Lightbulb`) antes de "Entregas" em `PROJECT_ITEMS` de `frontend/src/components/layout/Sidebar.tsx`.
- [X] T033 [P] Criar ou expor o hook `useRunnerOnline(projectId)` a partir do estado de `RUNNER_STATUS` já mantido pelo frontend, em `frontend/src/hooks/useRunnerOnline.ts` ou reaproveitando o hook existente.

**Checkpoint**: backend, runner e protocolo v4 prontos (T003–T011 passando). Rotas do frontend navegáveis.

---

## Phase 3: User Story 1 - Descrever uma ideia e refiná-la conversando com o agente (Priority: P1) 🎯 MVP

**Goal**: criar a ideia, abrir o chat, trocar mensagens de texto com o agente, ver o indicador de espera, interromper e reenviar mensagens falhas.

**Independent Test**: num projeto com runner conectado, descrever uma ideia e enviar. O teste passa se aparecer "Pensando…", chegar a primeira resposta, uma resposta do usuário gerar nova resposta do agente, e "Interromper" marcar a mensagem como interrompida (quickstart 1, 4, 5, 8, 9 e 10).

### Tests for User Story 1

- [X] T034 [P] [US1] Testes de API em `backend/tests/test_discover_api.py`:
  - `POST /projects/{pid}/ideas` cria a ideia (título da 1ª linha, truncado em 120), a mensagem do usuário e um turno `running`, e despacha;
  - sem runner, `409 runner_offline`, sem ideia criada;
  - texto vazio, `422`;
  - `POST /ideas/{id}/messages` com turno ativo, `409 turn_in_progress`;
  - `cancel` marca a mensagem como `interrupted` e o turno como `cancelled` e envia `JOB_CANCEL{task_id: null}`;
  - `retry` só vale para a última mensagem `failed` (senão `409 not_retryable`);
  - `GET /ideas/{id}` traz `active_turn`.
- [X] T035 [P] [US1] Testes em `frontend/src/pages/IdeaChatPage.test.tsx`:
  - com `active_turn`, mostra "Pensando…" e o input desabilitado;
  - resposta de texto renderizada como Markdown;
  - "Interromper" chama `cancelIdeaTurn`;
  - runner offline desabilita com o aviso;
  - mensagem `failed` mostra "Reenviar".

  Testes em `frontend/src/components/discover/ChatInput.test.tsx`: Enter envia, Shift+Enter quebra a linha e o motivo de bloqueio aparece.

### Implementation for User Story 1

- [X] T036 [US1] Em `backend/app/services/discover.py`, implementar `create_idea(session, project_id, text, user)`, `send_message(session, idea_id, text)`, `retry_message(session, idea_id, message_id)` e `cancel_turn(session, idea_id, turn_id)`. As regras estão em `data-model.md` e em R14. Cada operação faz o dispatch e o broadcast depois do commit.
- [X] T037 [US1] Criar `backend/app/api/v1/discover.py` com as rotas `POST /projects/{pid}/ideas`, `GET /ideas/{id}`, `POST /ideas/{id}/messages`, `POST /ideas/{id}/messages/{mid}/retry` e `POST /ideas/{id}/turns/{tid}/cancel`, com a mesma checagem de acesso ao projeto das rotas existentes. Registrar o router em `backend/app/api/v1/__init__.py` (ou no agregador de routers existente).
- [X] T038 [P] [US1] Criar `frontend/src/components/discover/IdeaComposer.tsx`:
  - `TextArea` "Descreva sua ideia" e botão "Iniciar refinamento";
  - bloqueado com texto vazio ou runner offline;
  - ao concluir `createIdea`, navega para o chat.
- [X] T039 [P] [US1] Criar em `frontend/src/components/discover/`:
  - `MessageBubble.tsx`, cobrindo os tipos `text`, `error` e `prd_status` e os selos "interrompida"/"falhou" + "Reenviar";
  - `ThinkingIndicator.tsx`, com "Pensando…" animado (`prefers-reduced-motion`), "Interromper" e a atividade recolhível via `useDiscoverLog`;
  - `ChatThread.tsx`, que rola até o fim a cada nova mensagem.
- [X] T040 [P] [US1] Criar `frontend/src/components/discover/ChatInput.tsx`, com o motivo de bloqueio vindo por prop: turno ativo, perguntas pendentes, runner offline ou ideia não `refining`.
- [X] T041 [US1] Implementar `frontend/src/pages/DiscoverPage.tsx` (por ora só com `IdeaComposer`) e `frontend/src/pages/IdeaChatPage.tsx`. A página de chat usa `useQuery(queryKeys.idea)` e combina `ChatThread`, `ThinkingIndicator` (quando há `active_turn`) e `ChatInput`, além de um cabeçalho simples com título e status.

**Checkpoint**: US1 funcional. A conversa de texto ponta a ponta funciona (quickstart 1, 4, 5, 8, 9 e 10).

---

## Phase 4: User Story 2 - Responder às perguntas estruturadas do agente (Priority: P1)

**Goal**: perguntas do agente viram um card interativo, e as respostas, com seleção única ou múltipla e "Outro", são validadas e enviadas juntas. O input livre fica bloqueado enquanto houver perguntas pendentes.

**Independent Test**: provocar uma resposta com 2 perguntas (uma `multiSelect`), responder uma com opção e outra com "Outro". O teste passa se o card ficar em modo leitura e chegar uma nova resposta (quickstart 2 e 3).

### Tests for User Story 2

- [X] T042 [P] [US2] Ampliar `backend/tests/test_discover_api.py`:
  - com uma mensagem `questions` pendente, `POST /messages` devolve `409 questions_pending`;
  - `POST /answers` válido marca `answered=true`, cria a mensagem `answers` com o `body` de R8 e despacha;
  - devolvem `422 answers_invalid`: pergunta faltando, rótulo inexistente, dois itens com `multiSelect=false`, `other` só com espaços, `question_message_id` que não é o card pendente mais recente.
- [X] T043 [P] [US2] Testes em `frontend/src/components/discover/QuestionCard.test.tsx`:
  - radio versus checkbox conforme `multiSelect`;
  - selo "Recomendada";
  - "Outro" conta como resposta;
  - "Enviar respostas" desabilitado até todas as perguntas estarem respondidas;
  - payload enviado no formato `DiscoverAnswer[]`;
  - modo leitura mostra as escolhas.

### Implementation for User Story 2

- [X] T044 [US2] Em `backend/app/services/discover.py`, implementar `answer_questions(session, idea_id, question_message_id, answers)`, com a validação de "Respostas" de `data-model.md` e `render_answers` para o `body`. Expor a rota `POST /ideas/{id}/answers` em `backend/app/api/v1/discover.py`.
- [X] T045 [P] [US2] Criar `frontend/src/components/discover/QuestionCard.tsx`, conforme `contracts/ui-discover.md`. Tem um modo interativo e um modo leitura, este alimentado pela mensagem `answers` que referencia o card.
- [X] T046 [US2] Integrar `QuestionCard` em `MessageBubble` e `IdeaChatPage`:
  - com uma mensagem `questions` não respondida, o `ChatInput` recebe o motivo "Responda às perguntas acima";
  - o envio chama `answerIdeaQuestions`;
  - o `text` introdutório do envelope aparece acima do card.

  Arquivos: `frontend/src/components/discover/MessageBubble.tsx` e `frontend/src/pages/IdeaChatPage.tsx`.

**Checkpoint**: US1 + US2. O grilling completo funciona no chat.

---

## Phase 5: User Story 3 - Fechar a ideia e gerar a Entrega (Priority: P1)

**Goal**: "Fechar ideia" gera o PRD, que passa pela revisão editável (com opção de voltar ao chat) antes de virar uma Entrega, com o PRD como rascunho da 1ª fase. A ideia passa a "Fechada", com links nos dois sentidos.

**Independent Test**: com uma conversa existente, fechar, editar uma linha do PRD e confirmar. O teste passa se a Entrega aparecer com o PRD editado na fase Discovery em rascunho e a ideia ficar "Fechada" (quickstart 11, 12 e 13).

### Tests for User Story 3

- [X] T047 [P] [US3] Ampliar `backend/tests/test_discover_api.py`:
  - **`close`:** cria um turno `close` e a mensagem `prd_status{generating}`, com `DISCOVER_DISPATCH.kind="close"` e a mensagem `DISCOVER_CLOSE_INSTRUCTION`.
  - **Finalização do `close`:** com `prd` válido, grava o `draft` e a `prd_status` fica `ready`; com envelope inválido, o turno fica `failed`.
  - **`confirm`:**
    - cria a Entrega (título e objetivo do corpo), com a etapa da 1ª fase em `content=prd` e `status=draft`;
    - a ideia fica `closed`, com `delivery_id`;
    - faz broadcast de `DELIVERY_UPDATED` e `DISCOVER_UPDATED`;
    - sem rascunho, `409 no_draft`;
    - com turno ativo, `409 turn_in_progress`.
  - **Atomicidade:** uma falha simulada em `create_delivery` não muda o status da ideia.
  - **Somente leitura:** depois do `confirm`, `messages`, `answers`, `close` e `discard` devolvem `409 idea_not_refining`.
  - **`GET /deliveries/{id}`:** traz `source_idea_id`.
- [X] T048 [P] [US3] Testes em `frontend/src/pages/IdeaReviewPage.test.tsx`:
  - pré-preenche a partir de `idea.draft`;
  - alterna entre as abas Editar e Visualizar;
  - "Voltar ao chat" navega sem chamar a API;
  - "Criar Entrega" envia os valores editados e navega para a Entrega;
  - sem `draft`, redireciona para o chat.

### Implementation for User Story 3

- [X] T049 [US3] Em `backend/app/services/deliveries.py`, extrair de `update_stage` uma função interna que grava o conteúdo e o status `draft` na etapa sem fazer commit nem broadcast, para que o `confirm` possa compô-la. O comportamento público de `update_stage` não muda.
- [X] T050 [US3] Em `backend/app/services/discover.py`, implementar:
  - `close_idea(session, idea_id)`: pré-condições de turno, mensagem `prd_status{generating}` e `start_turn(kind=close)` com `DISCOVER_CLOSE_INSTRUCTION`;
  - `confirm_idea(session, idea_id, data)`: numa transação, executa `create_delivery`, grava a etapa da 1ª fase e define `status=closed`, `delivery_id` e `closed_at`. Os broadcasts acontecem depois do commit.

  Expor as rotas `POST /ideas/{id}/close` e `POST /ideas/{id}/confirm` em `backend/app/api/v1/discover.py`.
- [X] T051 [P] [US3] Adicionar `source_idea_id` a `DeliveryRead` em `backend/app/schemas/delivery.py`, carregado pela relação `source_idea` nas consultas de Entrega de `backend/app/services/deliveries.py`.
- [X] T052 [P] [US3] Criar `frontend/src/components/discover/IdeaHeader.tsx`, com título, `IdeaStatusBadge` (`frontend/src/components/discover/IdeaStatusBadge.tsx`) e as ações:
  - "Fechar ideia", habilitado só em `refining`, sem turno ativo e com runner online;
  - "Revisar PRD", quando houver `draft`;
  - "Ver Entrega", quando a ideia estiver `closed`.

  Substitui o cabeçalho simples de `IdeaChatPage`.
- [X] T053 [US3] Criar `frontend/src/pages/IdeaReviewPage.tsx`, conforme `contracts/ui-discover.md` (`PrdReview`, com campos, abas Editar/Visualizar usando `Markdown` e os botões). Em `MessageBubble`, a `prd_status` `ready` ganha o link "Revisar PRD". O banner "PRD gerado" aparece em `IdeaChatPage` quando a `prd_status` muda para `ready`.
- [X] T054 [US3] Em `IdeaChatPage`, quando a ideia estiver `closed` ou `discarded`, trocar o `ChatInput` por um banner de somente leitura, com o link "Ver Entrega" se houver `delivery_id`. Na página de detalhe da Entrega (`frontend/src/components/delivery/`, onde ficam o título e o objetivo), exibir "Ver conversa de origem" quando `source_idea_id` existir.

**Checkpoint**: as três histórias P1 completas. O MVP vai de ideia a Entrega (quickstart 1 a 13).

---

## Phase 6: User Story 4 - Retomar e gerenciar ideias (Priority: P2)

**Goal**: lista de ideias com status e última atividade, retomada com contexto preservado (inclusive pelo fallback de sessão) e descarte.

**Independent Test**: iniciar uma ideia, sair, voltar pela lista e enviar uma mensagem que referencia o histórico. Descartar outra ideia (quickstart 6, 7 e 14).

### Tests for User Story 4

- [X] T055 [P] [US4] Ampliar `backend/tests/test_discover_api.py`:
  - `GET /projects/{pid}/ideas` ordenado por `updated_at desc`, com filtro `status`, paginação (`next_offset`) e `has_active_turn`;
  - `discard` com confirmação: status `discarded` e `discarded_at`; com turno ativo, `409`;
  - o dispatch do 2º turno leva `session_id` = o último `session_id` recebido, e um `transcript` sem a mensagem atual;
  - transcript acima de 200 mil caracteres é truncado com o marcador.
- [X] T056 [P] [US4] Testes em `frontend/src/pages/DiscoverPage.test.tsx`:
  - a lista mostra título, status e atividade relativa;
  - estado vazio;
  - clique navega para o chat.

  Em `IdeaChatPage.test.tsx`: "Descartar" pede confirmação e chama `discardIdea`.

### Implementation for User Story 4

- [X] T057 [US4] Em `backend/app/services/discover.py`, implementar `list_ideas(session, project_id, status, limit, offset)` e `discard_idea(session, idea_id)`. Expor `GET /projects/{pid}/ideas` e `POST /ideas/{id}/discard` em `backend/app/api/v1/discover.py`.
- [X] T058 [P] [US4] Criar `frontend/src/components/discover/IdeaList.tsx`, com itens que usam `IdeaStatusBadge` e a data relativa, e o estado vazio. Integrar abaixo do `IdeaComposer` em `frontend/src/pages/DiscoverPage.tsx`.
- [X] T059 [US4] Adicionar "Descartar" com `ConfirmDialog` em `frontend/src/components/discover/IdeaHeader.tsx`. Garantir que reabrir a ideia durante um turno mostre o `ThinkingIndicator` (derivado de `active_turn`) e que a atividade de `DISCOVER_LOG` continue a partir da reabertura.

**Checkpoint**: US4 funcional (quickstart 6, 7 e 14).

---

## Phase 7: User Story 5 - Configurar o agente de discover do projeto (Priority: P3)

**Goal**: vincular ou trocar o agente de Discover na tela de Pipelines, validar que ele é somente leitura e sem comando próprio, e bloquear o Discover quando não houver vínculo.

**Independent Test**: editar o template de PRD do agente "Discover" e fechar uma ideia: o PRD deve seguir o template editado. Remover o vínculo e verificar o bloqueio (quickstart 15 e 16).

### Tests for User Story 5

- [X] T060 [P] [US5] Testes de pipeline em `backend/tests/test_pipelines.py` (ou no arquivo de pipeline existente):
  - `GET /pipeline` traz `discover`;
  - `PUT` com `discover: [{agent_id}]` troca o vínculo;
  - `discover: []` remove o vínculo;
  - campo omitido não muda nada;
  - erros `422`: agente `can_write` (`discover_agent_can_write`), agente com `command` (`discover_agent_custom_command`) e 2 itens (`discover_too_many_steps`).

  Em `test_discover_api.py`: sem vínculo, `POST /ideas` devolve `409 discover_agent_missing`. Também adicionar: um agente usado em `discover` não pode ser excluído (mesma regra das outras pipelines).
- [X] T061 [P] [US5] Testes em `frontend/src/components/settings/PipelineSettings.test.tsx`: a aba "Discover" lista só agentes compatíveis, e salvar envia `discover`.

### Implementation for User Story 5

- [X] T062 [US5] Fazer as mudanças de pipeline no backend:
  - `PipelineUpdate.discover: list[StepConfig] | None` em `backend/app/schemas/stage_config.py`;
  - leitura e gravação do escopo `discover` e a validação de R10 em `backend/app/services/projects.py`, ao lado de `_validate_agents`;
  - o `GET` de pipeline passa a devolver `discover`.

  A checagem de agente em uso ao excluir (`agents.delete_agent`) passa a considerar o escopo `discover`.
- [X] T063 [US5] Adicionar a aba "Discover" em `frontend/src/components/settings/PipelineSettings.tsx`, com um seletor de agente único, só com agentes `can_write=false` e sem `command`, e uma opção "Nenhum". Incluir `discover` no payload de `api.updatePipeline` em `frontend/src/services/api.ts`.
- [X] T064 [US5] Nos avisos do frontend, quando a API devolver `409 discover_agent_missing`:
  - `IdeaComposer` e `ChatInput` mostram "Nenhum agente de Discover configurado", com link para `pipelines/discover`;
  - o mesmo aviso aparece antes de enviar, se o pipeline carregado não tiver `discover`.

  Arquivos: `frontend/src/components/discover/IdeaComposer.tsx` e `frontend/src/components/discover/ChatInput.tsx`.

**Checkpoint**: todas as histórias completas.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T065 [P] Testes de contrato e de integração para as tools de `contracts/mcp-tools.md` em `mcp-server/tests/contract/test_tools.py` e `mcp-server/tests/integration/test_flows.py`. Cobrir:
  - create → get até `active_turn` ser nulo;
  - `send_idea_message` com perguntas pendentes devolve `conflito/questions_pending`;
  - fluxo close → confirm;
  - `discard_idea` exige `confirm=true`.
- [X] T066 Criar `mcp-server/agentic_mcp/tools/discover.py` com as 9 tools de `contracts/mcp-tools.md` e registrá-las em `mcp-server/agentic_mcp/server.py`, acrescentando à instrução do servidor uma frase sobre o fluxo ideia → PRD → Entrega.
- [X] T067 [P] Atualizar `README.md`:
  - seção "Discover" (fluxo, perguntas, fechamento);
  - runner com protocolo 4;
  - requisito de `git worktree` e diretório de dados do runner;
  - o comportamento de retomada de sessão entre máquinas.
- [X] T068 [P] Rodar `cd backend && uv run mypy app`, `cd frontend && npm run typecheck` e o lint do repositório, e corrigir as pendências dos arquivos novos.
- [ ] T069 Executar os cenários manuais 1 a 16 e o roteiro MCP de `specs/019-product-discover-flow/quickstart.md`, com runner real e `claude` autenticado. Registrar desvios como tarefas de correção.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1):** sem dependências.
- **Foundational (Phase 2):** depende do Setup e bloqueia todas as histórias.
  - Dentro do backend: T012 → T013 → T014 → T015/T016; T017–T020 em paralelo; T021 depende de T013, T018 e T020; T022 depende de T017, T019 e T021; T023 depende de T022.
  - Dentro do runner: T024 e T025 em paralelo, depois T026 e então T027.
  - Dentro do frontend: T028 → T029 → T030; T031–T033 em paralelo.
- **US1 (Phase 3):** depende da Foundational.
- **US2 (Phase 4):** depende de US1, porque usa `IdeaChatPage`, `MessageBubble` e `ChatInput`.
- **US3 (Phase 5):** depende de US1. Pode correr em paralelo com US2, já que no backend os arquivos de serviço são compartilhados mas as funções são independentes. No frontend, conflita em `MessageBubble` e `IdeaChatPage`, então é preciso coordenar.
- **US4 (Phase 6):** depende de US1. O `IdeaHeader` vem de US3 (T052); se US4 vier antes, criar o `IdeaHeader` em US4.
- **US5 (Phase 7):** depende só da Foundational (backend) e pode correr em paralelo com US1–US4. T064 depende de T038 e T040.
- **Polish (Phase 8):** MCP (T065–T066) depende das rotas de US1–US4. T069 vem por último.

### Within Each User Story

- Os testes vêm antes e precisam falhar.
- Serviço → rota → componentes → página.
- Cada checkpoint é validado pelo trecho do quickstart indicado.

## Parallel Example: Phase 2

```text
# Testes em paralelo (arquivos distintos):
T003 test_websocket_protocol.py | T004 test_discover_envelope.py | T005 test_discover_orchestration.py
T006 test_migration_0010_data.py | T008 runner test_agent_output.py | T009 runner test_discover_worktree.py | T010 runner test_executor.py

# Implementação em paralelo, depois dos enums e modelos (T012–T013):
T017 ws_messages.py | T018 schemas/discover.py | T019 discover_envelope.py | T024 agent_output.py | T025 discover_worktree.py | T028 types/api.ts | T031 Markdown.tsx
```

## Parallel Example: User Story 1

```text
T034 backend test_discover_api.py | T035 IdeaChatPage.test.tsx + ChatInput.test.tsx
T038 IdeaComposer.tsx | T039 MessageBubble/ThinkingIndicator/ChatThread | T040 ChatInput.tsx
```

## Parallel Example: User Story 3

```text
T047 backend tests | T048 IdeaReviewPage.test.tsx
T051 DeliveryRead.source_idea_id | T052 IdeaHeader.tsx + IdeaStatusBadge.tsx
```

## Implementation Strategy

### MVP First

1. Fazer as Phases 1 e 2 (Setup e Foundational).
2. Fazer a Phase 3 (US1) e validar os cenários 1, 4, 5, 8, 9 e 10 do quickstart. Já é demonstrável como um chat com o agente no repositório.
3. Fazer as Phases 4 e 5 (US2 e US3), que completam o MVP de negócio: grilling com perguntas e a ideia virando Entrega.

### Incremental Delivery

4. Fazer a US4 (lista, retomada e descarte), depois a US5 (configuração do agente) e por fim a Phase 8 (MCP, README e validação manual).
5. **Deploy.** Backend e runner precisam subir juntos, porque o protocolo v4 recusa runners v3. Avisar os usuários para atualizar o runner.
