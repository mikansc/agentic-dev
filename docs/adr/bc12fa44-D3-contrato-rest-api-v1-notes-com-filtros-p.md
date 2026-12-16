# ADR: Contrato REST de /api/v1/notes, filtros e ordenação

## Contexto

O bloco de notas precisa atender simultaneamente a página global `/notes` (filtros por status e por projeto, incluindo notas sem projeto), o modal `ImportIdeasModal` do Discover (notas ativas do projeto atual + notas globais) e o servidor MCP (paginação `limit`/`offset`, CRUD sem exclusão definitiva). O repositório já estabelece padrões claros em `api/v1/discover.py` (`IdeaPage` com `items` e `next_offset`, ordenação por `updated_at DESC`) e `services/cards.py` (`PATCH` com `model_fields_set` e ações explícitas via `POST /.../<acao>`).

## Decisão

Publicar o router `notes` em `/api/v1/notes` com as operações:

- `GET /api/v1/notes` → `200 NotePage { items: list[NoteRead], next_offset: int | None }`
  - Query params: `status` (`active` | `archived`, opcional), `project_id` (UUID, opcional), `unassigned_only` (`bool = false`), `include_unassigned` (`bool = false`, válido apenas com `project_id`), `limit` (`1..100`, padrão `50`), `offset` (`>= 0`, padrão `0`).
  - Ordenação padrão (QA-04): `updated_at DESC, id DESC`.
- `GET /api/v1/notes/{note_id}` → `200 NoteRead`
- `POST /api/v1/notes` (`NoteCreate { text, project_id? }`) → `201 NoteRead`
- `PATCH /api/v1/notes/{note_id}` (`NoteUpdate { text?, project_id? }`, `extra="forbid"`) → `200 NoteRead` usando `model_fields_set` para distinguir `project_id` omitido de `project_id: null`.
- `POST /api/v1/notes/{note_id}/archive` → `200 NoteRead` (define `status=archived` e `archived_at=utcnow()`; idempotente se já arquivada, preservando `archived_at`).
- `POST /api/v1/notes/{note_id}/reopen` → `200 NoteRead` (define `status=active`, `archived_at=None` e atualiza `updated_at`; idempotente se já ativa).
- Nenhum endpoint `DELETE`.

## Consequências

- Todos os cenários de filtro (todas, só globais, só projeto X, projeto X + globais) são resolvidos em uma única consulta SQL com paginação exata, sem mesclagem no cliente.
- `NoteRead` inclui `id`, `user_id`, `project_id`, `text`, `status`, `created_at`, `updated_at` e `archived_at`.
- Reabrir ou editar uma nota traz o item para o topo da listagem, dando feedback imediato na UI e em `list_notes`.
- `archive` e `reopen` idempotentes toleram cliques duplicados e retentativas de clientes MCP sem gerar conflitos artificiais.

## Alternativas

- **Filtro via string especial `project_id=none`**: menos seguro de tipar com UUID no FastAPI/OpenAPI do que parâmetros booleanos explícitos (`unassigned_only`, `include_unassigned`).
- **`status` no `PATCH` em vez de `/archive` e `/reopen`**: mistura edição de conteúdo com transição de estado e foge da convenção das demais rotas do backend.
- **Ordenação por `created_at DESC`**: mantém posição fixa após edições, mas oculta notas reabertas ou atualizadas recentemente.