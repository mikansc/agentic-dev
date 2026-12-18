# ADR: Compare-and-set do Play e independência da flag `agentic_execution`

## Contexto
Dois cliques simultâneos em Executar agente poderiam criar dois jobs para o mesmo card. Além disso, o PRD pede que o Play funcione com a flag `agentic_execution` desligada e sem alterá-la; o fim do job isolado não pode depender dela para decidir avanço.

## Decisão
- A transição para `queued` no `POST .../run` usa compare-and-set no banco: atualiza só se o card ainda não estiver em `ACTIVE_RUN_CARD_STATUSES` (`running`, `queued`, `waiting_slot`, `waiting_clone`). `rowcount == 0` faz rollback e devolve `card_busy`; o vencedor é o único a despachar.
- A validação de elegibilidade do Play não lê nem exige `agentic_execution`, e a ação não modifica a flag.
- O fim de um job isolado com sucesso termina em `ready_for_review` na coluna atual independentemente de `agentic_execution` e `auto_advance`, sem avançar nem arquivar.

## Consequências
- Cliques concorrentes geram no máximo um job; o segundo recebe o erro de contrato.
- O Play é uma ação manual e funciona em cards com a flag desligada, sem ligar o fluxo automático.
- A flag continua governando apenas o avanço automático dos jobs normais.

## Alternativas
- Confiar só na checagem de status em memória: rejeitada por permitir corrida entre requisições.
- Exigir `agentic_execution` ligada para o Play: rejeitada por contrariar o PRD.
- Fazer o fim do job isolado consultar a flag: rejeitada porque o Play não deve auto-avançar em nenhum caso.
