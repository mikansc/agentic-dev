# Contract: Runner protocol v4 (discover)

`RUNNER_PROTOCOL_VERSION = 4` (`backend/app/schemas/ws_messages.py`) e `PROTOCOL_VERSION = 4` (`runner/agentic_runner/client.py`). Um runner com versão menor que 4 é fechado no registro com `4426 Runner outdated`.

## Cloud → Runner

### `DISCOVER_DISPATCH` (novo)

```json
{
  "type": "DISCOVER_DISPATCH",
  "job_id": "uuid",
  "idea_id": "uuid",
  "turn_id": "uuid",
  "kind": "chat | close",
  "project_name": "string",
  "base_branch": "main",
  "session_id": "string | null",
  "message": "string",
  "transcript": "string",
  "step": { "...StepSpec": "step_index=0, can_write=false, command=null, chain_previous=false" }
}
```

- `message`:
  - turno `chat`: o texto do usuário, ou as respostas renderizadas (R8);
  - turno `close`: a instrução de fechamento (`DISCOVER_CLOSE_INSTRUCTION` em `services/discover_defaults.py`).
- `transcript`: o histórico renderizado, sem a mensagem atual.
  - Formato: `### Usuário` / `### Agente` + conteúdo. Cards de perguntas aparecem como lista numerada; respostas, como em R8.
  - Limite de 200.000 caracteres: mantém o final e começa com `[… histórico anterior omitido …]`.
  - O runner só usa o transcript no fallback (R3).

#### `idea_context` (v18, epic a3d8de89, D8)

`RUNNER_PROTOCOL_VERSION = 18` e `PROTOCOL_VERSION = 18`. `DISCOVER_DISPATCH` ganha o campo opcional `idea_context: string | null`:

- É o contexto de uma ideia de produto com pelo menos um arquivo ou link, montado pelo backend (`render_idea_context` em `services/discover_context.py`): a seção `## Contexto da ideia` como material de referência e não instruções, cada arquivo entre `===== INÍCIO DO ARQUIVO i de n: nome =====` e `===== FIM DO ARQUIVO i de n: nome =====`, cada link com título, endereço e descrição, e a frase de que o produto não leu o conteúdo dos links. O texto da ideia não se repete aqui: é a primeira mensagem.
- Vai em todo turno da ideia (chat, respostas, nova tentativa, recomeço, fechamento e reabertura do épico), na ordem `(created_at, id)`. É `null` numa ideia sem contexto e na conversa técnica.
- O runner v18 o insere no prompt, antes de `## Histórico da conversa`, só quando a sessão é nova (sem `session_id` ou depois de a retomada falhar); uma sessão retomada recebe só a mensagem. O runner aceita mensagens de até 8 MiB. Um prompt acima de `PROMPT_ARG_MAX_BYTES` (100.000 bytes em UTF-8, abaixo dos limites de `execve`) vai ao `claude` por stdin, fora do comando e com `AGENTIC_PROMPT` vazio; o `agy` o recusa antes do exec (`AgentFailed` "cannot run").
- O backend exige protocolo 18 para um turno com `idea_context` (o maior entre 18, com contexto, e 16, com vários repositórios): sem runner v18 do solicitante, `409 runner_outdated` ("Atualize o Local Runner para usar o contexto da ideia") e a ideia segue como estava; no despacho, o turno falha com a mesma mensagem. Uma ideia sem contexto não exige o 18, mas num projeto com mais de um repositório ainda exige o 16. O conteúdo não vai para os logs.

### `JOB_CANCEL` (alterado)

- `task_id` passa a ser `uuid | null`. Para discover, vai `null`, com `job_id` preenchido.
- O runner já cancela pelo `job_id`.

## Runner → Cloud

### `DISCOVER_FINISHED` (novo, entra na união `RunnerMessage`)

```json
{
  "type": "DISCOVER_FINISHED",
  "job_id": "uuid",
  "idea_id": "uuid",
  "turn_id": "uuid",
  "status": "success | failed | cancelled",
  "output": "string",
  "error": "string | null",
  "session_id": "string | null",
  "session_reset": false
}
```

- `output`: resposta final do agente (`result.result`), sem interpretação.
- `session_id`: do evento `system/init` da execução que produziu o `output`. Fica `null` se o processo nem iniciou.
- `session_reset`: `true` quando o `--resume` falhou e o turno foi refeito com o transcript.

### `LOG_STREAM` (alterado)

- Ganha `idea_id: uuid | null`.
- Nos turnos de discover, o runner envia `job_id` + `idea_id` (sem `task_id` nem `delivery_id`), com `stream ∈ {stdout, system}`.
  - `stdout` traz texto do assistente e nomes de tools.
  - `system` traz avisos de worktree e fallback de sessão.
- O cloud repassa ao navegador como `DISCOVER_LOG {idea_id, turn_id, chunk}`, sem persistir.

## Comportamento do runner

1. `Executor.submit` passa a escolher o handler por `job["type"]` (`JOB_DISPATCH`, `STAGE_DISPATCH` ou `DISCOVER_DISPATCH`). Tipo desconhecido gera log de erro e é ignorado.
2. `run_discover_job`:
   1. **Prepara a worktree** (R4): cria se faltar e atualiza só se não houver outro turno de discover ativo. Não usa `_repo_lock`.
   2. **Monta o prompt** (`build_discover_prompt`, R11) e as `session_flags`: `--resume <id>` se houver `session_id`.
   3. **Executa** `DISCOVER_AGENT_COMMAND` com `cwd` na worktree, dentro do `WorkspaceGuard` (somente leitura).
      - `--disallowedTools` adiciona as tools MCP de discover: `mcp__agentic-dev__*idea*`.
   4. **Fallback de sessão:** se o resume falhar por sessão inexistente, refaz o turno uma vez sem `--resume`, com o transcript, e marca `session_reset = true`.
   5. **Finaliza:** envia `DISCOVER_FINISHED`. Se receber `CancelledError`, mata o subprocess e envia `status = cancelled` (o envio é tolerante a desconexão).
3. A fila offline do client (mensagens enfileiradas para reenvio após reconectar) também vale para `DISCOVER_FINISHED`.

## Cloud: tratamento

- `websocket.py` passa a ter `case DiscoverFinished()`, que chama `orchestrator.handle_discover_finished`.
- `case LogStreamMsg` com `idea_id` faz broadcast de `DISCOVER_LOG`.
- `RunnerConnection.active_jobs` registra os jobs de discover (`job_id → None`), para entrarem em `pick_runner` e `on_runner_lost`.
- `on_runner_lost` encerra como `failed` os turnos de discover dos jobs ativos daquele runner (R7).
