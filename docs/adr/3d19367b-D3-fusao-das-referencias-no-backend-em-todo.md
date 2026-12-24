# ADR: Fusão das referências do sistema e do agente no backend

## Contexto
As referências vêm de três fontes:
- o Runner, com arquivos alterados, commits e PR (D2);
- o agente, com notas, arquivos lidos, testes e lint, já conferidos no Runner (D4);
- o próprio backend, com `card.pr_url`.

A versão precisa manter as referências do sistema em qualquer desfecho, inclusive quando a recuperação automática, que roda no backend, reconstrói o texto (RF-05, RF-15).

## Decisão
Uma função pura `merge_refs(system, agent, pr_url)` em `services/handoffs.py`, chamada por `_finish_card_job` antes de `create_version`, aplica estas regras:
- o sistema prevalece em arquivos alterados e commits;
- arquivo do agente fora do diff vira `read`;
- repetidos são unificados;
- testes e lint vêm do agente;
- o PR vem do Runner ou, na falta, de `card.pr_url`.

A recuperação automática continua limitada a `HandoffContent` e é instruída a ignorar referências.

## Consequências
- Uma única regra cobre bloco válido, referências descartadas e handoff recuperado.
- As referências do agente se perdem quando o bloco é ilegível.
- A função pura pode ser testada sem orquestrador.

## Alternativas
- **Fusão no Runner:** rejeitada. O Runner não vê a recuperação nem `card.pr_url`, e a regra ficaria duplicada.
- **Recuperação extraindo referências:** rejeitada, porque não há como conferi-las no servidor.