# ADR: Corpo da issue na resposta da lista

## Contexto

A importação precisa do corpo da issue, e a busca do GitHub já o devolve em cada resultado.

## Decisão

Incluir `body` em cada item da lista, com páginas de 30 itens.

## Consequências

Importar não faz chamada nova e não falha. As páginas ficam maiores, e o corpo reflete o momento da busca.

## Alternativas

- Rota de leitura da issue ao importar: páginas leves e corpo atual, com uma chamada e um erro a mais no fluxo.