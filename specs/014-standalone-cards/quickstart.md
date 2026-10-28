# Quickstart: Cards Avulsos no Kanban

**Feature**: [spec.md](spec.md) | **Contratos**: [cards-api.md](contracts/cards-api.md), [mcp-tools.md](contracts/mcp-tools.md), [ui-cards.md](contracts/ui-cards.md) | **Modelo**: [data-model.md](data-model.md)

## Pré-requisitos

- Branch `014-standalone-cards`.
- Backend, frontend e runner rodando como no `README.md`; migração aplicada:

```bash
cd backend && uv run alembic upgrade head
```

- Projeto A com runner conectado e ao menos um agente configurado na coluna To Do.
- Uma Entrega ativa E1 e uma Entrega arquivada E2 em A.
- Um token de acesso `write` e outro `read` (para o MCP).

## Verificação automatizada

```bash
cd backend && uv run pytest && uv run mypy app
```

```bash
cd frontend && npm run typecheck && npm test
```

```bash
cd mcp-server && uv run pytest
```

Todos passam, incluindo os testes listados em research R14 e nos contratos.

## Verificação manual

1. **Migração preserva dados**: antes de migrar, anote os cards de E1. Depois, abra o Board: eles continuam lá, com o ícone de Entrega e o tooltip "Entrega: E1".
2. **Criar avulso (US1)**: no Board de A, clique em "+ Novo card", digite só o título e salve. O card aparece no fim do Backlog, sem ícone. Tente salvar com título só de espaços: não salva.
3. **Pipeline (US1)**: arraste o card avulso para To Do. Os agentes rodam, a branch `feature/<id>-<slug>` aparece no card e os logs chegam em tempo real no detalhe.
4. **Fila (US1)**: pare o runner, crie outro avulso e mova-o para To Do. O status fica `queued`. Inicie o runner: o job roda sozinho.
5. **Criar vinculado (US2)**: "+ Novo card" mostra no seletor "Nenhuma" e E1, mas não E2. Escolha E1 e salve. O card tem o ícone e aparece no relatório de E1.
6. **Editar e (des)vincular (US3)**: abra um card do Backlog. "Editar" e "Excluir" estão visíveis. Mude o título e vincule-o a E1: o ícone aparece. Edite de novo para "Nenhuma": o ícone some e o card sai do relatório de E1.
7. **Bloqueios (US3)**: abra um card em To Do, ou um card `queued`. Não há "Editar" nem "Excluir".
8. **Excluir (US3)**: em um card do Backlog, clique em "Excluir" e confirme. O card some do Board. Em outra aba aberta no mesmo Board, ele também some sem recarregar.
9. **Tempo real**: com duas abas no Board, criar ou editar numa aba aparece na outra em até 2 s.
10. **Entrega arquivada e excluída**: arquive E1. Os cards vinculados somem e os avulsos ficam. Exclua uma Entrega de teste: os avulsos continuam.
11. **MCP (US4)**: com o token `write`, use as tools assim:
    - `create_card(project_id=A, title="Via MCP")`: o card aparece avulso.
    - `update_card(card_id, delivery_id=E1)`: o card fica vinculado.
    - `update_card(card_id, unlink=true)`: o card volta a ser avulso.
    - `delete_card(card_id)`: é recusado com `validacao`.
    - `delete_card(card_id, confirm=true)`: o card é excluído.

    Com o token `read`, `create_card` é recusado por falta de permissão.
12. **Avulso arquivado (US4)**: leve um avulso até Production, deixando o deploy confirmado. Ele some do Board. `get_kanban_board(project_id=A, standalone=true, include_archived=true)` ainda o retorna.
