# ADR-0014: Descrição de fase, reordenação e bloqueio só estrutural

**Status**: Substituído | **Data**: 2026-10-29 | **Feature**: [023-phase-cards-autosave](spec.md) | **Substitui em parte**: [ADR-0005](../007-editable-delivery-phases/adr-0005-editable-delivery-phases.md)

> Substituído pela feature 029 (ADR-0019: [specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md](../029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md)).

## Contexto

A aba "Fases da entrega" passa a ter cards reordenáveis, uma descrição curta por fase e salvamento automático. O ADR-0005 e o Princípio III da constituição (v1.2.0) definem duas regras que entram em conflito com isso:

- a configuração de fases não muda com entregas ativas;
- as fases existentes não podem ser reordenadas. Essa regra vinha apenas de um corte de escopo.

## Decisão

1. **Esquema**: `delivery_phases.description VARCHAR(80) NULL`, criado pela migração `0012`.
   - A migração faz o backfill das cinco chaves padrão quando `description IS NULL`.
   - Projetos novos já nascem com as descrições padrão.
2. **API**: `description` em `GET`/`PUT /projects/{id}/phases` e nas ferramentas MCP `get_phases`/`update_phases`.
   - No `PUT`, omitir a descrição de uma fase existente preserva o valor atual; `null` limpa.
3. **Reordenação**: as fases de refinamento podem ser reordenadas livremente. `task_breakdown` e `execution` continuam fixas no fim.
4. **Bloqueio**: com entregas ativas, só mudanças **estruturais** (sequência de chaves diferente: adicionar, remover, reordenar) são recusadas com `phases_locked`.
   - Renomear e editar a descrição são aceitos e atualizados no lugar.
   - A versão (`phases_version`) e o `PHASES_UPDATED` valem para os dois casos.
5. **Constituição**: Princípio III emendado (v1.3.0) com a regra acima.

## Consequências

- As entregas em andamento continuam na mesma fase, porque guardam a chave e passam a exibir o novo nome. Relatórios de entregas arquivadas não mudam, porque vêm da auditoria.
- Clientes antigos de `update_phases` que não conhecem `description` continuam funcionando sem apagar descrições.
- O frontend da aba grava cada ação na hora (fila serial de intenções; ver [research](research.md) R5). As abas Colunas do Kanban e Discover mantêm o "Salvar pipeline", que deixa de enviar os passos das fases.
