# ADR-0017: Handoff estruturado entre colunas do Kanban

**Status**: Accepted | **Date**: 2026-10-30 | **Feature**: [027-kanban-column-handoff](spec.md)

## Context

A saída de um agente só chega ao agente seguinte dentro da mesma coluna (`chain_previous`). Entre colunas, nada é passado: o agente de review não recebe o que o agente de doing decidiu, deixou de fora ou viu como risco. O `AgentRun.output` é gravado, mas nunca entra no prompt de outra coluna, e o PR é criado com o `title` e o `description` originais do card. A seção Governance da constituição exige ADR para mudanças de schema e de protocolo do runner, e esta feature mexe nos dois.

## Decision

1. **Configuração por coluna**: `board_columns` ganha `handoff_produces` e `handoff_consumes` (default `false`; a migração não liga nada). A coluna `initial` não pode ter nenhum dos dois. `produces` exige ≥ 1 agente, e a regra vale tanto ao salvar colunas quanto ao salvar o pipeline.
2. **Formato**: o último agente de uma coluna produtora termina com `<handoff>{json}</handoff>`. O JSON tem `summary` (string não vazia) e `decisions`, `pending` e `risks` (listas de strings), todos obrigatórios. Vale o último bloco, e as chaves extras são descartadas.
3. **Validação dupla**: o runner extrai e valida, e um bloco inválido falha o passo, logo a coluna. O backend revalida com Pydantic antes de gravar.
4. **Schema** (migração `0014_card_handoffs`, detalhes em [data-model.md](data-model.md)):
   - **Tabela nova**: `card_handoffs`, com versões imutáveis por `(card_id, column_key)`, origem `agent|human`, `agent_run_id` e `edited_by`.
   - **`agent_runs`**: ganha `produced_handoff` (JSON) e `consumed_handoff_id` (referência sem FK, para evitar o ciclo com `card_handoffs.agent_run_id`).
   - **Momento da gravação**: a versão do agente só é criada no `JOB_FINISHED` com sucesso. Falha e cancelamento não gravam nem apagam nada.
5. **Consumo**: uma coluna consumidora recebe só a versão mais recente da última coluna que gravou handoff para o card, excluída a própria coluna. Ela entra apenas no prompt do passo 0. Sem handoff, o backend não envia o job e marca o card como `failed` (`Handoff indisponível`). A checagem fica no único ponto de envio (`_dispatch_card_job`), e o retry e o restart leem a versão do momento.
6. **Protocolo v5**:
   - `JOB_DISPATCH` ganha `produce_handoff: bool` e `handoff: {column_key, column_name, version, content} | null`.
   - `AGENT_RUN_FINISHED` ganha `handoff: object | null`.
   - Runners com protocolo < 5 são recusados.
   - O v5 é aplicado sobre o v4 atual ([contracts/runner-protocol.md](contracts/runner-protocol.md)).
7. **Edição humana**: `POST /cards/{id}/handoffs` cria uma versão `human`, recusada (409) com o card em execução. O MCP ganha `get_card_handoff` e `update_card_handoff`.
8. **PR writer**: o PR writer é um preset de agente criado sob demanda no projeto (`can_write`, para poder usar `gh pr edit`). A UI o oferece ao ligar o consumo na coluna `review`. O runner não ganha nenhuma action nova.

## Consequences

- **Quebra para runners**: todos precisam atualizar para o v5, mesmo em projetos sem handoff ligado. Esse é o mesmo custo dos bumps anteriores, e o release notes avisa.
- **Colunas produtoras ficam mais rígidas**: um agente que não emite o bloco falha a coluna. Isso é intencional (decisão de produto), e a mensagem `Invalid handoff: <motivo>` aponta o que corrigir no prompt.
- **Consumidoras exigem um handoff anterior**: arrastar um card direto do Backlog para uma consumidora o deixa em `failed` até alguém criar um handoff à mão ou rodar a produtora.
- **Prompt maior no passo 0**: o tamanho é limitado por `MAX_CHAIN_CHARS`, com o aviso `handoff_truncated`.
- **Dependências entre features**: a 027 entra antes da 025 (decisão de 2026-10-30). A 025 precisa renumerar para o protocolo v6 e a migração `0015`, já que a `0013` foi usada pela 026 e a `0014` por esta feature.
- **Downgrade**: remove `card_handoffs` e as colunas novas, e os handoffs se perdem. Os `AgentRun.output` continuam com o texto original.
