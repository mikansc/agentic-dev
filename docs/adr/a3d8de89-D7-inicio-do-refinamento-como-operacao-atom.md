# ADR: Início do refinamento como operação atômica

## Contexto
O agente só pode começar por ação deliberada e confirmada (RF-24, RNF-10). Uma falha de pré-condição não pode alterar a ideia (RF-26, RNF-01). Depois do início, texto e contexto ficam congelados (RF-21).

## Decisão
- `POST /ideas/{id}/start` com `{expected_revision}`, depois de `require_dispatch_access`.
- Sob `lock_idea`: estágio, revisão e `check_discover_ready`, antes de qualquer escrita.
- Na mesma transação: `refining`, `started_at`, a 1ª mensagem do usuário com o texto, a mensagem `context` opcional e o turno de chat no Runner de quem iniciou.
- O dispatch reaproveita `waiting_clone` e a confirmação de clone atual.
- Todas as escritas de texto e contexto exigem `awaiting`.

## Consequências
- Um único ponto dispara o agente, e cliques repetidos se resolvem pela trava.
- Falhas de pré-condição mantêm a ideia aguardando.
- Uma falha depois do commit cai no caminho atual de nova tentativa.

## Alternativas
- 1ª mensagem criada no registro.
- Fila de início offline.