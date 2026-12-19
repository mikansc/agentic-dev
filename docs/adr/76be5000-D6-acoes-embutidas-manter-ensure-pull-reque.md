# ADR: Ações embutidas da coluna na execução isolada

## Contexto
Todo job de card executa `COLUMN_ACTIONS` antes dos agentes, e a coluna final de card de épico com feature branch acrescenta `merge_pull_request`. Esse merge é irreversível e, com conflito, move o card de coluna.

## Decisão
O job isolado leva as ações idempotentes da coluna (`ensure_pull_request`) e exclui `merge_pull_request`.

## Consequências
- O Play nunca faz merge nem move o card por conflito.
- Agentes de revisão continuam encontrando a PR.

## Alternativas
- Todas as ações: rejeitada por violar RF-08.
- Nenhuma ação: rejeitada porque quebra agentes que dependem da PR.