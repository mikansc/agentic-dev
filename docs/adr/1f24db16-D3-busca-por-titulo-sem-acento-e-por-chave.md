# ADR: Busca sem acento igual nos dois bancos, sem extensão do Postgres

## Contexto
O RF-08 pede busca por título e por chave, ignorando maiúsculas e acentos. A produção roda em Postgres (Neon) e a suíte padrão em SQLite. No SQLite, `lower()` só trata ASCII e não existe `unaccent`. O projeto não usa nenhuma extensão do Postgres.

## Decisão
- Remover os acentos e dobrar maiúsculas ASCII com um mapa único (letras latinas acentuadas e A–Z), aplicado ao termo em Python e à coluna `title` no SQL (`replace()` aninhados gerados do mapa, sem `lower()`).
- Casar o título com `contains(..., autoescape=True)`.
- Casar a chave só por igualdade de prefixo e número, quando o termo inteiro tem forma de chave. A regex `CARD_KEY` passa a ser compartilhada com `get_card_by_key`.

## Consequências
- A busca se comporta igual nos dois bancos e é testável na suíte padrão, sem migração nem permissão para extensão.
- Letras fora do mapa só casam exatamente.
- A busca por título não usa índice e custa CPU por linha, sobre um conjunto já restrito ao projeto e aos arquivados.

## Alternativas
- `unaccent`, com migração `CREATE EXTENSION` e uma função substituta no SQLite: a suíte e a produção se comportariam de forma diferente, e a DDL exige privilégio.
- Coluna normalizada `title_search`: migração, backfill e sincronia a cada edição. Permitiria um índice trigram, desnecessário no volume atual.
- Casar a chave por trecho: viraria um filtro por quadro disfarçado, fora de escopo, e traria ruído.