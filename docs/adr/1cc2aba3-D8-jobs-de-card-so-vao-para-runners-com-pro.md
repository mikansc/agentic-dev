# ADR: Exigir protocolo 19 para jobs de card

## Contexto
A restrição de ações e skills depende de campos novos no `StepSpec`. Um runner antigo ignora esses campos e rodaria o agente com o servidor MCP inteiro, menos três ferramentas.

## Decisão
O despacho de jobs de card escolhe só runners com protocolo 19 ou superior. Sem runner elegível, o card fica na fila com aviso de runner desatualizado. Os outros jobs continuam aceitando o mínimo atual, 14.

## Consequências
- Os bloqueios fixos ficam garantidos em todo card executado depois da entrega.
- Os usuários precisam atualizar o runner para executar cards.
- Discover e épicos não são afetados.

## Alternativas
- Rodar com aviso em runner antigo: viola RNF-01.
- Subir o mínimo global: bloqueia também fluxos fora de escopo.