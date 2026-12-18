# Contract: Tools MCP — agentes da cadeia do card

**Feature**: 016-agent-run-retry-stop

Mesmo padrão das tools existentes: uma tool fina por rota, erros como `"<categoria>/<code>: <mensagem>"` (ex.: `conflito/previous_step_not_done: …`).

## `get_card_chain` (READ_ONLY) — `read.py`

**Descrição**: "Agentes da coluna atual do card, na ordem da cadeia, com o status da execução mais recente de cada um e se podem ser reiniciados (`can_restart`) ou parados (`can_stop`). Use antes de `restart_card_agent` / `stop_card_agent`."

**Parâmetros**: `card_id: str`

**Retorno**: corpo de `GET /cards/{card_id}/chain`, com `latest_run` resumido pelo mesmo `_run_view` de `list_card_runs` (saída truncada com a dica de UI existente). Expõe `can_run`, `run_blocked_reason` e `isolated_step_index` sem código novo no MCP.

## `run_card_agent` (WRITE) — `kanban.py`

**Descrição**: "Executa só este agente da cadeia do card (Play), com a configuração atual e independentemente da Execução Agêntica: os agentes anteriores e os seguintes não rodam. Só vale para passo que não rodou, foi pulado ou foi cancelado (`can_run` em `get_card_chain`) e com o card sem execução ativa; sem runner, o card fica na fila. Para reiniciar a partir deste agente e seguir até o fim da cadeia, use `restart_card_agent`; para rodar a cadeia inteira, use `run_card` ou `retry_card`. Cards type=epic nunca executam agentes (`conflito/epic_card_agent_forbidden`)."

**Parâmetros**:

| Nome | Tipo | Descrição |
|---|---|---|
| `card_id` | `str` | Card. |
| `step_index` | `int ≥ 0` | Posição do agente na cadeia (de `get_card_chain`). |
| `agent_id` | `str` | Agente esperado nessa posição (de `get_card_chain`); protege contra cadeia alterada. |

**Retorno**: card (`TaskCardRead`). **Erros**: `conflito/card_busy`, `conflito/chain_changed`, `conflito/step_not_runnable`, `conflito/epic_card_agent_forbidden`, `conflito/card_not_restartable`, `conflito/delivery_archived`, `nao_encontrado`, `sem_permissao` (token `read`).

## `restart_card_agent` (WRITE) — `kanban.py`

**Descrição**: "Executa de novo um agente da cadeia do card e continua a cadeia a partir dele, como no fluxo automático: recebe a saída do agente anterior, usa a configuração atual dos agentes e aplica o avanço automático da coluna. Os agentes anteriores não rodam de novo. Só vale se nada estiver rodando no card e todos os agentes anteriores concluíram com sucesso; sem runner, o card fica na fila. Para rodar a cadeia inteira, use `retry_card`."

**Parâmetros**:

| Nome | Tipo | Descrição |
|---|---|---|
| `card_id` | `str` | Card. |
| `step_index` | `int ≥ 0` | Posição do agente na cadeia (de `get_card_chain`). |
| `agent_id` | `str` | Agente esperado nessa posição (de `get_card_chain`); protege contra cadeia alterada. |

**Retorno**: card (`TaskCardRead`). **Erros**: `conflito/card_busy`, `conflito/previous_step_not_done`, `conflito/chain_changed`, `conflito/card_not_restartable`, `conflito/delivery_archived`, `nao_encontrado`, `sem_permissao` (token `read`).

## `stop_card_agent` (WRITE) — `kanban.py`

**Descrição**: "Interrompe o agente em execução no card; os agentes seguintes da cadeia não rodam e o card fica `cancelled`. Depois, use `restart_card_agent` para retomar a partir dele."

**Parâmetros**: `card_id`, `step_index`, `agent_id` (como acima).

**Retorno**: card. **Erros**: `conflito/agent_not_running`, `conflito/chain_changed`, `nao_encontrado`, `sem_permissao`.

## Tools existentes

- `retry_card`: descrição acrescenta "Para reexecutar só a partir de um agente, use `restart_card_agent`."
- `cancel_card`: inalterada.
- Instruções do servidor (`server.py`): acrescentar "Para reexecutar ou parar um agente específico do card, consulte `get_card_chain` e use `restart_card_agent` / `stop_card_agent`."

## Testes

- Contrato (`tests/contract/test_tools.py`): nomes, anotações, parâmetros obrigatórios e rota/método chamados por cada tool.
- Integração (`tests/integration/test_flows.py`): cadeia com passo falho → `get_card_chain` mostra `can_restart` → `restart_card_agent` → card `running`/`queued`; pedido inválido → `conflito/previous_step_not_done`; `stop_card_agent` em passo `pending` → `conflito/agent_not_running`.
