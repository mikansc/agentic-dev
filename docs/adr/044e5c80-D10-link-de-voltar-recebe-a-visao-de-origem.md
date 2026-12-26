# ADR: Visão de origem no estado do histórico para o link de voltar da ideia

## Contexto
`IdeaHeader` aponta sempre para o Discover sem filtros. O RF-12 pede que o link de voltar devolva a pessoa à visão filtrada de onde veio. Quando a ideia foi aberta por outro caminho (épico, aviso de revisão, link colado), o link deve levar a todas as ideias. A visão já fica no link do Discover (`status`, `q`).

## Decisão
- A lista (`Link`) e o registro de ideia (`navigate`) enviam `state: { discoverSearch: location.search }`.
- `discoverBackPath(projectId, state)`, em `routes/paths.ts`, monta o caminho do Discover com essa busca quando ela é um texto que começa com `?`. Caso contrário, devolve o Discover sem filtros. `useIdeaFilters` valida o conteúdo ao chegar.
- `IdeaHeader` e o *Voltar às ideias* da ideia não encontrada usam o helper.
- A ida e volta entre conversa e revisão repassa o estado.

## Consequências
- Entradas por outro caminho chegam sem estado e voltam a todas as ideias, como pede o PRD.
- O botão Voltar do navegador já funciona, porque o Discover anterior tem os filtros no link.
- Recarregar a página da ideia mantém o estado do histórico.
- Uma ideia aberta em nova aba perde o estado, e o voltar leva a todas as ideias.
- Toda navegação nova entre páginas da ideia precisa repassar o estado.

## Alternativas
- Parâmetro no endereço da ideia: sobrevive a uma nova aba, mas o link compartilhado da ideia levaria os filtros de quem compartilhou, e todas as rotas da ideia teriam de repassá-lo.
- `sessionStorage` com a última visão: o voltar levaria à visão filtrada mesmo vindo de outro caminho.