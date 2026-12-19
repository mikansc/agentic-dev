# Contract: API REST e protocolo do runner — passos da cadeia do card

**Feature**: 016-agent-run-retry-stop

Todas as rotas usam a autenticação atual (sessão ou token pessoal). Tokens `read` são barrados nos `POST` pelo middleware existente (FR-016). Erros seguem o envelope atual: `{"detail": "<mensagem>", "code": "<código>"}`.

---

## `GET /api/v1/cards/{card_id}/chain`

Visão da cadeia da coluna atual do card com status e ações permitidas por passo ([data-model.md](../data-model.md#visão-da-cadeia-do-card-cardchainread)).

**200**

```json
{
  "card_id": "…",
  "column": "doing",
  "card_status": "failed",
  "current_job_id": null,
  "resume_step_index": null,
  "isolated_step_index": null,
  "steps": [
    {
      "step_index": 0, "agent_id": "a1", "agent": {"name": "Planner", "model": null, "skills": [], "can_write": false},
      "agent_version": 3, "chain_previous": false,
      "latest_run": {"id": "…", "job_id": "j1", "status": "success", "…": "…"},
      "status": "success", "can_restart": true, "can_stop": false,
      "can_run": false, "restart_blocked_reason": null, "run_blocked_reason": "step_not_runnable"
    },
    {
      "step_index": 1, "agent_id": "a2", "agent": {"name": "Coder", "…": "…"},
      "agent_version": 5, "chain_previous": true,
      "latest_run": {"id": "…", "job_id": "j1", "status": "failed", "…": "…"},
      "status": "failed", "can_restart": true, "can_stop": false,
      "can_run": false, "restart_blocked_reason": null, "run_blocked_reason": "step_not_runnable"
    },
    {
      "step_index": 2, "agent_id": "a3", "agent": {"name": "Reviewer", "…": "…"},
      "agent_version": 1, "chain_previous": true,
      "latest_run": {"id": "…", "job_id": "j1", "status": "skipped", "…": "…"},
      "status": "skipped", "can_restart": false, "can_stop": false,
      "can_run": true, "restart_blocked_reason": "previous_step_not_done", "run_blocked_reason": null
    }
  ]
}
```

Coluna sem agentes → `steps: []`. Card arquivado (não Épico) → todos os passos com `can_restart = false`,
`can_stop = false`, `can_run = false` e `run_blocked_reason = "card_not_restartable"`. Card arquivado do tipo Épico
segue a precedência abaixo: `can_restart = false`, `can_stop = false`, `can_run = false` e
`restart_blocked_reason = run_blocked_reason = "epic_card_agent_forbidden"`.

`isolated_step_index` indica o passo do Play pendente/em execução, ou `null` quando não há.

`can_restart`/`restart_blocked_reason` seguem as regras de reinício da feature 016. `can_run`/`run_blocked_reason`
expressam a elegibilidade de executar apenas o passo (Play), pela mesma regra usada na validação do `POST .../run`:
o bloqueio do card vem antes do bloqueio do passo; a precedência do card é Épico
(`epic_card_agent_forbidden`) → arquivado (`card_not_restartable`) → status ativo `running`, `queued`,
`waiting_slot` ou `waiting_clone` (`card_busy`). Passos `not_run`, `skipped` ou `cancelled` podem rodar
(`can_run = true`, independentemente dos passos anteriores); `success`, `failed`, `running` ou `pending` retornam
`step_not_runnable`.

**404** `not_found`: card inexistente.

---

## `POST /api/v1/cards/{card_id}/steps/{step_index}/run`

Executa apenas o passo `step_index` (Play), com a configuração atual do agente, independentemente da flag
`agentic_execution`.

**Body**

```json
{"agent_id": "<uuid do agente esperado na posição>"}
```

**Efeito**

1. Valida (na ordem): card ativo (`ensure_card_active`: Épico não arquivado); bloqueio do card (`run_blocker`, Épico → arquivado → status ativo); passo existe e o agente é o esperado → senão `chain_changed`; bloqueio do passo (`step_not_runnable` quando o run mais recente válido está `success`, `failed`, `running` ou `pending`).
2. A transição para `queued` usa compare-and-set contra status ativos; perdeu a corrida → `card_busy`. Persiste `isolated_step_index = step_index` e `isolated_agent_id = agent_id`, zera `resume_step_index`, `queued_at`, `auto_resume_attempts`, `auto_resume_window_started_at` e `auto_resume_pending`.
3. Com runner/slot/clone: `JOB_DISPATCH` com um único `StepSpec` no `step_index` original, `previous_output` só quando há run anterior com sucesso e `chain_previous`, handoff de entrada anexado/exigido só no passo 0, `produce_handoff` só no último passo da coluna, `actions` com as ações idempotentes da coluna (`ensure_pull_request`) e nunca `merge_pull_request`. Runs são gravados com `isolated = true`, o `produce_handoff` decidido no despacho persistido no run e sem `retry_of_run_id`. Sem runner/slot/clone: `queued`, `waiting_slot` ou `waiting_clone`, preservando a marca; a revalidação no despacho compara passo e agente e falha com `chain_changed` se mudou.
4. No fim do job isolado: sucesso → `ready_for_review` na coluna atual, sem `move_card` nem `archive_card`, mesmo com `agentic_execution` e `auto_advance` ligados; handoff só é produzido quando o passo executado era o último no despacho (`produce_handoff` persistido no run), mesmo que a cadeia seja editada durante o job; falha e cancelamento mantêm o comportamento atual. A marca isolada é limpa em todo estado terminal e nas ações que redefinem a execução.

**200** `TaskCardRead` (com `status` `running`, `queued`, `waiting_slot`, `waiting_clone` ou `failed`). Falhas síncronas do despacho — handoff de entrada ausente no passo 0, harness ausente ou perfil de modelo indecifrável — retornam `200` com o card em `failed`, `last_error` preenchido e a marca isolada limpa.

**404** `not_found` · **409** `epic_archived` | `epic_card_agent_forbidden` | `card_not_restartable` | `card_busy` | `chain_changed` | `step_not_runnable` · **422** body inválido.

---

## `POST /api/v1/cards/{card_id}/steps/{step_index}/restart`

Reinicia a cadeia a partir do passo `step_index`, com a configuração atual dos agentes.

**Body**

```json
{"agent_id": "<uuid do agente esperado na posição>"}
```

**Efeito**

1. Valida (na ordem): card ativo (`ensure_card_active`: Épico não arquivado), card não arquivado e não `idle` → senão `card_not_restartable`; card não `running` → senão `card_busy`; passo existe e o agente é o esperado → senão `chain_changed`; passos anteriores com sucesso → senão `previous_step_not_done`.
2. Com runner online: novo `job_id`, `AgentRun` `pending` para os passos `N..fim`, card `running`, envia `JOB_DISPATCH` com `steps[N..]` e `previous_output`. Broadcast `CARD_UPDATED` + `AGENT_RUN_UPDATED` (já existentes).
3. Sem runner: card `queued`, `resume_step_index = N`. Broadcast `CARD_UPDATED`.
4. A transição de status usa compare-and-set; perdeu a corrida → `card_busy`.

**200** `TaskCardRead` (com `status` `running` ou `queued`).

**404** `not_found` · **409** `epic_archived` | `epic_card_agent_forbidden` | `card_not_restartable` | `card_busy` | `chain_changed` | `previous_step_not_done` · **422** body inválido.

---

## `POST /api/v1/cards/{card_id}/steps/{step_index}/stop`

Interrompe o agente em execução no passo e o restante da cadeia.

**Body**: `{"agent_id": "<uuid>"}`

**Efeito**: valida `chain_changed` e `can_stop` (senão `agent_not_running`); depois executa o mesmo caminho de `cancel_card`: `JOB_CANCEL`, run do passo → `cancelled`, passos seguintes → `skipped`, card → `cancelled`, `current_job_id = null`, `resume_step_index = null`.

**200** `TaskCardRead` (`status = cancelled`).

**404** `not_found` · **409** `agent_not_running` | `chain_changed` | `epic_archived`.

---

## Rotas existentes (FR-015)

- `POST /cards/{id}/retry`: inalterada no contrato; passa a zerar `resume_step_index` (cadeia inteira) e a execução isolada pendente.
- `POST /cards/{id}/cancel`: inalterada; zera `resume_step_index` e a execução isolada pendente.
- `POST /cards/{id}/move`: inalterada; zera `resume_step_index` e a execução isolada pendente.
- `GET /cards/{id}/runs`: inalterada; os jobs de reinício aparecem como jobs novos, só com os passos `N..fim`; `AgentRunRead` ganha `isolated: bool`.
- `TaskCardRead` ganha `resume_step_index: int | null`; `CardChainRead` ganha `isolated_step_index: int | null`.

---

## Protocolo do runner (v3)

### `RUNNER_REGISTER`

`protocol_version` mínimo passa a **3**. Abaixo disso: `ERROR` "Runner outdated: upgrade agentic-runner (protocol 3 required)" e close `4426`.

### `JOB_DISPATCH`

```json
{
  "type": "JOB_DISPATCH",
  "task_id": "…", "job_id": "…", "delivery_id": null, "column": "doing",
  "branch_name": "feature/…", "base_branch": "main", "title": "…", "description": "…",
  "actions": [],
  "steps": [
    {"step_index": 1, "agent_id": "a2", "version": 6, "name": "Coder", "prompt": "…", "chain_previous": true, "…": "…"},
    {"step_index": 2, "agent_id": "a3", "version": 1, "name": "Reviewer", "prompt": "…", "chain_previous": true, "…": "…"}
  ],
  "previous_output": "<saída do run com sucesso do passo 0>"
}
```

Comportamento exigido do runner:

- Começa a cadeia com `answer = previous_output` (default `null`); o resto de `_run_steps` é igual (truncamento `MAX_CHAIN_CHARS`, `chain_previous`, um passo só começa se o anterior teve sucesso).
- `AGENT_RUN_STARTED` / `AGENT_RUN_FINISHED` usam o `step_index` recebido (não renumera).
- Checkout da branch e `actions` da coluna rodam como no despacho normal (FR-008).
- `summary` do `JOB_FINISHED` conta os passos enviados.

### Testes de contrato (pytest)

- `JobDispatch` serializa `previous_output` (presente e `null`) e aceita `steps` começando em `step_index > 0`.
- Registro com `protocol_version = 2` é recusado com 4426; `3` é aceito.
- `AGENT_RUN_*` com `step_index` do reinício casam com os runs `pending` do novo job.
