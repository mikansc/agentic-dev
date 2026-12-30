# ADR: Edição isolada de vínculos de decisões e requisitos

## Contexto
Vínculos precisam ser registrados durante a execução, em qualquer coluna, sem liberar os outros campos fora do Backlog e sem interromper agentes. Já existe a mesma exceção para a troca isolada de tipo.

## Decisão
No `PATCH` de card, um pedido só com `decision_keys` e/ou `requirement_refs` é aceito em qualquer coluna e situação, desde que o card não esteja arquivado e o épico esteja ativo e não concluído. Não toca fila nem execução. Qualquer outra combinação segue a regra do Backlog e é validada por inteiro antes de aplicar. Trocar ou remover o épico apaga os vínculos anteriores.

## Consequências
- Mesmo contrato para web e MCP.
- Atomicidade garantida.
- O agente recebe o vínculo novo só na próxima execução.

## Alternativas
- Endpoint dedicado.
- Exigir que o cliente mande os vínculos vazios ao trocar de épico.
- Permitir combinar com `type` fora do Backlog.