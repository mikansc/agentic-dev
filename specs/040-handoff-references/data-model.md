# Modelo de Dados: Referências do handoff

## `card_handoffs` (tabela existente) — colunas novas

| Campo | Tipo | Nulo | Descrição |
| --- | --- | --- | --- |
| `refs` | JSON | sim | Referências da versão, validadas por `HandoffRefs`. `NULL` é a única representação de “sem referências” e vale para versões anteriores à migração `0059`. |
| `agent_refs_status` | texto (32) | sim | O que aconteceu com as referências declaradas pelo agente: `accepted`, `discarded`, `absent` ou `recovered`. |

`content` continua sendo `HandoffContent` (`summary`, `decisions`, `pending`, `risks`), inalterado.

## `agent_runs` (tabela existente) — coluna nova

| Campo | Tipo | Nulo | Descrição |
| --- | --- | --- | --- |
| `consumed_handoff_chars` | inteiro | sim | Tamanho, em caracteres, da seção de handoff entregue à corrida, depois do corte. Gravado a partir de `handoff_chars` em `AGENT_RUN_FINISHED`. |

`consumed_handoff_id` já existia; passa a ser gravado em **todas** as corridas do job que recebeu handoff.

## `HandoffRefs` (`backend/app/schemas/handoff.py`)

| Campo | Tipo | Regras |
| --- | --- | --- |
| `files[]` | lista (máx. 500) de `HandoffFileRef` | — |
| `commits[]` | lista (máx. 500) de `HandoffCommitRef` | — |
| `pr_url` | texto ou nulo | URL `http(s)` até 2048 caracteres |
| `checks[]` | lista (máx. 500) de `HandoffCheckRef` | — |

Estrutura vazia é gravada como `NULL` (`stored_refs`).

### `HandoffFileRef`

| Campo | Tipo | Regras |
| --- | --- | --- |
| `path` | texto | Relativo ao repositório, em POSIX, normalizado; sem `/` inicial, `\`, letra de unidade, caracteres de controle ou saída por `..`; até 1024 caracteres |
| `access` | `read` \| `changed` | — |
| `change` | `created` \| `modified` \| `deleted` \| `renamed` ou nulo | Obrigatório com `changed`; proibido com `read` |
| `previous_path` | texto ou nulo | Só, e sempre, com `change = renamed` |
| `note` | texto ou nulo | Cortada em 200 caracteres (aviso `handoff_note_truncated`) |

### `HandoffCommitRef`

`sha` (7 a 64 caracteres hexadecimais, em minúsculas) e `note` opcional. A leitura (`CardHandoffCommitRead`) soma
`url`, derivada do repositório do card e nunca gravada.

### `HandoffCheckRef`

`name` (1 a 200 caracteres), `result` (`passed` \| `failed` \| `not_run`) e `note` opcional.

## Bloco do agente (`AgentHandoffRefs`)

O agente declara só `files[{path, note}]` e `checks[{name, result, note}]`; commits, PR e a classificação
alterado/lido vêm do Runner e da fusão (`merge_refs`). Arquivo do agente fora do diff vira `read`.

## Leitura

`CardHandoffRead.refs` (`CardHandoffRefsRead`) é `null` para versões sem referências. `DispatchHandoff.refs` leva as
referências no `JOB_DISPATCH`.

## Migração

`backend/alembic/versions/0059_handoff_refs.py`: três colunas anuláveis, aditiva, sem backfill.
