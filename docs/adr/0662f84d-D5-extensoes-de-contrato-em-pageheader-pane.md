# ADR: Extensões de contrato de layout

## Contexto
Home, Login, Users e Runner reimplementam cabeçalhos, painéis, células flexíveis e o título de página com styled locais. O `PageHeader` já existe, mas não tem borda nem alinhamento configurável; o `Panel` não permite centralizar conteúdo nem largura; `Row`/`Stack` não controlam `min-width`.

## Decisão
Adicionar `$bordered` e `$align` ao `PageHeader`; `$align` e `$width` ao `Panel`; `$minWidth` a `Row`/`Stack`; e exportar `PageTitle`. `$align` no `Panel` implica flex-column. `$width` e `$minWidth` aceitam número como px e string como valor CSS.

## Consequências
Home e Login passam a compor com primitivos; o card do Login muda de padding/raio, aceito como ajuste visual. `PageTitle` fica reutilizável pelo #217. Os testes de layout crescem.

## Alternativas
- Criar `CenteredScreen`/`PageSection`: primitivos especulativos; rejeitado.
- Adicionar `$padding`/`$radius` ao `Panel`: sem uso além do Login; rejeitado.
- Manter styled locais: viola RF-01; rejeitado.