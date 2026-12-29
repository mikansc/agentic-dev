# ADR: Edição de agente controlada por `?agent=<uuid>`

## Contexto
O modal de edição em Propriedades → Agentes abre por estado local e não deixa rastro na URL. O PRD pede recarregar, compartilhar e navegar pelo histórico, convivendo com os filtros `q`, `scope`, `tag`, `match` e `untagged`, que já estão na query. O produto já abre cards pela URL com `?card=<key>`.

## Decisão
A edição fica no parâmetro `agent=<uuid>` da rota `/projects/:projectId/settings/agents`, montado por `agentEditPath(projectId, agentId, search?)` em `routes/paths.ts`. Só o modo de edição vai para a URL. Criar e duplicar continuam em estado local.

## Consequências
- Filtros e edição convivem na mesma query, e os filtros nunca apagam `agent`.
- Trocar de projeto limpa a edição sem código novo, porque `switchProjectPath` descarta a query.
- Não há rota nova e a listagem continua montada enquanto o modal abre e fecha.
- A URL vira um contrato público, documentado nos UCs/USs de Agentes.

## Alternativas
- **`/settings/agents/:agentId`:** exige rota nova, pode remontar a página e destoa de `?card=`.
- **Fragmento `#agent=`:** fica fora de `useSearchParams` e do padrão do produto.