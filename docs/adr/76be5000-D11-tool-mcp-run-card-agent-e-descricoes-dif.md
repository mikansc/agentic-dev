# ADR: Tool MCP para executar um agente isolado

## Contexto
Agentes e integrações operam o quadro pelo MCP e precisam da mesma ação da interface, com a mesma regra e os mesmos erros (RF-15).

## Decisão
- Adicionar `run_card_agent(card_id, step_index, agent_id)`, que chama `POST /cards/{id}/steps/{i}/run`.
- `get_card_chain` passa a documentar `can_run` e `run_blocked_reason`.
- As descrições de `restart_card_agent`, `stop_card_agent`, `run_card`, `retry_card` e as instruções do servidor passam a diferenciar executar um agente, reiniciar a partir dele e rodar a cadeia inteira.

## Consequências
- O MCP ganha uma tool, e a contagem nos contratos e na documentação muda.
- A regra continua só no backend.

## Alternativas
- `play_card_agent`: rejeitada pelo vocabulário.
- Escopo opcional em `restart_card_agent`: rejeitada por mudar uma tool existente.