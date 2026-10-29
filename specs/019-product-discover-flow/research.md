# Research: Fluxo de Discover de produto

**Feature**: 019-product-discover-flow | **Date**: 2026-10-29

Ponto de partida no código:

- **Runner** (`runner/agentic_runner/executor.py`)
  - `Executor.submit` escolhe entre dois tipos de job, `run_card_job` (`JOB_DISPATCH`) e `run_stage_job` (`STAGE_DISPATCH`). Os dois compartilham um único `_repo_lock` e rodam em `repo_path`, vindo de `--repo` na CLI.
  - O comando padrão é `claude -p --output-format stream-json --verbose {tool_flags} -- {prompt}`, montado por `render_command`.
  - Agentes sem `can_write` passam pelo `WorkspaceGuard`.
  - `tools/agent_output.py` só processa os eventos `assistant` e `result`. O evento `system`/`init`, que traz o `session_id`, é ignorado hoje.
- **Protocolo** (`backend/app/schemas/ws_messages.py`)
  - Está em `RUNNER_PROTOCOL_VERSION = 3`.
  - As mensagens runner→cloud formam uma união discriminada por `type`.
  - `JobCancel.task_id` é obrigatório (`uuid.UUID`).
- **Orquestrador** (`backend/app/services/orchestrator.py`)
  - `run_stage` envia `STAGE_DISPATCH` e lança `NoRunnerError` sem runner (não há fila para fases). `handle_stage_finished` grava a saída como rascunho.
  - `on_runner_lost` encerra runs e jobs ativos.
  - `RunnerConnection.active_jobs` mapeia `job_id` → `task_id | None`.
- **Agentes e pipelines**
  - `PipelineScope` tem `phase` e `column`. `create_project` semeia só colunas e fases, sem agentes nem passos.
  - `AgentRun` tem CHECK `card_id XOR delivery_id`.
- **Entregas** (`services/deliveries.py`)
  - `create_delivery` cria a Entrega e a etapa vazia da primeira fase.
  - `update_stage` grava o conteúdo como `draft`.
- **Frontend**
  - Rotas ficam em `src/routes/AppRoutes.tsx` sob `projects/:projectId`; a navegação do projeto está em `components/layout/Sidebar.tsx`.
  - As invalidações por evento WS ficam em `hooks/useWebSocket.ts`.
  - Não há biblioteca de Markdown.

---

## R1. Modelo próprio para ideias, mensagens e turnos (sem `AgentRun`)

**Decision**: Três tabelas novas (migração `0010_discover`):

- `discover_ideas`, a ideia;
- `discover_messages`, o histórico ordenado do chat;
- `discover_turns`, cada execução do agente para uma ideia.

O turno guarda o snapshot do agente, a saída bruta, o erro e o `job_id`. Turnos de discover **não** criam `AgentRun`.

**Rationale**:
- O histórico do chat é a fonte de verdade da conversa (FR-006) e precisa de tipos que `AgentRun` não tem: perguntas, respostas, estado "interrompida".
- Usar `AgentRun` exigiria afrouxar o CHECK `card_id XOR delivery_id` e misturaria runs de discover nas listas de runs de cards e fases.
- Um turno é sempre um único agente, então não há cadeia a representar.

**Alternatives considered**:
- `AgentRun` com um `idea_id` novo e o CHECK virando "exatamente um de três": mexe em consultas existentes (`card_chain`, listagens) sem ganho, porque a UI de discover não usa a lista de runs.
- Guardar o histórico como JSON numa coluna da ideia: atrapalha a paginação, a ordenação e as atualizações concorrentes, e torna os testes de transição mais frágeis.

## R2. Novo par de mensagens no protocolo: `DISCOVER_DISPATCH` / `DISCOVER_FINISHED` (protocolo v4)

**Decision**:
- Cloud→runner: `DISCOVER_DISPATCH`.
- Runner→cloud: `DISCOVER_FINISHED`.
- `LOG_STREAM` ganha `idea_id` opcional para a atividade secundária (FR-024).
- `JOB_CANCEL.task_id` passa a ser opcional. O runner já cancela por `job_id` (`Executor.cancel(job_id)`).
- `RUNNER_PROTOCOL_VERSION = 4` no backend e no runner. Runners v3 são recusados com o código 4426 já existente.

Os campos estão em [contracts/runner-protocol.md](contracts/runner-protocol.md).

**Rationale**:
- O job de discover não tem branch, ações, cadeia nem fase. Encaixá-lo em `JOB_DISPATCH` ou `STAGE_DISPATCH` exigiria campos fictícios e ramos condicionais nos dois lados.
- Um runner v3 receberia `DISCOVER_DISPATCH` e, pela escolha binária de `submit`, o trataria como job de fase. Recusar a versão antiga evita esse erro silencioso, e é o mesmo mecanismo usado nas v2 e v3.

**Alternatives considered**:
- Reaproveitar `STAGE_DISPATCH` com `phase="discover"`: o `handle_stage_finished` gravaria a saída numa `DeliveryStageData` inexistente. Seria preciso desviar o fluxo pelo valor de um campo.
- Negociar capacidade por runner, sem subir a versão: mais estados (runner online, mas incapaz de discover) para um caso transitório. Runner e backend sobem juntos no mesmo repositório.

## R3. Conversa retomada com `--resume`, com fallback por transcript

**Decision**:

1. **Registro da sessão.** `AgentOutputParser` passa a ler o evento `{"type":"system","subtype":"init","session_id":...}` e expõe `session_id`. `DISCOVER_FINISHED` devolve o `session_id` do turno, e o cloud grava o valor **mais recente** em `discover_ideas.agent_session_id`, porque `--resume` pode emitir um id novo a cada turno.
2. **Sessão conhecida.** Se `DISCOVER_DISPATCH.session_id` vem preenchido, o runner executa `claude -p ... --resume <session_id> -- <mensagem>`.
3. **Sessão inexistente.** Se o processo terminar sem evento `result` e com erro de sessão, o runner refaz o turno uma vez **sem** `--resume`. O prompt reconstituído traz as instruções do agente, o transcript enviado no dispatch e a nova mensagem. O `DISCOVER_FINISHED` volta com `session_reset: true`. O erro de sessão é reconhecido pelo stderr ou pelo `result` com `is_error` e texto contendo "No conversation found".
4. **Primeiro turno, ou ideia sem `session_id`.** O prompt completo é montado diretamente, sem `--resume`.
5. **Transcript.** O cloud **sempre** envia o transcript renderizado em texto, limitado a 200 mil caracteres (mantém as mensagens mais recentes e marca o corte). O runner só o usa no fallback.

**Rationale**:
- Atende FR-007 e FR-008 sem que o cloud precise saber o que existe no disco do usuário. O cloud nunca acessa a máquina, conforme o Princípio I.
- O resume preserva o que o agente leu do repositório e evita reenviar o histórico a cada turno, o que reduz custo e latência.
- As sessões do CLI ficam indexadas pelo diretório de trabalho. Por isso a worktree de discover tem caminho estável por projeto (R4).

**Alternatives considered**:
- Sempre reenviar o transcript, sem resume: custo e latência crescem a cada turno, e o contexto de leitura do código se perde. Foi rejeitado no refinamento (Q9).
- Processo `claude` interativo vivo (`--input-format stream-json`): é frágil a reconexões e reinícios do runner. Também foi rejeitado no refinamento.
- O runner verificar a existência do arquivo de sessão em `~/.claude/projects/...`: acopla o código ao layout interno do CLI. Tentar e cair no fallback é mais robusto.

## R4. Worktree dedicada por projeto, sem o `_repo_lock`

**Decision**:
- **Local.** O runner mantém uma worktree em `<diretório de dados do runner>/worktrees/<project_id>/discover`, criada sob demanda com `git worktree add --detach <path> origin/<base_branch>`.
- **Atualização.** Antes de cada turno, roda `git fetch origin <base_branch>` e depois `git checkout --detach --force origin/<base_branch>` na worktree. Isso substitui o "pull" combinado no refinamento: o checkout é destacado e nunca há branch local para avançar.
  - A atualização só acontece se **nenhum outro turno de discover** estiver rodando na worktree. O runner controla isso com um contador de turnos ativos guardado por um `asyncio.Lock` próprio, `_discover_lock`.
  - Com outro turno em andamento, o turno usa a versão já presente.
- **Falhas.** Se o `fetch` falhar (rede, lock de ref ocupado por um job de card), o turno segue com a versão local e emite um aviso em `LOG_STREAM`. Se a worktree não puder ser criada, o turno falha com erro legível.
- **Isolamento.** Turnos de discover não usam `_repo_lock` e rodam em paralelo com jobs de card e fase. O `WorkspaceGuard` roda com a raiz na worktree.
- **Branch.** `base_branch` vem de `Project.default_branch`, enviado no dispatch.

**Rationale**:
- Atende FR-022, FR-023 e SC-006: o discover vê sempre o branch padrão limpo e nunca espera um card.
- Pular a atualização enquanto há turno concorrente evita trocar arquivos sob outro agente que os está lendo. A ideia mais nova pode ver código um pouco antigo, o que o edge case da spec aceita.

**Alternatives considered**:
- Checkout principal com `_repo_lock`: um turno esperaria minutos atrás de um card. Rejeitado no refinamento (Q13).
- Uma worktree por ideia: isolamento total, mas uma cópia do repositório por ideia aberta, criada e removida o tempo todo. Também quebra o caminho estável de que o resume precisa, a não ser que se guarde um caminho por ideia.
- `git pull` num branch local da worktree: cria um branch que o usuário não pediu e pode conflitar com `git worktree` se esse branch já estiver em checkout em outro lugar.

## R5. Envelope de resposta interpretado no backend

**Decision**:
- O runner devolve a resposta final do agente **sem interpretar** (`output`). O backend, em `services/discover_envelope.py`, extrai e valida o envelope:
  1. tenta o texto inteiro como JSON;
  2. senão, o último bloco <code>```json … ```</code> do texto;
  3. valida com Pydantic (`DiscoverEnvelope`, uma união discriminada por `type`).
- Tipos aceitos:
  - `text`: `{text}`;
  - `questions`: `{text?, questions[1..4]}`, cada pergunta com 2 a 4 opções;
  - `prd`: `{title, objective, prd}`, válido só em turnos de fechamento.
- Se a validação falhar em turno de conversa, vira mensagem de texto com a saída bruta (FR-010). Se falhar em turno de fechamento, vira falha do fechamento (edge case "Falha na geração do PRD").
- Questions sem `recommended`, ou com mais de uma opção recomendada, são aceitas: a UI destaca a primeira marcada ou nenhuma.
- O contrato está em [contracts/agent-envelope.md](contracts/agent-envelope.md).

**Rationale**:
- Fica um só lugar com regra e testes em pytest (Princípio V). O runner continua genérico.
- O fallback para texto não depende da versão do runner.

**Alternatives considered**:
- Validar no runner: a regra ficaria duplicada, e o runner precisaria conhecer o tipo do turno.
- Flag de saída estruturada do CLI (schema JSON): depende da versão do CLI instalada pelo usuário e não funciona para agentes com outro comando. O contrato no prompt, com fallback tolerante, foi o combinado no refinamento (Q10).
- Tool MCP `ask_user_questions`: rejeitada no refinamento (Q10).

## R6. Um turno por vez por ideia

**Decision**: `discover_ideas.active_turn_id` (FK nula) marca o turno em andamento. Toda operação que inicia turno (mensagem, respostas, fechar) faz, na mesma transação:

1. lê a ideia com `SELECT … FOR UPDATE`, que é no-op no SQLite dos testes, onde a escrita já é serializada;
2. exige `status = refining`, `active_turn_id IS NULL` e nenhum card de perguntas pendente;
3. cria a mensagem e o turno e preenche `active_turn_id`.

Se alguma condição falhar, devolve `409` com código (`turn_in_progress`, `questions_pending`, `idea_not_refining`). `DISCOVER_FINISHED` e o cancelamento zeram `active_turn_id`.

**Rationale**: Garante FR-019 e o envio duplo do edge case no servidor, independentemente de quantas abas estejam abertas.

**Alternatives considered**: índice parcial único em `discover_turns(idea_id) WHERE status='running'`. Funciona no Postgres, mas exige outro DDL no SQLite e não cobre a regra das perguntas pendentes.

## R7. Runner offline: sem fila

**Decision**:
- Sem runner online, as operações que iniciam turno devolvem `409 runner_offline`. O frontend já recebe `RUNNER_STATUS` e desabilita os envios (FR-020).
- Em `on_runner_lost`, os turnos de discover ativos daquele runner viram `failed`, com erro "Runner desconectado". A mensagem de origem fica `failed`, uma mensagem `error` entra no histórico e o broadcast é feito.
- O usuário reenvia pelo botão "Reenviar" da mensagem falha (`POST …/messages/{id}/retry`), que cria um novo turno com o mesmo conteúdo.

**Rationale**: Foi o combinado no refinamento (Q16). Também segue o modelo de `run_stage` (`NoRunnerError`), e não o da fila de cards.

**Alternatives considered**: enfileirar como os cards (`queued` + `on_runner_online`). Rejeitado no refinamento.

## R8. Respostas às perguntas viram texto para o agente

**Decision**:
- `POST …/answers` recebe `{question_message_id, answers: [{index, selected: [labels], other?}]}`.
- A resposta é validada contra o card: todas as perguntas respondidas (FR-013), rótulos existentes e seleção única quando `multiSelect=false`.
- Fica gravada como mensagem `answers`, com payload estruturado e referência ao card. O card passa a "respondido".
- O conteúdo enviado ao agente é renderizado em texto, no formato abaixo. "Outro" usa o texto livre.

```
Respostas:
1. [<header>] <question> → <label 1>, <label 2>
2. [<header>] <question> → Outro: <texto>
```

**Rationale**: O agente lê linguagem natural, e o formato numerado mantém a correspondência com as perguntas. O payload estruturado alimenta o card em modo leitura (FR-015).

**Alternatives considered**: enviar JSON ao agente. Funciona, mas polui o transcript usado no fallback (R3) e não traz vantagem para um LLM.

## R9. Fechamento em dois passos: turno `close` gera rascunho, `confirm` cria a Entrega

**Decision**:
- `POST /ideas/{id}/close` cria um turno `kind=close`. O conteúdo enviado é uma instrução fixa do sistema, sem mensagem do usuário no chat, pedindo o envelope `prd` com o template das instruções do agente.
  - O chat mostra uma mensagem de sistema "Gerando PRD…".
  - Em caso de sucesso, a mensagem vira "PRD gerado" com link para a revisão. O rascunho fica em `draft_title`, `draft_objective` e `draft_prd`.
- `GET /ideas/{id}` devolve o rascunho. A tela `…/discover/:ideaId/review` edita localmente.
- "Voltar ao chat" só navega: o rascunho fica guardado até o próximo `close` sobrescrevê-lo.
- `POST /ideas/{id}/confirm` recebe `{title, objective, prd}` e, numa transação (FR-034):
  1. chama `deliveries.create_delivery`;
  2. grava `content = prd` e `status = draft` na etapa da primeira fase;
  3. define `idea.status = closed`, `delivery_id` e `closed_at`.

  Depois do commit, faz o broadcast de `DELIVERY_UPDATED` e `DISCOVER_UPDATED`.
- `create_delivery` hoje não faz commit nem broadcast, o que permite compô-lo. A gravação do conteúdo usa uma função interna sem broadcast, extraída de `update_stage`.

**Rationale**: Separa a geração, assíncrona e falível, da criação, síncrona e atômica. A revisão sobrevive a recarregar a página, e regerar é só chamar `close` de novo (FR-032).

**Alternatives considered**: criar a Entrega já no `DISCOVER_FINISHED` do turno `close`. Rejeitado porque pula a revisão combinada (Q4/Q19).

## R10. Escopo `discover` em `PipelineScope` e agente padrão semeado

**Decision**:
- **Escopo.** `PipelineScope.DISCOVER = "discover"`, com `target = "discover"` e no máximo **um** passo.
  - `PipelineUpdate` ganha `discover: list[StepConfig] | None`. `GET /pipeline` devolve `discover`.
  - Validação (`services/projects.py`): o agente do passo precisa ter `can_write = false` e `command = null` (o resume depende do CLI padrão). Caso contrário, `422`.
- **Semente.** `services/discover_defaults.py` define `DEFAULT_DISCOVER_AGENT`: nome "Discover", `can_write=false`, o prompt com as instruções de grilling, o contrato do envelope e o template de PRD, e `skills=[]`. `create_project` cria o agente e o passo.
- **Migração de dados `0010`.** Para cada projeto sem passo `discover`:
  - se não existir agente chamado "Discover", cria o padrão;
  - se já existir um agente com esse nome, mas com `can_write` ou `command`, cria "Discover (padrão)";
  - em seguida, vincula o agente ao passo.
- **Interface.** A tela de Pipelines ganha a aba "Discover", com um seletor de agente.
- **Sem agente vinculado.** As operações de discover devolvem `409 discover_agent_missing` (FR-028).

**Rationale**: Reaproveita o catálogo e o editor de pipelines existentes (FR-025 a FR-027). O agente padrão fica editável como qualquer outro.

**Alternatives considered**: um campo `discover_agent_id` no `Project`. É mais simples, mas foge do padrão de pipelines combinado no refinamento (Q11) e não aparece na tela de Pipelines.

## R11. Composição do prompt no runner

**Decision**: `build_discover_prompt(job)` no executor:

- **Primeiro turno, ou fallback.** O prompt contém, nesta ordem:
  - as instruções do agente (`step.prompt`);
  - "Allowed skills" (igual a `build_card_prompt`);
  - o contexto do projeto (nome e branch padrão);
  - o transcript, só no fallback;
  - a mensagem atual, sob o título "Mensagem do usuário".
- **Turnos com `--resume`.** Só a mensagem atual.
- **Turno `close`.** A mensagem é a instrução de fechamento enviada pelo cloud.
- **Comando.** `DISCOVER_AGENT_COMMAND = "claude -p --output-format stream-json --verbose {tool_flags} {session_flags} -- {prompt}"`, com `session_flags` vazio ou `--resume <id>`. As `READ_ONLY_TOOL_FLAGS` são as mesmas de hoje. O modelo segue o mecanismo já usado pelos passos.

**Rationale**: A instrução do agente só precisa entrar uma vez na sessão; o resume a preserva. A composição fica no runner, como em `build_card_prompt` e `build_stage_prompt`.

**Alternatives considered**: `--append-system-prompt` em todo turno. Seria mais robusto contra perda de contexto, mas duplicaria as instruções a cada turno retomado e mudaria o padrão de prompt do projeto. O fallback já cobre a perda.

## R12. Tempo real: um evento de invalidação e um de atividade

**Decision**: Dois eventos novos para o navegador:

- `DISCOVER_UPDATED {idea_id}`: emitido em toda mudança de ideia, mensagem ou turno. O frontend invalida `queryKeys.ideas(projectId)` e `queryKeys.idea(ideaId)`.
- `DISCOVER_LOG {idea_id, turn_id, chunk}`: repasse do `LOG_STREAM` com `idea_id` (FR-024). Fica num estado local da tela, sem cache.

A tela de chat deriva o "Pensando…" de `idea.active_turn` vindo da API, e não de estado local. Assim, reabrir a tela durante um turno mostra a espera (US4-AS5, FR-018).

**Rationale**: Segue o padrão de `useWebSocket` (invalidação por evento). Com volumes de chat pequenos, o refetch é barato.

**Alternatives considered**: eventos granulares (`MESSAGE_CREATED` com payload) com `setQueryData`. São mais eficientes, mas trazem mais contrato e mais pontos de dessincronização.

## R13. Markdown: `react-markdown` + `remark-gfm`

**Decision**: Adicionar `react-markdown@9` e `remark-gfm@4` ao frontend. Um componente `components/common/Markdown.tsx` estilizado com styled-components renderiza mensagens do agente (FR-011) e a pré-visualização do PRD (FR-031). HTML bruto continua desabilitado, como já é o padrão do `react-markdown`.

**Rationale**: O PRD tem tabelas e listas, e um renderer próprio não é razoável. As duas bibliotecas não impõem estilo, o que é compatível com a constituição (IV proíbe Tailwind, não bibliotecas de renderização). O editor do PRD continua um `TextArea`, como o `StageEditor`.

**Alternatives considered**:
- `white-space: pre-wrap` sem renderizar: PRDs ficariam ilegíveis.
- `marked` + `dangerouslySetInnerHTML`: exigiria sanitizar o HTML.

## R14. Interromper = `JOB_CANCEL` do turno

**Decision**:
- `POST /ideas/{id}/turns/{turn_id}/cancel` envia `JOB_CANCEL{job_id}`, com `task_id` ausente (R2), e marca de imediato:
  - o turno como `cancelled`;
  - a mensagem de origem como `interrupted`;
  - `active_turn_id` como `NULL`.
- O `DISCOVER_FINISHED` que chegar depois, para um turno já encerrado, é ignorado (mesma regra de "job obsoleto" dos cards).
- O `session_id` não muda. O próximo turno retoma a sessão; se o CLI tiver gravado parte do turno interrompido, a conversa continua coerente.

**Rationale**: Atende FR-017. Liberar o envio na hora não depende da latência do runner.

**Alternatives considered**: esperar o `DISCOVER_FINISHED{status: cancelled}` para liberar. O envio ficaria travado se o runner caísse no meio do cancelamento.

## R15. MCP espelha as operações de discover

**Decision**: Novas tools em `mcp-server/agentic_mcp/tools/discover.py`:

- `list_ideas`, `get_idea` (com mensagens);
- `create_idea`, `send_idea_message`, `answer_idea_questions`;
- `close_idea`, `confirm_idea`, `discard_idea` (`confirm=true`, como as demais operações destrutivas);
- `cancel_idea_turn`.

O executor do runner nega as tools `mcp__agentic-dev__*idea*` nos turnos de discover, para evitar que o agente converse consigo mesmo.

**Rationale**: É a convenção do projeto (features 010, 014 e 016). Também permite um discover inteiro por um cliente MCP.

**Alternatives considered**: só leitura no MCP. Quebra a convenção sem motivo.

## R16. Governança: ADR-0012

**Decision**: `specs/019-product-discover-flow/adr-0012-discover-sessions.md` registra:

- o protocolo v4 (`DISCOVER_DISPATCH` / `DISCOVER_FINISHED`, `JOB_CANCEL.task_id` opcional, `LOG_STREAM.idea_id`);
- as tabelas novas;
- o escopo `discover`;
- a worktree fora do lock;
- o uso de `--resume`.

**Rationale**: A Governança da constituição exige ADR para mudanças no protocolo do runner e no schema.

## R17. Testes

**Decision**:

- **Backend (pytest).**
  - `test_discover_envelope.py`: parsing e validação, fallback para texto, `prd` só em `close`.
  - `test_discover_api.py`: criação, mensagens, perguntas pendentes, `409`, respostas, cancelamento, fechar/confirmar com atomicidade, descartar, ideia fechada só leitura.
  - `test_discover_orchestration.py`: dispatch, `DISCOVER_FINISHED` (sucesso, falha, `session_reset`, obsoleto), `on_runner_lost`.
  - `test_websocket_protocol.py`: v4, recusa da v3, união discriminada.
  - `test_migration_0010_data.py`: semente para projetos existentes e conflito de nome.
  - Pipelines: validação do escopo `discover`.
- **Runner (pytest).**
  - `test_agent_output.py`: `session_id` do init.
  - `test_executor.py`: `DISCOVER_DISPATCH` com e sem resume, fallback, sem `_repo_lock`, cancelamento.
  - `test_discover_worktree.py`: criação, atualização pulada com turno ativo, falha de fetch tolerada. Usa repositório git temporário.
- **Frontend (Vitest).**
  - `QuestionCard`: seleção única e múltipla, "Outro", envio desabilitado.
  - `IdeaChatPage`: espera, bloqueio por perguntas e por runner offline, interromper, somente leitura.
  - `PrdReview`, `DiscoverPage`, `useWebSocket` (invalidações).
- **MCP.** Contrato e integração das tools novas.
