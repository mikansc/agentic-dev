# Contract: API de Consumo

**Feature**: 020-claude-usage-dashboard | Prefixo `/api/v1` | Autenticação: qualquer usuário logado (Q10), sem permissão nova.

## `GET /usage/summary`

Tudo que a página Consumo precisa num pedido só.

### Query

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `from` | `date` (`YYYY-MM-DD`) | sim | Primeiro dia, inclusivo, no fuso `tz` |
| `to` | `date` | sim | Último dia, inclusivo, no fuso `tz` |
| `tz` | IANA (`America/Sao_Paulo`) | sim | Fuso do navegador |
| `project_id` | UUID | não | Filtra um projeto |
| `agent` | string | não | Chave do agente (`<uuid>` ou `deleted:<project_id>:<nome>`, research R6) |
| `source` | `card` \| `stage` \| `discover` | não | Origem |
| `status` | lista de `success` \| `failed` \| `cancelled` | não | Repetível; padrão: todos |

Erros (`422 validacao`): `from > to`, intervalo > 731 dias, `tz` desconhecido, `agent` mal formado.

### Resposta 200

```json
{
  "data_since": "2026-10-30T13:02:11Z",
  "range": {"from": "2026-10-01", "to": "2026-10-30", "tz": "America/Sao_Paulo", "granularity": "day"},
  "totals": {
    "cost_usd": 12.84,
    "tokens": {"input": 120000, "output": 340000, "cache_read": 8500000, "cache_write": 910000, "total": 9870000},
    "runs": 142,
    "runs_with_cost": 139,
    "avg_cost_per_run": 0.0924,
    "no_data_runs": 3
  },
  "series": {
    "series_keys": ["<agent-key-1>", "<agent-key-2>", "…", "others"],
    "buckets": [
      {"start": "2026-10-01",
       "cost_usd": {"<agent-key-1>": 0.81, "others": 0.12},
       "tokens": {"<agent-key-1>": 210000, "others": 9000}}
    ]
  },
  "agents": [
    {"key": "<uuid>", "agent_id": "<uuid>", "name": "Implementer", "project_id": "<uuid>", "project_name": "agentic-dev",
     "deleted": false, "cost_usd": 7.1, "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0},
     "runs": 40, "avg_cost_per_run": 0.1775, "avg_duration_ms": 61234, "avg_num_turns": 7.2, "no_data_runs": 0,
     "versions": [{"version": 3, "runs": 25, "avg_cost_per_run": 0.16}, {"version": 2, "runs": 15, "avg_cost_per_run": 0.21}]}
  ],
  "models": [
    {"model": "claude-opus-5-5", "cost_usd": 11.9, "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0}}
  ]
}
```

Regras:

- Fórmulas de `runs`, `avg_cost_per_run`, `no_data_runs` e `data_since`: research R7. `data_since` é `null` se nunca houve consumo e **ignora os filtros**.
- `granularity`: `day` (≤ 90 dias), `week` (91–366, semanas começando na segunda), `month` (> 366). `start` de cada bucket é a data local do início.
- `buckets` inclui períodos sem consumo (valores vazios), para o eixo ficar contínuo.
- `series_keys`: os 5 agentes de maior custo no período (por tokens, se nenhum custo) + `others` quando houver mais.
- `agents` ordenado por `cost_usd` desc (nulos por último), depois `tokens.total` desc. `versions` ordenado por versão desc.
- Valores monetários em USD, `float` com até 6 casas; `null` quando não há nenhum registro `complete` no recorte.
- Uma execução entra no dia/semana/mês do seu `occurred_at` (início), no fuso `tz`.

## `GET /usage/agents`

Opções do filtro de agente (FR-007): agentes com algum registro de consumo, de todos os tempos.

| Parâmetro | Tipo | Obrigatório |
|---|---|---|
| `project_id` | UUID | não |

```json
[{"key": "<uuid>", "name": "Implementer", "project_id": "<uuid>", "project_name": "agentic-dev", "deleted": false}]
```

Ordenado por nome do projeto e depois do agente.

## Alteração: `GET /cards/{card_id}/runs`

Cada `AgentRunRead` ganha:

```json
"usage": {
  "state": "complete",
  "input_tokens": 1200, "output_tokens": 3400, "cache_read_tokens": 85000, "cache_write_tokens": 9100,
  "cost_usd": 0.4213, "duration_ms": 61234, "num_turns": 7,
  "models": [{"model": "claude-opus-5-5", "cost_usd": 0.4213}]
}
```

`usage: null` quando a run não tem registro (pendente, pulada ou anterior à feature). O mesmo objeto vai no evento de WebSocket que já difunde as runs (`_broadcast_runs`).

## Origem dos passos (agente principal × subagente)

Campos aditivos, todos derivados do registro por passo (`usage_record_steps.origin`, ver `runner-protocol.md`); schemas em `backend/app/schemas/usage.py`, cálculo em `backend/app/services/usage.py` e `backend/app/services/candidates.py`. Sem preenchimento retroativo: só chamadas gravadas com origem entram na divisão.

### `GET /usage/summary`

| Campo | Onde | Significado |
|---|---|---|
| `agents[].origin_split` | cada agente | `OriginTotals` (abaixo) somando os **totais** das chamadas do agente no recorte; `null` sem nenhuma chamada divisível (só chamadas da Plataforma ou sem dados de uso) |
| `origin_since` | raiz | Menor `occurred_at` entre as chamadas com origem reportada (`origin_reported = true`); `null` se não há. Como `data_since`, **ignora período e filtros de agente, origem e status**; só `project_id` restringe |

`OriginTotals`:

| Campo | Tipo | Significado |
|---|---|---|
| `main` | `TokenTotals` \| `null` | Tokens do agente principal nas chamadas com todos os passos com origem; `null` quando o grupo não tem nenhuma (zero só é dado real havendo chamada) |
| `subagent` | `TokenTotals` \| `null` | Idem, para subagentes |
| `unidentified` | `TokenTotals` | Soma dos **totais** das demais chamadas (origem desconhecida), não dos passos; pode diferir da soma dos passos |
| `unidentified_calls` | int | Chamadas nesse balde |
| `partial_calls` | int | Chamadas cortadas no teto de 500 passos |

Chamadas da Plataforma (`source = backend`) e sem dados de uso não entram em nenhum balde.

### `GET /projects/{project_id}/agent-call-groups`

- Cada item ganha `origin_split` (`OriginTotals`, mesma regra: soma de totais por grupo; `null` sem chamada divisível).
- A lista ganha `origin_since` na raiz (`datetime | null`), restrito ao projeto e sem efeito de filtros.

### `GET /projects/{project_id}/agent-calls/{call_id}`

| Campo | Onde | Significado |
|---|---|---|
| `steps[].origin` | cada passo | `"main"`, `"subagent"` ou `null`; `null` em todos os passos quando a chamada não tem origem reportada |
| `steps[].tokens_reported` | cada passo | `false` quando o provedor não enviou nenhum contador (os quatro tipos valem zero); calculado na leitura |
| `origin_split` | raiz | `OriginSplit`; `null` sem detalhe por passo ou sem passos |

`OriginSplit`: `reported` (todo passo tem origem), `partial` (a chamada atingiu o teto de passos, então a divisão cobre só os passos guardados), `main` e `subagent` (`{steps, tokens}`, preenchidos só se `reported`) e `unidentified` (`{steps, tokens}`, soma dos passos, preenchido só se `!reported`).

## Testes (pytest)

- Agregação: totais, média só sobre `complete`, `partial` soma tokens sem custo, `none` só em `no_data_runs`.
- Fuso: execução às 01:30 UTC entra no dia anterior em `America/Sao_Paulo`.
- Granularidade nos limites 90/91 e 366/367 dias; buckets vazios presentes.
- Top 5 + `others`; agente excluído com chave `deleted:` e `deleted: true`; homônimos em projetos diferentes separados.
- Filtros `project_id`, `agent`, `source`, `status` combinados; validações 422.
- `data_since` ignora filtros; `null` sem dados.
- `GET /cards/{id}/runs` traz `usage`; excluir projeto remove os registros.
- Origem: `origin_split` por agente, grupo e chamada; `origin_since` ignora período e filtros; `tokens_reported` falso com os quatro contadores zerados.
