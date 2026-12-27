# ADR: project_total para separar projeto sem ideias de filtro sem resultado

## Contexto
O RF-14 exige a mensagem de boas-vindas atual só quando o projeto não tem ideias, mesmo com filtros no link. O RF-15 exige *Nenhuma ideia encontrada* e **Limpar filtros** quando há ideias, mas nenhuma atende aos filtros. Só com `total`, uma lista filtrada vazia não diz qual dos dois casos é. Finalizados resolve isso com um endpoint de opções (`/cards/archived/filters`), que o Discover não tem.

## Decisão
- `IdeaPage.project_total` conta as ideias de produto do projeto, sem situação nem busca.
- `total` e `project_total` saem de uma única contagem sobre as ideias do projeto (`count(*)` e `sum(case when <filtros> then 1 else 0 end)`), que funciona no SQLite e no Postgres.
- A tela mostra:
  - boas-vindas quando `project_total = 0`;
  - o estado de filtro sem resultado quando `project_total > 0` e a lista vem vazia.

## Consequências
- Lista, total e estado vazio vêm da mesma resposta e da mesma leitura, sem divergência momentânea.
- Nenhuma chave de cache nova entra na matriz de invalidação.
- O campo também chega aos assistentes, que passam a saber quando os filtros excluíram tudo.

## Alternativas
- Consulta extra do cliente (`limit=1` sem filtros) quando a lista vem vazia: não muda o contrato, mas traz uma ida e volta extra, uma chave de cache a mais e duas respostas que podem divergir.
- Endpoint próprio de opções, como em Finalizados: uma rota nova para um único número.
- Booleano `has_ideas`: equivalente para a tela, menos informativo para os assistentes.