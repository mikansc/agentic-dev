# ADR: Consistência na edição e exclusão de modelos em uso

## Contexto

A exclusão e a mudança de identificador afetam vários agentes, não podem deixar estado parcial, e um uso pode surgir depois de o modal abrir.

## Decisão

Travar a linha do catálogo com `with_for_update()`, contar os usos depois da trava e atualizar agentes e catálogo na mesma transação. A exclusão em uso exige `confirm_title`, validado na API.

## Consequências

Não há estado parcial, e os vínculos concorrentes aguardam a transação. A disputa real entre transações só é testável em PostgreSQL.

## Alternativas

- Conferir sem trava: deixa uma janela de corrida.
- `ON DELETE SET NULL`: não incrementa a versão dos agentes.