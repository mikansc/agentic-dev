# Contrato — Protocolo runner ↔ cloud v6

> **Substituído em parte pela v8** (épico 07dacfbb): `RUNNER_REGISTERED` e `RUNNER_CONFIG` não têm mais `project_id`, o `max_parallel` é da máquina e o `WORKTREE_SYNC` sai uma vez por projeto atendido. Veja a seção "Protocolo v8" em `specs/029-epics-replace-deliveries/contracts/runner-protocol.md`.

Substitui a v5 da feature 027 (`RUNNER_PROTOCOL_VERSION = 6`). Runners com `protocol_version < 6` são recusados com `ERROR "Runner outdated…"` e close code 4426 (research R8, R20). Abaixo só as mudanças; as mensagens que não aparecem aqui não mudam, incluindo os campos de quadro (026: `column`, `column_name`, `board_name`) e de handoff (027: `produce_handoff`, `handoff`, `AGENT_RUN_FINISHED.handoff`).

## Cloud → Runner

### `RUNNER_REGISTERED` (alterada)

```json
{ "type": "RUNNER_REGISTERED", "runner_id": "…", "project_id": "…",
  "heartbeat_interval_seconds": 10, "max_parallel": 2 }
```

- `max_parallel` é obrigatório na v6, inteiro entre 1 e 8. O runner chama `slots.set_limit(max_parallel)`.
- O `project_id` desta mensagem define o caminho das worktrees de card e de entrega (research R21).

### `WORKTREE_SYNC` (nova)

Enviada logo depois do `RUNNER_REGISTERED`, antes do despacho da fila (research R2).

```json
{ "type": "WORKTREE_SYNC", "project_id": "…",
  "cards": ["<card_id>", …], "deliveries": ["<delivery_id>", …] }
```

- `cards`: cards não arquivados do projeto, de todos os quadros. `deliveries`: entregas não arquivadas.
- O runner remove as worktrees `cards/*` e `deliveries/*` do projeto que não estão nas listas e não têm job em andamento, apaga os `.state.json` correspondentes e roda `git worktree prune`.
- `discover/` nunca é tocado.

### `RUNNER_CONFIG` (nova)

Enviada a todos os runners conectados do projeto quando `max_parallel` muda (`PATCH /projects/{id}`).

```json
{ "type": "RUNNER_CONFIG", "project_id": "…", "max_parallel": 3 }
```

Efeito imediato. Com limite menor, os jobs em andamento terminam normalmente (FR-016).

### `WORKTREE_RELEASE` (nova)

```json
{ "type": "WORKTREE_RELEASE", "project_id": "…", "kind": "card" | "delivery", "id": "…" }
```

Enviada a **todos** os runners online do projeto:

| Evento | `kind` |
|---|---|
| card arquivado (`archive_card`: sucesso na coluna final ou coluna final sem agentes) | `card` |
| card excluído (`delete_card`) | `card` |
| entrega arquivada (`archive_delivery`) | `delivery`, mais um `card` por card da entrega |
| entrega excluída (`delete_delivery`) | `delivery`, mais um `card` por card da entrega |

Cancelar job ou parar agente **não** envia (research R4).

No runner:

- espera o lock da worktree, ou seja, o fim do job em andamento (FR-038);
- `git worktree remove --force <path>` sob o `origin_lock`; apaga o `<id>.state.json`; mantém o branch local;
- worktree inexistente → nada acontece;
- falhas só vão para o log local; não há resposta ao backend.

### `JOB_DISPATCH` (alterada)

| Campo novo | Tipo | Observação |
|---|---|---|
| `setup_command` | string \| null | `projects.worktree_setup_command` |

Os demais campos não mudam. `actions` (ex.: `ensure_pull_request`) passa a rodar na worktree do card.

### `STAGE_DISPATCH` (alterada)

| Campo novo | Tipo | Observação |
|---|---|---|
| `base_branch` | string | `projects.default_branch` (a v5 não enviava) |
| `setup_command` | string \| null | |

## Runner → Cloud

Sem mensagens novas. Mudanças de semântica:

- `JOB_STARTED` e `AGENT_RUN_*` só são enviados depois que o job obtém vaga no `SlotLimiter` e a worktree está pronta, com setup (research R25).
- Falha de worktree ou de setup gera `JOB_FINISHED` / `STAGE_FINISHED` com `status: "failed"` e `error` legível, sem nenhum `AGENT_RUN_STARTED`; os runs pendentes viram `skipped`, como hoje. Exemplos: `"Setup da worktree falhou (código 1); veja o log"`, `"Setup da worktree excedeu 30 minutos"` e as mensagens de branch em checkout (research R14).
- `JOB_FINISHED.commit_hash` é o HEAD da worktree do card.
- O `LOG_STREAM` do setup usa `stream: "system"` no cabeçalho e `stdout`/`stderr` na saída. A primeira linha de sistema de cada job informa o caminho da worktree (FR-041).

## Ordem de execução de um job no runner

1. `async with slots` (o Discover não passa por aqui, FR-011).
2. `async with worktrees.lock(path)`:
   1. `ensure_card_worktree` / `ensure_delivery_worktree` (git no clone só sob o `origin_lock`);
   2. setup, se `not prepared` ou se o hash mudou (research R1);
   3. `JOB_STARTED` (só card);
   4. `ensure_pull_request(path)` se a coluna pedir; steps com `cwd = path`, incluindo o `WorkspaceGuard` e o finisher de handoff da 027;
   5. `head_commit(path)`.
3. Libera a vaga e emite `JOB_FINISHED` / `STAGE_FINISHED`.

`WORKTREE_RELEASE` e `WORKTREE_SYNC` rodam como tarefas em segundo plano no executor, sem bloquear o loop de mensagens, e são canceladas no `shutdown`.
