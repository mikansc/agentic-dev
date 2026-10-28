# ADR-0010: Cards avulsos (vínculo opcional com Entrega)

**Status**: Accepted | **Date**: 2026-10-27 | **Feature**: [014-standalone-cards](spec.md)

## Contexto

Todo card do Kanban pertence obrigatoriamente a uma Entrega (`task_cards.delivery_id NOT NULL`) e nasce da fase Lista de Tarefas (ou, via MCP, dentro de uma Entrega ativa). Trabalhos pequenos exigem abrir uma Entrega e percorrer as fases de refinamento. A spec 014 pede cards cadastrados direto no Kanban, com Entrega opcional e editáveis no Backlog.

A seção Governance da constituição exige ADR para mudança de esquema do banco e do protocolo do runner; os Princípios II e III assumem que todo card tem Entrega.

## Decisão

1. **Esquema**: `task_cards.delivery_id` passa a ser nullable (migração `0008`), mantendo a FK com `ON DELETE CASCADE`. `NULL` = card avulso.
2. **Posição** na coluna calculada por projeto (antes, por Entrega).
3. **Protocolo do runner**: `JOB_DISPATCH.delivery_id` passa a `UUID | null`. Compatível com runners existentes (não leem o campo em jobs de card).
4. **Novo evento** cloud → browser `CARD_DELETED`.
5. **Mutação de cards** (editar, (des)vincular, excluir) só no Backlog, sem execução em andamento ou em fila, e com a Entrega (se houver) ativa; exclusão definitiva.
6. **Permissão**: as novas operações seguem a regra de criar e mover cards (usuário autenticado; tokens `write`). Exclusão de card **não** exige `delivery.delete`.
7. **Constituição** 1.1.0 → 1.2.0 (emendada em 2026-10-27): Princípio II passa a admitir cards sem Entrega; Princípio III deixa explícito que a Lista de Tarefas não é a única origem de cards.

## Consequências

- Cards já existentes permanecem vinculados; nenhum dado migrado.
- Arquivar/excluir Entrega continua afetando só os cards vinculados a ela no momento.
- Relatório e histórico de Entrega refletem o vínculo atual: um card desvinculado sai do relatório.
- Cards avulsos arquivados não têm tela própria; consultáveis por API/MCP (`board?standalone&include_archived`).
- Downgrade da migração apaga cards avulsos.
- A tool MCP `create_card` muda de assinatura (passa a exigir `project_id`; `delivery_id` vira opcional).

## Alternativas rejeitadas

- **Entrega técnica oculta "Avulsos"** por projeto: sem migração, mas contaminaria listas, relatórios e o congelamento de fases (projeto sempre teria Entrega ativa).
- **Tabela separada** para avulsos: duplicaria orquestração e UI.
- **Exclusão lógica** de cards: rejeitada na descoberta; o card só é excluível enquanto parado no Backlog.
- **Exclusão restrita a admin**: rejeitada na descoberta; revisável quando o RBAC chegar.
