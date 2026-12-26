# ADR: Busca sem acentos e maiúsculas compartilhada entre Finalizados e ideias

## Contexto
A busca de Finalizados (ADR `1f24db16-D3`):
- remove acentos e maiúsculas com um mapa único, aplicado ao termo em Python e à coluna com `replace()` aninhados;
- compara com `contains(..., autoescape=True)`.

Essa lógica está em `backend/app/services/archived_cards.py` e só funciona com `TaskCard.title`. A busca de ideias precisa das mesmas regras (RF-05, RNF-06).

## Decisão
- Criar `backend/app/services/text_search.py` com:
  - o mapa e `normalize_search_text(text)`;
  - `folded(column)`;
  - `contains_folded(column, term)`.
- `archived_cards.py` passa a importar desse módulo, sem mudar comportamento.
- `discover.list_ideas` aplica a busca a `DiscoverIdea.title`.

## Consequências
- As regras ficam iguais nas duas telas e nos assistentes, e uma correção vale para todas.
- No módulo de Finalizados só mudam os imports. `backend/tests/test_archived_cards.py` serve de guarda.
- Letras fora do mapa continuam sendo encontradas só quando escritas exatamente iguais, e a busca não usa índice.

## Alternativas
- Copiar a lógica para `discover.py`: não toca Finalizados, mas os dois mapas podem divergir.
- `unaccent`, ou coluna normalizada com índice trigram: rejeitados no ADR `1f24db16-D3` (exigem extensão e migração, e os testes passariam a se comportar diferente da produção).