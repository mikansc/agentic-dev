# Data Model: Agentes com Escrita Conseguem Gravar no Repositório

**Sem migração.** Nenhuma tabela ou coluna nova. A feature usa as estruturas da 002 ([002 data-model](../002-agent-catalog/data-model.md)).

## AgentRun (`agent_runs`, existente)

| Campo | Mudança |
|-------|---------|
| `warnings` (JSON, lista de `{code, detail}`) | Passa a poder conter `code = "permission_denied"`. |
| `output` | Passa a ser preenchido também quando `status = failed`, se o agente chegou a rodar. |
| `status` | Sem valores novos. Um passo com escrita que teve negação fica `failed`. |
| `error` | Para negação: `Agent '<name>' was denied <N> action(s); see the permission_denied warning`. |

## RunWarning (schema, existente)

- `code`: o `Literal` documentado ganha `"permission_denied"`, e o tipo continua aceitando qualquer `str`.
- `detail`: para `permission_denied`, uma lista de ações negadas, com até 20 itens (ver [contracts/ws-protocol.md](contracts/ws-protocol.md)).

## Ação negada (só em memória no runner)

Vem de `result.permission_denials[]` do stream-json. Não é persistida como entidade; vira texto em `RunWarning.detail`.

| Campo de origem | Uso |
|-----------------|-----|
| `tool_name` | Primeira palavra de cada item (`Write`, `Bash`, …). |
| `tool_input.file_path` / `notebook_path` | Alvo, relativo ao repositório quando estiver dentro dele. |
| `tool_input.command` | Alvo para Bash. |
| `tool_use_id` | Não usado. |

### Regras

- Cada alvo é truncado em 200 caracteres.
- No máximo 20 itens; o restante é resumido como `… (+N more)`.

## Transições de estado do passo (só o que muda)

```text
running ──(exit 0, sem is_error, sem negações)─────────────→ success
running ──(exit 0, sem is_error, negações, can_write)──────→ failed   + aviso permission_denied
running ──(exit 0, sem is_error, negações, sem can_write)──→ success  + aviso permission_denied
```

As transições por código de saída, `is_error` e cancelamento não mudam.
