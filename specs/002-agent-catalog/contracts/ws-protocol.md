# WebSocket Contract: Protocolo v2 (Runner ↔ Cloud ↔ Browser)

Muda em relação a `backend/app/schemas/ws_messages.py`. As mensagens que não aparecem aqui ficam iguais.

## Runner → Cloud

### `RUNNER_REGISTER` (alterado)

```json
{"type": "RUNNER_REGISTER", "token": "…", "runner_name": "mac-mini", "system_info": {}, "protocol_version": 2}
```

Quando `protocol_version` está ausente, vale 1. Com versão `< 2`, o cloud responde `{"type": "ERROR", "detail": "Runner outdated: upgrade agentic-runner (protocol 2 required)"}` e fecha com o código 4426.

### `AGENT_RUN_STARTED` (novo)

```json
{"type": "AGENT_RUN_STARTED", "job_id": "…", "step_index": 0, "started_at": "2026-10-23T12:00:00Z"}
```

### `AGENT_RUN_FINISHED` (novo)

```json
{
  "type": "AGENT_RUN_FINISHED", "job_id": "…", "step_index": 0,
  "status": "success" | "failed" | "cancelled",
  "output": "resposta final do agente",
  "skills_called": ["review"],
  "warnings": [{"code": "write_attempt", "detail": "Reverted: notes.md"}],
  "chained_input": "…" ,
  "error": null,
  "finished_at": "2026-10-23T12:01:10Z"
}
```

O runner envia esta mensagem antes de começar o próximo passo. Em caso de falha, o runner não envia `AGENT_RUN_STARTED` para os passos seguintes, e o cloud marca esses passos como `skipped` ao receber `JOB_FINISHED` ou `STAGE_FINISHED`.

### `JOB_FINISHED` / `STAGE_FINISHED`

Sem mudança de campos. Em `STAGE_FINISHED.output`, `output` é a resposta final (R3) do último passo, e não mais o stdout bruto.

## Cloud → Runner

### `JOB_DISPATCH` / `STAGE_DISPATCH` (alterado)

`agents: AgentSpec[]` dá lugar a `steps: StepSpec[]`:

```json
{
  "steps": [
    {
      "step_index": 0,
      "agent_id": "…", "version": 3,
      "name": "Code Reviewer", "model": "claude-sonnet-5-5",
      "prompt": "…", "skills": ["review"], "command": null,
      "can_write": false,
      "chain_previous": false
    }
  ]
}
```

Comportamento obrigatório do runner para cada passo:

1. Se `chain_previous`, inclui a resposta final do passo anterior, truncada em 100 000 caracteres, com o warning `chain_input_truncated` quando truncar.
2. Se `can_write = false`, tira o snapshot do `WorkspaceGuard`. Sem repositório git, falha o passo com `error="Read-only agent requires a git repository"`.
3. Executa o agente. No comando padrão, adiciona `--disallowedTools "Edit,Write,NotebookEdit"` quando `can_write = false`.
4. Se `can_write = false`, restaura o snapshot e adiciona `write_attempt` caso algo tenha mudado.
5. Emite `AGENT_RUN_FINISHED`.

## Cloud → Browser

### `AGENT_RUN_UPDATED` (novo)

```json
{"type": "AGENT_RUN_UPDATED", "run": { /* AgentRunRead, ver rest-api.md */ }}
```

O cloud transmite este evento quando cria as linhas `pending` no dispatch e a cada `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED`. O frontend invalida ou atualiza as queries `cardRuns(card_id)` e `stageRuns(delivery_id, phase)`.

### `AGENTS_CHANGED` (novo)

```json
{"type": "AGENTS_CHANGED", "project_id": "…"}
```

O cloud transmite este evento após criar, editar ou excluir um agente, para outras abas recarregarem o catálogo e o pipeline.
