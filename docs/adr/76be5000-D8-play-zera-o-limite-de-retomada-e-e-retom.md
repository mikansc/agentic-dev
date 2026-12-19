# ADR: Retomada automática de execução isolada

## Contexto
`auto_resume_cards` recoloca na fila os cards `runner_disconnected` com a flag ligada e roda a cadeia inteira. Num Play, isso reexecutaria agentes concluídos e poderia avançar o card de coluna.

## Decisão
- A marca isolada sobrevive a `runner_disconnected`.
- A retomada automática a preserva e o despacho roda só o passo, depois de revalidar a cadeia.
- A ação de Play zera o limite de retomadas, como Executar agentes e Tentar novamente.

## Consequências
- A retomada respeita o escopo do pedido do usuário.
- O limite de retomadas por card continua valendo entre retomadas automáticas.

## Alternativas
- Retomar como cadeia inteira: rejeitada (US-05).
- Excluir da retomada: rejeitada (US-06).
- Não zerar o limite: rejeitada por bloquear um Play novo depois de retomadas esgotadas.