# ADR-0005: Fases de entrega configuráveis, arquivamento permanente e snapshot do relatório

**Status**: Substituído | **Date**: 2026-10-25 | **Feature**: [007-editable-delivery-phases](spec.md)

> Substituído pela feature 029 (ADR-0019: [specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md](../029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md)).

## Context

As fases de entrega são um enum fixo (`DeliveryPhase`) e não servem a todos os times. Torná-las editáveis cria dois riscos:

- entregas em andamento ficarem numa fase que deixou de existir;
- relatórios de entregas arquivadas mudarem de sentido quando uma fase é renomeada ou removida.

A constituição (Princípio III) descreve as 5 fases como ciclo fixo. Ela também exige ADR para mudanças de schema e de protocolo do runner.

## Decision

1. **Schema** (migração `0004`):
   - Tabela `delivery_phases` (`project_id`, `key` imutável, `name`, `position`), com seed das 5 fases atuais em cada projeto.
   - `projects.phases_version`.
   - `deliveries.report_snapshot` (JSON/JSONB).
   - As colunas de fase existentes continuam `VARCHAR` e guardam o key. Nenhum dado é reescrito.
   - Detalhes em [data-model.md](data-model.md).
2. **Fases fixas**: `task_breakdown` e `execution` podem ser renomeadas, mas não removidas nem movidas, e são sempre as duas últimas.
3. **Edição só sem entregas ativas**, com lock da linha do projeto, compartilhado com a criação de entrega, e controle por `phases_version`.
4. **Arquivamento permanente**:
   - `unarchive` responde sempre `409 delivery_archive_permanent`.
   - A permissão `delivery.unarchive` deixa de existir.
   - Os eventos antigos de desarquivamento ficam no histórico.
5. **Snapshot**:
   - No arquivamento, na mesma transação, grava-se o `DeliveryReport` completo em `report_snapshot`, com `schema_version`, `generated_at` e `backfilled`.
   - O relatório de entregas arquivadas é servido a partir dele.
   - Ele é imutável e só desaparece com a exclusão da entrega.
   - Entregas já arquivadas recebem o snapshot por um backfill idempotente na subida do app.
6. **Protocolo do runner**: em `STAGE_DISPATCH`, `phase` continua sendo o key, entra o campo opcional `phase_name`, e `context` passa a ser indexado por nome. A mudança é compatível com runners antigos.
7. **Constituição**: o Princípio III foi emendado na versão 1.1.0 (2026-10-25), com a redação de [research.md](research.md) R11.

## Consequences

- **Transição obrigatória**: um time precisa arquivar (permanentemente) ou excluir todas as entregas ativas para mudar as fases. A interface deixa isso explícito.
- **Desarquivar acabou**: o comportamento da feature 004 é revertido. Uma entrega arquivada por engano só pode ser recriada.
- **Snapshot duplica dados**: o snapshot repete dados que também estão nas tabelas normalizadas. O crescimento é de um documento por entrega arquivada, aceitável.
- **Evolução do formato**: novas versões do `DeliveryReport` precisam de um adaptador de leitura para `schema_version` antigos. Snapshots nunca são migrados.
- **Keys órfãos**: dados de fases removidas ficam com keys que não existem mais na configuração. Só são lidos via snapshot.
- **RBAC**: a RBAC futura pode restringir a edição de fases a uma permissão nomeada (`project.phases.edit`) sem mudar o contrato.
