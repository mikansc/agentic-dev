# ADR: Listagem paginada de cards arquivados do projeto

## Contexto
Hoje, cards arquivados só aparecem na aba Tarefas do épico. Os avulsos arquivados não aparecem em lugar nenhum. `GET /projects/{id}/board` filtra um quadro, aplica `active_card_filter()` (que esconde épicos arquivados) e não pagina. O RF-16 pede paginação no padrão de `GET /projects/{id}/ideas`, com total e itens compatíveis com `TaskCard`.

## Decisão
Criar `GET /api/v1/projects/{project_id}/cards/archived`, com os parâmetros:
- `q`, `from`, `to` e `tz`;
- `epic_id` (UUID ou `none`) e `requested_by_id` (UUID ou `none`);
- `limit` (1–100, padrão 30) e `offset` (≥ 0).

A resposta é `ArchivedCardPage { items: TaskCardRead[], total: int, next_offset: int | null }`.
- Filtro base: `project_id` + `is_archived`, em todos os quadros e épicos.
- Ordem: `archived_at DESC, id DESC`.
- Filtros, contagem e paginação rodam no SQL.
- Projeto inexistente: 404. Parâmetros inválidos: 422.
- Acesso: o mesmo das leituras de cards, para qualquer usuário autenticado.

## Consequências
- O drawer abre com o item da lista, sem outro GET.
- Cada página custa duas consultas: os itens, com `limit + 1`, e o `count`.
- Um card arquivado entre duas páginas desloca o offset e pode repetir um item. O cliente resolve removendo repetidos por `id`.
- A ordem depende de todo arquivamento preencher `archived_at`, o que `orchestrator.archive_card` garante.

## Alternativas
- Estender `GET /board` com uma opção sem quadro: mudaria o sentido de uma rota usada pelo Kanban e pelo servidor MCP.
- Paginação por cursor: não seria afetada por inserções, mas foge do padrão exigido pelo RF-16.
- Resumo enxuto no lugar de `TaskCardRead`: payload menor, mas um GET por card ao abrir o drawer.