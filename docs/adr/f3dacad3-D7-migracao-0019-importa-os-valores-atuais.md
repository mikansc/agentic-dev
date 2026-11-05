# ADR: Migração de Agent.model para o catálogo

## Contexto

Instâncias existentes têm valores livres em `agents.model`, que não podem se perder.

## Decisão

A migração `0019` cria uma entrada para cada valor distinto e não vazio, depois de `strip()`, vincula os agentes por `model_id` e remove a coluna. O `downgrade` recria a coluna a partir do identificador.

## Consequências

Nenhuma configuração se perde na ida. Na volta, títulos e entradas sem vínculo são perdidos. Valores que hoje não têm efeito podem passar a falhar, tema de D10.

## Alternativas

- Normalizar valores parecidos: exigiria adivinhar a intenção.
- Manter a coluna antiga: duas fontes de verdade.