# ADR: Migração das páginas

## Contexto
Dez styled components locais reimplementam layout, superfícies, tipografia e estados em oito páginas. Os caps locais de largura já foram removidos no commit `2b8b35a`, e o shell aplica `PageContainer` de 1280px. Quatro componentes têm motivo estrutural para permanecer locais.

## Decisão
Substituir cada styled pelo primitivo correspondente, mantendo os itens C: `HeaderRow`, `RegistryRow`, `Layout`/`ChatColumn` e `Page`. Home e IdeaChat usam `Stack` sem `$maxWidth`/`$center`. Nenhum comportamento de navegação, abertura de card, fluxo de ideia, login ou status do runner muda.

## Consequências
`grep` por styled nas páginas retorna apenas os itens C. Há pequenos ajustes de espaçamento e de padding, aceitos e revisados. Os testes de página continuam asseverando roles, nomes e navegação, não tags internas.

## Alternativas
- Promover os itens C: fora de escopo e sem uso real; rejeitado.
- Reintroduzir caps locais: contraria o commit `2b8b35a`; rejeitado.
- Manter wrappers locais: não cumpre RF-01; rejeitado.