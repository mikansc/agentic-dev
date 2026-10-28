# Quickstart: validar reiniciar/parar agente no card

**Feature**: 016-agent-run-retry-stop

## Pré-requisitos

- Backend com a migração `0009_card_resume_step` aplicada (`cd backend && uv run alembic upgrade head`).
- Runner atualizado (protocolo 3) conectado ao projeto; um runner antigo deve ser recusado com "Runner outdated".
- Um projeto com três agentes no catálogo (`A`, `B`, `C`) e a coluna `doing` com a cadeia `A → B → C`, `B` e `C` com "encadear com o anterior". Para provocar falhas, use em `B` um `command` que falha (ex.: `exit 1`) e depois troque pelo comando real.

Contratos: [card-steps-api.md](contracts/card-steps-api.md), [mcp-tools.md](contracts/mcp-tools.md), [ui-card-chain.md](contracts/ui-card-chain.md). Regras: [data-model.md](data-model.md).

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_card_chain.py tests/test_card_step_actions.py tests/test_websocket_protocol.py tests/test_migrations.py && uv run mypy app
cd runner && uv run pytest tests/test_executor.py tests/test_client.py
cd mcp-server && uv run pytest
cd frontend && npm run typecheck && npm test -- CardChain useWebSocket AgentRunList
```

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Mover um card para `doing` com `B` falhando. | `A` sucesso, `B` falhou, `C` "Não executado". Ícone "Reiniciar agente" em `A` e `B`; nenhum em `C`. |
| 2 | Corrigir o comando de `B` no catálogo e clicar "Reiniciar agente" em `B`. | `A` não roda de novo; novo job com `B` e `C`; "Entrada recebida do passo anterior" de `B` = resposta de `A`; `B` mostra a versão nova; histórico mantém o job anterior. (US1, US3) |
| 3 | Com `auto_advance` ligado em `doing`, repetir o cenário 2. | Ao terminar `C`, o card vai para `review`. |
| 4 | Durante a execução de `B`, clicar "Parar agente". | Em até ~5 s `B` fica "Cancelado", `C` "Não executado", card `cancelled`; o ícone de `B` vira "Reiniciar agente". (US2) |
| 5 | Desligar o runner e clicar "Reiniciar agente" em `B`. | Card `queued` com a nota "retoma a partir de B". Ligar o runner: o job começa em `B`. (FR-014) |
| 6 | Com o card na fila (cenário 5), remover `B` da cadeia antes de ligar o runner. | No despacho o card vai para `failed` com mensagem orientando "Tentar novamente". |
| 7 | Abrir o card em duas abas; reordenar a cadeia em uma e clicar "Reiniciar" na outra. | Erro "A cadeia da coluna mudou…"; a lista se atualiza. |
| 8 | Duplo clique rápido em "Reiniciar agente". | Um único job novo. |
| 9 | Coluna com um único agente que falhou → "Reiniciar agente". | Reexecuta. (FR-011) |
| 10 | "Tentar novamente" e "Cancelar" do card. | Comportamento anterior: cadeia inteira / cancela tudo. (FR-015) |

## MCP

1. `get_card_chain(card_id)` no card do cenário 1 → `B` com `can_restart: true`, `C` com `restart_blocked_reason: "previous_step_not_done"`.
2. `restart_card_agent(card_id, 2, <id de C>)` → `conflito/previous_step_not_done`.
3. `restart_card_agent(card_id, 1, <id de B>)` → card `running` (ou `queued`).
4. Durante `B`: `stop_card_agent(card_id, 2, <id de C>)` → `conflito/agent_not_running`; `stop_card_agent(card_id, 1, <id de B>)` → card `cancelled`.
5. Com token `read`: `restart_card_agent` → `sem_permissao`.
