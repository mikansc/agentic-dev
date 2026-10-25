# ADR-0003: Arquivamento de entregas e ponto único de permissões

**Status**: Proposed | **Date**: 2026-10-24 | **Feature**: [004-archive-delete-deliveries](spec.md)

> **Nota (2026-10-25)**: Desarquivamento e `delivery.unarchive` revogados pelo [ADR-0005](../007-editable-delivery-phases/adr-0005-editable-delivery-phases.md). Arquivar passa a ser permanente e grava um snapshot imutável do relatório.

## Context

As entregas acumulam no projeto e não há como tirá-las da lista sem perder o histórico. A exclusão definitiva precisa ficar restrita a administradores, mas a plataforma não tem usuários nem papéis. Hoje existe só um login de basic auth compartilhado, e opcional. A constituição exige ADR para mudança de schema.

## Decision

1. **Schema** (migração `0003`):
   - `deliveries` ganha `archived_at`, `archived_by` e `archive_reason`, que são todos nulos ou todos preenchidos.
   - Duas tabelas novas: `delivery_archive_events` (histórico de arquivar e desarquivar) e `delivery_deletions` (rastro de exclusão, sem FK para a entrega).
   - Detalhes em [data-model.md](data-model.md).
2. **Somente leitura**: a regra fica em uma guarda de serviço, chamada por toda mutação de entrega ou card (`409 delivery_archived`), e não só na interface.
3. **Identidade**: o usuário atual é o login da basic auth. Sem auth, é `AGENTIC_LOCAL_USERNAME`.
4. **Permissões**:
   - Rotas e frontend só perguntam por permissões nomeadas (`delivery.delete`, `delivery.unarchive`), por `require(...)` e `GET /me`.
   - `permissions_for(user)` é a única regra de concessão. Hoje é "todas, se o nome está em `AGENTIC_ADMIN_USERS`; nenhuma, caso contrário".
5. **Exclusão** é física, com cascade explícito, e grava um `DeliveryDeletion`.
6. **Protocolo**:
   - Nenhuma mudança no protocolo do runner.
   - No canal de clientes, `DELIVERY_UPDATED` ganha `archived` e surge `DELIVERY_DELETED`.

## Consequences

- A RBAC futura troca o corpo de `permissions_for` e adiciona as tabelas de papéis. Rotas, guardas e componentes não mudam.
- Com o login único de hoje, "admin" é na prática um liga/desliga da implantação. Todos os registros de autor terão o mesmo nome até existirem usuários distintos.
- `AGENTIC_ADMIN_USERS` vazio desliga exclusão e desarquivamento para todos. É o padrão seguro, mas precisa ser documentado no README e no `render.yaml`.
- A exclusão é irreversível. O único rastro é `delivery_deletions`, sem conteúdo.
- O arquivamento não mexe em `task_cards.is_archived`. Os dois conceitos continuam separados: o card arquivado em Production e a entrega arquivada.
