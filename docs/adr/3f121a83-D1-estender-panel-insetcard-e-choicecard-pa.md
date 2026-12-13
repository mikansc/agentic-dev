# ADR: Extensão de `Panel` e `InsetCard` em `ui/layout.tsx`

## Contexto
Mais de 15 componentes em `frontend/src/components/` definem superfícies locais de card interno ou linha de lista (`styled.li`, `styled.article`, `styled.section`) variando apenas direção (`column` vs `row`), padding (`space(2)` vs `space(3)`), raio (`sm` vs `md`) e fundo (`surface` vs `surfaceRaised`). `Panel` e `InsetCard` já existem em `ui/layout.tsx` e são consumidos por `frontend/src/pages/`.

## Decisão
Estender `Panel` e `InsetCard` de forma puramente aditiva com props transient (`$*`) mapeadas exclusivamente para tokens do `theme` (`space`, `radii`, `colors`), mantendo os valores padrão idênticos aos atuais:
- `Panel`: adicionar `$padding?: number` e `$radius?: 'sm' | 'md'`.
- `InsetCard`: adicionar `$row?: boolean`, `$gap?: number`, `$padding?: number`, `$radius?: 'sm' | 'md'` e `$surface?: 'surface' | 'surfaceRaised'`.
- `ChoiceCard` (`ui/form.tsx`): acrescentar `text-decoration: none` na base para uso com `as={Link}`.

## Consequências
- Positivas: elimina dezenas de containers locais duplicados sem quebrar nenhuma página existente; restringe variações aos tokens oficiais de `theme`.
- Negativas: `InsetCard` passa a concentrar variações de card em linha e em coluna; futuras props devem passar por critério de recorrência para evitar um componente "faz-tudo".

## Alternativas
1. Criar um novo primitivo `ItemCard` distinto de `InsetCard`: descartada por duplicar quase todo o CSS de `InsetCard` e contrariar a decisão já aprovada no PRD.
2. Aceitar strings CSS livres em `$padding`/`$radius`: descartada para evitar o retorno de valores `px` hardcoded nos consumidores.