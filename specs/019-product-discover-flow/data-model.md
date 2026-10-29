# Data Model: Fluxo de Discover de produto

**Feature**: 019-product-discover-flow | **Migração**: `0010_discover` (esquema e dados)

## Enums (`backend/app/models/enums.py`)

| Enum | Valores |
|---|---|
| `IdeaStatus` | `refining`, `closed`, `discarded` |
| `DiscoverAuthor` | `user`, `agent`, `system` |
| `DiscoverMessageKind` | `text`, `questions`, `answers`, `error`, `prd_status` |
| `DiscoverMessageState` | `normal`, `interrupted`, `failed` |
| `DiscoverTurnKind` | `chat`, `close` |
| `DiscoverTurnStatus` | `running`, `succeeded`, `failed`, `cancelled` |
| `PipelineScope` (existente) | + `discover` |

Os enums ficam como `str_enum`, igual aos atuais.

## `discover_ideas`

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | |
| `project_id` | FK `projects.id` | `ON DELETE CASCADE`, indexado |
| `title` | String(200) | primeira linha não vazia de `initial_text`, truncada em 120; vira o título da Entrega no `confirm` |
| `initial_text` | Text | obrigatório, entre 1 e 20.000 caracteres depois do `strip` |
| `status` | `IdeaStatus` | default `refining` |
| `created_by_id` | FK `users.id` nula | autor da ideia |
| `agent_session_id` | String(100) nula | último `session_id` devolvido pelo runner (R3) |
| `active_turn_id` | FK `discover_turns.id` nula, `use_alter` | turno em andamento (R6) |
| `draft_title` | String(200) nula | rascunho do último `close` bem-sucedido |
| `draft_objective` | Text nula | idem |
| `draft_prd` | Text nula | idem |
| `drafted_at` | DateTime nula | |
| `delivery_id` | FK `deliveries.id` nula, **unique** | Entrega gerada; `ON DELETE SET NULL` |
| `created_at`, `updated_at` | DateTime | `updated_at` = "última atividade", tocado a cada mensagem ou turno |
| `closed_at`, `discarded_at` | DateTime nula | |

Índices: `(project_id, updated_at DESC)` para a lista.

**Relação nova em `Delivery`**: `source_idea` (`viewonly`, por `discover_ideas.delivery_id`). `DeliveryRead` passa a expor `source_idea_id: UUID | None`.

## `discover_messages`

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | |
| `idea_id` | FK `discover_ideas.id` | `ON DELETE CASCADE` |
| `seq` | Integer | ordem dentro da ideia, `max(seq)+1` sob o lock da ideia; unique `(idea_id, seq)` |
| `author` | `DiscoverAuthor` | |
| `kind` | `DiscoverMessageKind` | |
| `body` | Text nula | `text`: Markdown; `answers`: texto renderizado enviado ao agente (R8); `error` e `prd_status`: texto de sistema |
| `payload` | JSON nula | `questions`: `{questions: Question[], answered: bool}`; `answers`: `{question_message_id, answers: Answer[]}`; `prd_status`: `{status: "generating"\|"ready"\|"failed"}` |
| `state` | `DiscoverMessageState` | default `normal`; só mensagens do usuário (`text`, `answers`) mudam para `interrupted` ou `failed` |
| `turn_id` | FK `discover_turns.id` nula | o turno que **originou** (mensagem do usuário) ou **produziu** (mensagem do agente) |
| `created_at` | DateTime | |

Formas de `Question` e `Answer`: ver [contracts/agent-envelope.md](contracts/agent-envelope.md) e [contracts/discover-api.md](contracts/discover-api.md).

## `discover_turns`

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | |
| `idea_id` | FK `discover_ideas.id` | `ON DELETE CASCADE` |
| `job_id` | UUID unique | id do job no runner |
| `kind` | `DiscoverTurnKind` | |
| `trigger_message_id` | FK `discover_messages.id` nula | mensagem do usuário ou `prd_status` que disparou o turno |
| `status` | `DiscoverTurnStatus` | default `running` |
| `agent_id` | FK `agents.id` nula | `ON DELETE SET NULL` |
| `agent_snapshot` | JSON | `Agent.snapshot()` no despacho |
| `resumed_session_id` | String(100) nula | `session_id` enviado no dispatch |
| `session_reset` | Boolean | default `false`; `true` quando o runner caiu no fallback (R3) |
| `output` | Text nula | saída bruta do agente |
| `error` | Text nula | |
| `started_at`, `finished_at` | DateTime | |

## Regras e transições

### Ideia

```
refining ──confirm──▶ closed
    └─────discard───▶ discarded
```

- `closed` e `discarded` são terminais. Qualquer operação de escrita nesses estados devolve `409 idea_not_refining` (FR-036).
- `discard` exige `active_turn_id IS NULL`, caso contrário `409 turn_in_progress`.
- `confirm` exige `draft_prd` presente, `active_turn_id IS NULL` e status `refining`. Cria a Entrega, grava a etapa da primeira fase (`content = prd`, `status = draft`) e define `status = closed`, `delivery_id` e `closed_at`, tudo numa transação (FR-034).

### Iniciar turno (mensagem, respostas, retry, close)

Pré-condições, verificadas sob `SELECT … FOR UPDATE` na ideia (R6):

| Condição | Erro |
|---|---|
| `status = refining` | `409 idea_not_refining` |
| `active_turn_id IS NULL` | `409 turn_in_progress` |
| sem mensagem `questions` com `answered = false` (exceto ao enviar respostas, que devem referenciar justamente o card pendente) | `409 questions_pending` |
| passo `discover` configurado | `409 discover_agent_missing` |
| runner online para o projeto | `409 runner_offline` |

Efeitos:

1. Cria a mensagem do usuário, ou `prd_status{generating}` no `close`.
2. Cria o turno `running` com `agent_snapshot`.
3. Define `active_turn_id` e toca `updated_at`.
4. Depois do commit, envia `DISCOVER_DISPATCH` e faz broadcast de `DISCOVER_UPDATED`.

Se o envio ao runner falhar (`send_to_runner` devolve `false`), o turno é finalizado como `failed`, como em R7.

### Turno

```
running ──DISCOVER_FINISHED success──▶ succeeded
running ──DISCOVER_FINISHED failed / runner perdido──▶ failed
running ──cancel──▶ cancelled
```

- **`succeeded`, turno `chat`.** O envelope é interpretado (R5).
  - `text` cria uma mensagem `agent/text`.
  - `questions` cria uma mensagem `agent/questions` com `answered = false`. Se houver `text` introdutório, ele entra no `body` da mesma mensagem.
  - Se a interpretação falhar, cria `agent/text` com a saída bruta.
- **`succeeded`, turno `close`.**
  - Envelope `prd` válido: grava os `draft_*` e `drafted_at`, e a `prd_status` passa a `ready`.
  - Envelope inválido: o turno passa a `failed`, com a mensagem "Resposta de fechamento inválida", e a `prd_status` vai a `failed`.
- **`failed`.** A mensagem de origem fica `state = failed` e entra uma mensagem `system/error` com o erro legível. Em `close`, a `prd_status` vai a `failed`.
- **`cancelled`.** A mensagem de origem fica `state = interrupted`. Em `close`, a `prd_status` vai a `failed` com o texto "Interrompido".
- **Toda finalização:**
  - `active_turn_id = NULL`;
  - `agent_session_id` passa a ser o `session_id` recebido, quando houver;
  - `updated_at` é tocado;
  - broadcast de `DISCOVER_UPDATED`.
- **Finalização obsoleta.** Um `DISCOVER_FINISHED` para um turno que não está mais `running` é ignorado, e só o `active_jobs` é limpo.

### Respostas (`answers`)

- `question_message_id` precisa ser a mensagem `questions` pendente mais recente da ideia.
- Precisa haver exatamente uma resposta por pergunta (`index` de 0 a n-1, sem repetição).
- Cada resposta precisa de `selected` não vazio ou de `other` com conteúdo depois do `strip`.
- Todo rótulo de `selected` precisa existir nas opções da pergunta.
- Se `multiSelect = false`, `selected` pode ter no máximo um item.
- Se for válida, a mensagem `questions` fica com `answered = true`, e é criada a mensagem `user/answers` (`body` = texto do R8) que dispara o turno.

### Retry de mensagem falha

`POST …/messages/{id}/retry` só vale para a **última** mensagem do usuário com `state = failed`. Cria um novo turno com o mesmo conteúdo, sem duplicar a mensagem, e volta o `state` para `normal`.

## Pipeline

- `PipelineStep(scope="discover", target="discover", position=0)`, com no máximo um passo por projeto.
- O agente vinculado precisa ter `can_write = false` e `command IS NULL`, senão `422`.
- `chain_previous` é ignorado.

## Dados semeados

- **`create_project`** e a **migração `0010`**, para os projetos existentes, criam:
  - o agente "Discover" (`DEFAULT_DISCOVER_AGENT`);
  - o passo `discover`.
- A regra para conflito de nome está em R10.

## Protocolo e tipos (resumo)

- **Runner:** `DiscoverDispatch` e `DiscoverFinished` em `schemas/ws_messages.py`; `RUNNER_PROTOCOL_VERSION = 4`. Detalhes em [contracts/runner-protocol.md](contracts/runner-protocol.md).
- **Navegador:** `DiscoverUpdatedEvent {type: "DISCOVER_UPDATED", idea_id}` e `DiscoverLogEvent {type: "DISCOVER_LOG", idea_id, turn_id, chunk}`.
- **TypeScript** (`frontend/src/types/api.ts`): `Idea`, `IdeaSummary`, `IdeaMessage`, `IdeaTurn`, `DiscoverQuestion`, `DiscoverOption`, `DiscoverAnswer`, `IdeaStatus` e afins, espelhando `contracts/discover-api.md`.
