# ADR: PlainList como módulo próprio

## Contexto
O repositório repete resets de lista (`list-style: none`, `margin: 0`, `padding: 0`, gaps e divisores) em páginas e componentes. O `data-display.tsx` concentra primitivos de apresentação de dados, não resets genéricos de layout.

## Decisão
Criar `list.tsx` com `PlainList` semântico e as props `$gap`, `$divided`, `$bordered`, `$inline`, `$bullets` e `$maxHeight`. `$divided` só separa itens; padding e espaçamento interno são responsabilidade do item. Exportar pelo barrel e cobrir o contrato em teste dedicado.

## Consequências
O barrel ganha um módulo e um grupo, com atualização de contagem e documentação. O primitivo fica reutilizável pelo #217 e centraliza o reset. O consumo no Runner precisa de `Stack as='li'` para o espaçamento interno.

## Alternativas
- Estender `data-display.tsx`: reduz módulos, mas mistura responsabilidades; rejeitado.
- `List` genérico com `$layout`: API grande e especulativa; rejeitado.
- `$divided` com padding embutido: afetaria a Home, que já tem padding próprio; rejeitado.