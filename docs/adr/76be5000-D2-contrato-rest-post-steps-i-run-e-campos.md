# ADR: Ação REST para executar um agente isolado da cadeia

## Contexto
A tela do card só oferece Reiniciar (do passo até o fim) e Parar por agente. O PRD pede uma ação que execute um único passo, com a regra exposta em `GET /cards/{id}/chain` e paridade com o MCP. O nome da rota e dos campos estava em aberto (QA-01).

## Decisão
- Criar `POST /api/v1/cards/{card_id}/steps/{step_index}/run`, com corpo `{agent_id}` e resposta `TaskCardRead`.
- Usar a mesma autorização e os mesmos códigos de erro de `steps/{i}/restart`, mais `step_not_runnable` para passo Concluído ou Falhou.
- `ChainStepRead` ganha `can_run` e `run_blocked_reason`, calculados por `card_chain.run_blocked_reason`.
- `CardChainRead` ganha `isolated_step_index`.

## Consequências
- O contrato muda de forma aditiva: clientes atuais não são afetados.
- O frontend e o MCP leem a permissão do servidor, sem duplicar a regra.
- Os contratos da feature 016 e a UC028 precisam ser atualizados.

## Alternativas
- `/play` com `can_play` e `play_blocked_reason`: rejeitada para manter o vocabulário `run` em REST e MCP.
- Parâmetro de escopo em `restart`: rejeitada porque altera um contrato existente (RNF-03).
- Calcular a permissão no frontend: rejeitada por RNF-01.