# ADR: API REST do catálogo de modelos

## Contexto

O catálogo é lido por todos os usuários e alterado só por quem tem `settings.manage`. Os modais precisam conhecer o impacto antes de agir.

## Decisão

Expor a coleção em `/api/v1/models`, com leitura aberta a usuários autenticados e escrita restrita. `GET /models/{id}/usage` fornece o impacto, e `DELETE` aceita `confirm_title` no corpo.

## Consequências

A permissão fica imposta na API. A mudança de identificador não exige confirmação em chamadas diretas.

## Alternativas

- Rotas sob `/settings`: misturam um recurso único com uma coleção.
- Confirmação obrigatória na API para o identificador: vai além do que o PRD pede.