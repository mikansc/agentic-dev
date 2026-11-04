# ADR: Search API para listar issues

## Contexto

O PRD pede busca por nome, vários labels com lógica OU, ordenação e paginação resolvidas pelo GitHub. O endpoint de listagem de issues combina labels com E [a validar].

## Decisão

Usar `GET /search/issues`, com a query montada no backend e toda entrada do usuário entre aspas.

## Consequências

A funcionalidade passa a depender da cota de busca, de cerca de 30 chamadas por minuto, e do teto de 1.000 resultados. A lista avisa quando há corte. A sintaxe da query precisa ser validada contra o GitHub real.

## Alternativas

- Listagem de issues do repositório: não atende RF-08 nem RF-07.
- Uma chamada por label com união no backend: multiplica chamadas e quebra paginação e ordenação.
- GraphQL: mesma sintaxe de busca, com um segundo cliente para manter.