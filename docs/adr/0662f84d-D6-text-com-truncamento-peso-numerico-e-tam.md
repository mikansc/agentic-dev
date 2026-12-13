# ADR: Extensões de Text

## Contexto
A Home usa um `NameText` local com truncamento e peso 600; o Runner usa `strong` com 14px. O `Text` atual só oferece tamanhos `xs`, `sm` e `md`, sem truncamento nem peso.

## Decisão
Adicionar `$truncate`, `$weight` numérico (`400|500|600|700`) e `$size='base'`. O peso não é aplicado quando omitido, para não sobrescrever o estilo herdado. `Text` continua `span`, mas aceita `as='strong'`.

## Consequências
As duas páginas usam o mesmo primitivo; a tipografia continua vindo de `theme.fontSize`. `$clamp` e `$truncate` têm semânticas distintas e documentadas.

## Alternativas
- Peso por chave de token: exigiria nova escala; rejeitado.
- `$weight` como string livre: perde validação de valores; rejeitado.
- Criar `NameText`: primitivo especulativo; rejeitado.