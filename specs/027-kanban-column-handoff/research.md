# Research: Handoff entre colunas do Kanban

As decisões de produto vêm da sessão de descoberta e estão na [spec.md](spec.md). Este documento registra as decisões técnicas tomadas a partir do código atual.

## R1 — Bloco de handoff e esquema do conteúdo

**Decision**: o último agente de uma coluna produtora termina a resposta com `<handoff>{…}</handoff>`. O conteúdo é um objeto JSON com quatro chaves obrigatórias:

- `summary`: string não vazia depois de `strip()`;
- `decisions`, `pending` e `risks`: listas de strings.

Se houver vários blocos, vale o último (`re.findall(r"<handoff>(.*?)</handoff>", output, re.S)[-1]`). Chaves extras são descartadas. Itens de lista que não são string, ou strings vazias, invalidam o bloco.

**Rationale**: a tag delimita o bloco mesmo quando o agente escreve texto antes. O JSON é validável sem dependência nova, porque o runner não usa Pydantic (só `typer`, `websockets` e `rich`).

**Alternatives considered**: YAML, porque é frágil e exige um parser novo no runner; XML puro, porque é verboso para listas; extrair a resposta inteira, porque não daria para validar a estrutura.

## R2 — Onde mora a validação

**Decision**: há duas implementações do mesmo esquema.

- **Runner**: `runner/agentic_runner/handoff.py`, com `extract_handoff(output) -> dict` em stdlib. Ele levanta `HandoffError` com o motivo: bloco ausente, JSON inválido ou campo `X` ausente ou inválido.
- **Backend**: `backend/app/schemas/handoff.py`, com `HandoffContent` em Pydantic v2 (`extra="ignore"`, `summary: str` com `min_length=1` depois do strip e listas de `str` não vazias). É usado ao receber do runner, nas edições humanas e na API.

Testes de contrato com o mesmo conjunto de exemplos, válidos e inválidos, rodam nos dois lados (`tests/fixtures/handoff_cases.json`, copiado).

**Rationale**: o runner precisa falhar o passo na hora, para que o restart e o retry funcionem como em qualquer falha (decisão Q11). O backend não confia no runner, porque a constituição separa o plano de controle da execução.

**Alternatives considered**: um pacote compartilhado, que daria uma dependência cruzada nova entre runner e backend para ~40 linhas; só o backend, em que o run apareceria "success" e o card "failed".

## R3 — Instrução de produção e falha do passo

**Decision**: o `JOB_DISPATCH` leva `produce_handoff: bool`. Em `run_card_job`, o runner identifica o último passo como `job["steps"][-1]`; um restart sempre roda de N até o fim, então o último é sempre o mesmo.

- **Prompt**: `build_card_prompt` recebe `produce_handoff` e, só no último passo, acrescenta a seção fixa `## Handoff` (em inglês, como os outros prompts do runner). A seção explica o formato, traz um exemplo e diz que a resposta deve terminar com o bloco.
- **Validação**: em `_run_step`, depois do sucesso do agente e da checagem de `permission_denials`, se o passo é o último e `produce_handoff` é verdadeiro, chama `extract_handoff(parser.output)`. Um `HandoffError` vira `AgentFailed(f"Invalid handoff: {reason}", parser)`. Assim o `output` e o `usage` continuam reportados, e o run fica `failed`.

**Rationale**: reaproveita o caminho de erro existente, sem status novo.

## R4 — Transporte e gravação do handoff produzido

**Decision**:

1. `AGENT_RUN_FINISHED` ganha `handoff: object | null`, preenchido só no último passo com sucesso de uma coluna produtora.
2. O backend revalida com `HandoffContent`. Se a revalidação falhar, o run é marcado `failed` com o erro, e o `JOB_FINISHED` seguinte, mesmo `success`, deixa o card `failed` (regra em R6).
3. Se for válido, grava em `agent_runs.produced_handoff` (JSON).
4. Ao processar `JOB_FINISHED` com `status == "success"`, `handle_job_finished` procura o run do job com `produced_handoff` não nulo e cria a versão em `card_handoffs` (origem `agent`, `agent_run_id`). Isso acontece **antes** do auto-avanço, para que o `move_card` seguinte já encontre o handoff.

**Rationale**: só uma cadeia inteira com sucesso gera versão (FR-008/FR-009). Gravar já no `AGENT_RUN_FINISHED` criaria versões para jobs que falham depois do último agente (por exemplo, em `git.head_commit`) ou que são cancelados entre as duas mensagens.

**Alternatives considered**: o backend extrair de novo do `AgentRun.output`, que duplicaria o parser e deixaria o contrato implícito; enviar o handoff no `JOB_FINISHED`, que o desvincularia do run que o produziu.

## R5 — Qual handoff a coluna consome

**Decision**: `card_handoffs` é filtrado por `card_id = card.id`, `board_id = card.board_id` e `column_key <> card.column`, ordenado por `created_at DESC, version DESC`, `LIMIT 1`. "Última coluna que produziu" é a da versão gravada mais recentemente, de agente ou humana. Editar o handoff de uma coluna mais antiga torna-o o mais recente; o efeito é intencional, porque editar significa "é isto que a próxima coluna deve ver", e fica documentado no quickstart.

**Rationale**: é uma consulta só, com índice `(card_id, created_at)`. Cobre cards que pulam colunas e cards que voltam (US1, cenários 4 e 5).

**Note**: hoje um card não muda de quadro (não existe esse fluxo nos serviços). O filtro por `board_id` existe por segurança e para o edge case da spec.

## R6 — Ponto de checagem do consumo

**Decision**: a checagem fica em `Orchestrator._dispatch_card_job`, antes de `pick_runner`. Se a coluna tem `handoff_consumes` e R5 não acha nada:

- `card.status = FAILED`;
- `last_error = "Handoff indisponível: nenhuma coluna produziu handoff para este card."`;
- nenhum `AgentRun` é criado;
- commit e broadcast.

Esse é o único ponto de envio de jobs de card. Ele cobre move, retry, restart, a drenagem da fila (`on_runner_online`) e a recuperação depois de reiniciar o servidor, e sempre lê a versão **no momento do envio** (FR-014). Com a 025, a fila `waiting_slot` também passa por ele.

Em `handle_job_finished`, se o job terminou `success` mas a coluna produz e nenhum run trouxe `produced_handoff` válido (R4, item 2), o card fica `FAILED` com `last_error = "Handoff inválido: …"`.

**Alternatives considered**: checar em `move_card`, que não cobriria retry e restart; recusar o move, rejeitado na descoberta (Q25).

## R7 — Renderização no prompt do consumidor

**Decision**: o `JOB_DISPATCH` leva `handoff: {column_key, column_name, version, content}`. O runner renderiza a seção só no passo com `step_index == 0`, depois de "Allowed skills" e antes de "Output of the previous agent":

```
## Handoff da coluna <column_name>
### Resumo …  ### Decisões …  ### Pendências …  ### Riscos …
```

Listas vazias aparecem como "(nenhum)". O texto renderizado passa por `truncate_section(text, MAX_CHAIN_CHARS, warnings, code="handoff_truncated")`, uma generalização de `chained_input`. Num restart a partir de N > 0, o passo 0 não roda, então a seção não aparece. O handoff já chegou ao passo N pelo encadeamento ou pelo trabalho no repositório. Isso confirma a decisão Q8, em que só o primeiro agente recebe.

O nome da coluna de origem é o atual. `find_column` também encontra colunas removidas, que guardam o último nome (feature 026, R10).

## R8 — Registro do consumo no run

**Decision**: `agent_runs.consumed_handoff_id` (UUID sem FK, para evitar o ciclo com `card_handoffs.agent_run_id`) é preenchido no run do passo 0 ao criar os runs pendentes em `_dispatch_card_job`. A UI de runs mostra "consumiu handoff de <coluna> v<N>".

**Alternatives considered**: guardar `(column_key, version)` desnormalizado, rejeitado porque a FK já resolve os dois.

## R9 — Versionamento e concorrência

**Decision**: `version = coalesce(max(version), 0) + 1` por `(card_id, column_key)`, calculado com `SELECT … FOR UPDATE` na linha de `task_cards` do card (no SQLite dos testes, o lock é ignorado e a unique constraint protege). A tabela tem `UniqueConstraint(card_id, column_key, version)`. Num `IntegrityError` causado por gravação concorrente, o serviço tenta mais uma vez. As versões são imutáveis: não há UPDATE nem DELETE pela API.

## R10 — Edição humana

**Decision**:

- `POST /cards/{id}/handoffs` com `{column_key, content}` cria uma versão com `origin = human` e `edited_by = user.id`.
- O pedido é recusado com 409 se `card.status == RUNNING`, ou `card.current_job_id` não é nulo. `QUEUED` e `waiting_slot` são permitidos, porque corrigir antes do envio é justamente o uso esperado.
- É recusado com 422 se `column_key` não é uma coluna **ativa** do quadro do card com `handoff_produces = true`, tanto na criação quanto em novas versões. Versões de colunas removidas ou que deixaram de produzir continuam legíveis, mas não recebem versão nova.

Permissão: a mesma de editar e mover cards. Os endpoints novos usam a mesma dependência de acesso de `PATCH /cards/{card_id}` em `api/v1/cards.py`, sem permissão nova.

## R11 — Validação da configuração das colunas

**Decision**:

- `BoardColumnWrite` e `BoardColumnRead` ganham `handoff_produces` e `handoff_consumes` (default `False`).
- Em `boards._column_errors`, um erro por coluna:
  - `role == INITIAL` com algum flag ligado;
  - `handoff_produces` em coluna sem passos no pipeline. Uma coluna nova ainda não tem passos, então é preciso salvar as colunas, configurar os agentes e só depois ligar "produz".
- Em `update_board_pipeline`, recusar deixar vazia uma coluna com `handoff_produces`.
- A UI desabilita o toggle e explica cada caso.

**Rationale**: colunas e pipeline são salvos por endpoints diferentes (`replace_columns` e `update_board_pipeline`), então a regra "produzir exige agentes" precisa valer nos dois (US2, cenário 7).

## R12 — Agente PR writer

**Decision**: não existe hoje um catálogo global de agentes; eles são por projeto, com `uq(project_id, name)`. Por isso entra um *preset* no backend (`app/services/agent_presets.py`): `PR_WRITER = {name: "PR writer", prompt, can_write: True, skills: []}`.

- **Endpoint**: `POST /projects/{id}/agents/presets/pr-writer` devolve o agente do projeto com esse nome, se já existir, ou o cria.
- **Por que `can_write`**: a escrita é necessária porque agentes somente leitura não têm `Bash` liberado (`READ_ONLY_TOOL_FLAGS`), e `gh pr edit` precisa dele. O prompt manda não alterar arquivos e só rodar `gh pr edit <branch> --body-file -` a partir da seção de handoff.
- **UI**: ao ligar "consome" na coluna com a action `ensure_pull_request` (chave `review`), se o passo 0 não for o PR writer, o editor de colunas oferece "Adicionar PR writer como primeiro agente". Aceitar chama o preset e salva o pipeline com o PR writer na posição 0, mantendo `chain_previous = false` no novo primeiro passo, como exige o validador `first_step_unchained`.

**Alternatives considered**: semear o agente em todo projeto, que poluiria projetos que não usam handoff (Q21); um agente global, que exigiria um conceito novo de catálogo.

## R13 — Protocolo v5

**Decision**: `RUNNER_PROTOCOL_VERSION = 5` no backend e `PROTOCOL_VERSION = 5` no runner, aplicado sobre o v4 atual.

| Direção | Mensagem | Mudança |
|---|---|---|
| Nuvem → runner | `JOB_DISPATCH` | `produce_handoff: bool = False` e `handoff: DispatchHandoff \| None = None` |
| Runner → nuvem | `AGENT_RUN_FINISHED` | `handoff: dict \| None = None` |

Runners com versão menor que 5 são recusados no registro, pela regra existente em `websocket.py`. Isso é necessário porque um runner v4 ignoraria a produção, e todas as colunas produtoras falhariam por falta de handoff.

**Ordering**: decidido em 2026-10-30 que a 027 entra antes da 025 (que não estava implementada). A 027 sobe v4 → v5, e a 025 passa a v6. O número final é sempre "versão atual + 1", registrado no ADR-0017.

## R14 — Migração

**Decision**: um arquivo novo, `backend/alembic/versions/0014_card_handoffs.py`:

- **Colunas novas em tabelas existentes**: `board_columns.handoff_produces` e `board_columns.handoff_consumes` (`BOOLEAN NOT NULL server_default false`), e, em `agent_runs`, `produced_handoff` (JSON NULL) e `consumed_handoff_id` (FK NULL).
- **Tabela nova**: `card_handoffs`.

**Risk**: o plano da 025 cita `0013_runner_worktrees.py`, mas a 0013 já foi usada pela 026 e a 0014 é desta feature. A 025 precisa ser renumerada para 0014 com `down_revision = "0014"`. A tarefa de migração da 027 confere o `head` real antes de criar o arquivo.

## R15 — Tempo real e UI

**Decision**:

- **Evento**: novo evento WS `CARD_HANDOFF` `{card_id, column_key, version}`, transmitido ao criar qualquer versão. A aba Handoff refaz o `GET` ao recebê-lo (padrão de `BOARDS_UPDATED`).
- **Aba**: a aba "Handoff" entra em `LogViewer.tsx` ao lado de "Respostas" e "Logs", num componente novo, `components/runs/CardHandoff.tsx`.
  - Seletor de coluna, com a mais recente por padrão.
  - Visão formatada, ou JSON (`<pre>`).
  - Lista de versões.
  - Botão Editar, que abre um formulário com textarea para o resumo e listas editáveis. Fica desabilitado quando `canEdit(card)` é falso ou o card está `running`.
  - "Criar handoff", quando não há versão para nenhuma coluna produtora.

Styled Components apenas (constituição IV).

## R16 — MCP

**Decision**: duas tools novas em `mcp-server/agentic_mcp/tools/kanban.py`, seguindo `resolve_card` (aceita chave legível, como `SPEC-7`, e `project_id`):

- `get_card_handoff(card_id, project_id?, column_key?, version?)`: sem `column_key`, devolve a mais recente de cada coluna; com `column_key`, a mais recente dela; com `version`, aquela versão.
- `update_card_handoff(card_id, column_key, summary, decisions, pending, risks, project_id?)`: chama o `POST`; os erros 409 e 422 viram `conflito` e `validacao`.

Os flags das colunas continuam sendo configurados pela UI ou pelo `PUT /boards/{id}/columns`. Não entra tool nova de configuração (fora do escopo decidido).
