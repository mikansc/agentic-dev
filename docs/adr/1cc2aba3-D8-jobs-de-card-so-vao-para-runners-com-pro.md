# ADR: Exigir protocolo 20 para jobs de card

## Contexto
A restrição de ações e skills depende de campos novos no `StepSpec`. Um runner antigo ignora esses campos e rodaria o agente com o servidor MCP inteiro, menos três ferramentas.

## Decisão
O despacho de jobs de card escolhe só runners com protocolo 20 ou superior. Sem runner elegível, o card fica na fila com aviso de runner desatualizado. O aviso fica em `last_error` do card: "Runner desatualizado: para executar cards, o servidor exige o protocolo 20. Atualize o agentic-runner; o card segue na fila e roda quando houver um runner atualizado." (`OUTDATED_RUNNER_FOR_CARD`, `backend/app/services/orchestrator.py`). Os outros jobs continuam aceitando o mínimo atual, 14 (`MIN_RUNNER_PROTOCOL_VERSION`). A versão mínima de card é `CARD_ACTIONS_PROTOCOL_VERSION`, em `backend/app/schemas/ws_messages.py`.

## Consequências
- Os bloqueios fixos ficam garantidos em todo card executado depois da entrega.
- Os usuários precisam atualizar o runner para executar cards.
- Discover e épicos não são afetados.

## Alternativas
- Rodar com aviso em runner antigo: viola RNF-01.
- Subir o mínimo global: bloqueia também fluxos fora de escopo.