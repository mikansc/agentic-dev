# ADR-0016: Múltiplos quadros Kanban por projeto com colunas configuráveis

**Status**: Accepted | **Date**: 2026-10-29 | **Feature**: [026-multiple-kanban-boards](spec.md)

## Context

Hoje cada projeto tem um único Kanban com 6 colunas fixas (enum `KanbanColumn`), com os agentes em `pipeline_steps` (escopo `column`) e o auto-avanço em `column_configs`. Os times querem fluxos diferentes no mesmo projeto, por exemplo um quadro manual e um quadro speckit, cada um com colunas e agentes próprios. A constituição (Princípio II) fixa as 6 colunas, e a seção Governance exige ADR para mudanças de schema e de protocolo do runner.

## Decision

1. **Schema** (migração `0013_kanban_boards`, detalhes em [data-model.md](data-model.md) e [research.md](research.md) R19):
   - Tabelas `kanban_boards` (prefixo imutável, padrão único por índice parcial, `next_card_number`, `columns_version`) e `board_columns` (chave imutável, `role` initial/final/free, auto-avanço, remoção lógica).
   - `column_configs` é removida.
   - `board_id` entra em `task_cards`, `pipeline_steps` (escopo coluna), `agent_runs` e `agent_run_logs`. A coluna é referenciada pelo par quadro + chave.
   - `task_cards.number` é sequencial por quadro e forma a chave `PREFIXO-N`, que é derivada e não armazenada.
   - As chaves de coluna passam de enum para VARCHAR(40). As 6 chaves padrão são mantidas e as novas seguem o formato `c_<8hex>`.
2. **Colunas fixas**: a inicial (Backlog) e a final (Production) não podem ser removidas nem movidas. As regras antes ligadas a `BACKLOG` e `PRODUCTION` passam a usar o `role`.
3. **Quadro padrão**: há exatamente um por projeto. Ele recebe os cards de entregas, e a troca não move cards.
4. **Protocolo do runner**: em `JOB_DISPATCH`, `column` vira `str` e entram os campos opcionais `column_name` e `board_name`. A mudança é compatível com runners antigos ([contracts/runner-protocol.md](contracts/runner-protocol.md)).
5. **API e MCP**: há endpoints por quadro, e o pipeline do projeto perde `columns`. O MCP ganha `list_boards` e `board_id` opcional, e aceita a chave do card com `project_id` ([contracts/](contracts/)).
6. **Constituição**: o Princípio II é emendado na versão 1.4.0, com a redação de [research.md](research.md) R20.

## Consequences

- **Quebra de API**: `PUT /projects/{id}/pipeline` deixa de aceitar `columns`, e `PUT /projects/{id}/columns/{c}/auto-advance` é removido. Os únicos clientes (frontend e MCP) são atualizados juntos.
- **Downgrade com perda**: o `downgrade` mantém só o quadro padrão. Quadros extras, seus cards e as colunas `c_…` são descartados.
- **`ensure_pull_request`** continua preso à chave `review`. Colunas novas não têm ações embutidas até uma feature futura.
- **Coordenação de migração**: se outra feature criar a revisão `0013` antes, esta é renumerada.
