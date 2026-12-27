# Contrato REST — métricas de handoff (épico 3d19367b, D9/D10)

## `GET /api/v1/usage/handoff-metrics`

Linha de base e remedição das referências no handoff, por coluna e período. Mesma autenticação de
`/usage/summary` (qualquer usuário autenticado); sem permissão nova.

### Query

| Parâmetro | Obrigatório | Descrição |
| --- | --- | --- |
| `from`, `to` | sim | Dias locais inclusivos (`YYYY-MM-DD`), convertidos para UTC por `services/local_days.py` |
| `tz` | sim | Fuso IANA; desconhecido → 422 |
| `project_id` | não | Restringe a um projeto |
| `board_id` | não | Restringe a um quadro |

Erros 422: `tz` desconhecido, `from` > `to`, intervalo > 731 dias e datas extremas (ex.: `9999-12-31`).

### Resposta (`HandoffMetricsRead`)

`range` (`from`, `to`, `tz`, `granularity`) e `columns[]`, ordenadas pela posição da coluna. Cada coluna:

| Campo | Significado |
| --- | --- |
| `board_id`, `column_key`, `column_name` | Coluna (nome atual, ou a chave se a coluna foi removida) |
| `executions` | Execuções de coluna no período |
| `failures`, `failures_per_100` | Falhas e taxa por 100 execuções (`null` sem execuções) |
| `rework`, `rework_per_card` | Execuções de retrabalho e média por card com execução |
| `versions`, `versions_by_agent[]` | Versões de handoff gravadas no período; `agent_id` nulo = edição humana |
| `accepted_pct` | % de versões com `agent_refs_status = accepted` |
| `files_read_pct` | % de versões com ao menos um arquivo `access = read` em `refs.files` |
| `discards_by_reason[]` | Avisos `handoff_refs_discarded` por `reason` (`unknown` quando o aviso não traz motivo) |
| `retries` | Avisos `handoff_retried` |
| `unrecoverable` | Corridas com erro `Invalid handoff:` |
| `consumed_chars` | `samples`, `median`, `p90` (nearest-rank) e `max` de `agent_runs.consumed_handoff_chars` (nulos sem amostras) |

Percentuais e tamanhos são `null` quando não há dado (ex.: linha de base anterior à gravação das referências).

### Definições (D10) — as mesmas na linha de base e na remedição

- **Execução de coluna**: job (`job_id`) com `scope = column` e card, sem corrida `isolated` (Play), cancelada
  ou ainda `pending`/`running`. Pertence ao período da sua primeira corrida. Card não despachado não tem
  corrida, logo não conta.
- **Falha**: execução com ao menos uma corrida `failed` cujo `outcome` não é `error` (inclui `NULL`), ou cujo
  `error` começa com `Invalid handoff:` (handoff irrecuperável). Veredito de erro e cancelamento não contam.
- **Retrabalho**: execuções de “Tentar novamente” (`retry_of_run_id`) somadas às execuções em coluna de
  posição menor que a da execução anterior do mesmo card e quadro (histórico sem limite inferior de data,
  posição atual da coluna); cada execução conta uma vez.
