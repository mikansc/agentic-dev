# Data Model: Cards Avulsos no Kanban

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## TaskCard (`task_cards`) — alterado

| Campo | Antes | Depois | Notas |
|---|---|---|---|
| `delivery_id` | `UUID NOT NULL` FK `deliveries.id` `ON DELETE CASCADE` | `UUID NULL`, mesma FK e mesmo cascade | `NULL` = card avulso (R1) |
| demais campos | — | sem mudança | `title` (1–300), `description`, `column`, `position`, `status`, `branch_name`, … |

ORM: `delivery_id: Mapped[uuid.UUID | None]`, `delivery: Mapped["Delivery | None"]`. `Delivery.cards` continua com `cascade="all, delete-orphan"`. Desvincular um card **não** pode removê-lo como órfão; por isso o desvínculo é feito atribuindo `delivery_id = None` **sem** carregar a coleção `Delivery.cards` (ver tasks/contrato).

**Migração `0008_standalone_cards`** (revises `0007`):
- `upgrade`: `batch_alter_table("task_cards")` → `alter_column("delivery_id", nullable=True)`.
- `downgrade`: apaga `agent_runs`/`agent_run_logs`/`task_cards` com `delivery_id IS NULL`, depois `nullable=False`. Perde dados de cards avulsos (documentado na docstring).

### Regras de validação

| Regra | Onde | Erro |
|---|---|---|
| `title` com 1–300 caracteres, não vazio após `strip` | schemas `TaskCardCreate`/`TaskCardUpdate` | `422 validation_error` |
| Entrega informada existe e é do mesmo projeto | `services.cards.resolve_delivery` | `404 not_found` "Delivery not found" |
| Entrega informada está ativa | idem | `409 delivery_archived` |
| Card vinculado só é mutado se a Entrega está ativa (move/retry/cancel/archive/update/delete) | `ensure_card_active` | `409 delivery_archived` |
| Editar/(des)vincular/excluir só com card editável | `ensure_editable` | `409 card_not_editable` |
| `PATCH` precisa de ao menos um campo | `TaskCardUpdate` | `422 validation_error` |

**Card editável** (FR-005): `is_archived = false` **e** `column = backlog` **e** `status ∉ {running, queued}`.

Observação: hoje `title` aceita só espaços (`min_length=1`). O `strip` não vazio passa a valer para criação **e** edição, inclusive pela rota de Entrega (melhoria compatível: nenhum fluxo legítimo envia título só com espaços).

### Posição

`position` de um card novo ou movido = `max(position) + 1` entre os cards **não arquivados do projeto** na coluna de destino (R2). Trocar o vínculo não altera `column` nem `position`.

### Ciclo de vida (inalterado, agora para avulsos também)

```text
criado ──► backlog ──(move)──► todo ──► doing ──► review ──► staging ──► production ──► arquivado
   │          │  ▲
   │          │  └── editar / (des)vincular  (só aqui, idle|success|failed|cancelled|runner_disconnected|ready_for_review)
   │          └───── excluir (definitivo)
   └── origem: Board / API / MCP (delivery_id opcional)  ou  Lista de Tarefas (delivery_id = Entrega)
```

## Delivery (`deliveries`) — inalterado

- Arquivar: cards vinculados no momento somem do Board (filtro `Delivery.archived_at IS NULL`); avulsos não são afetados.
- Excluir: apaga os cards vinculados no momento (cascade + delete explícito de `agent_runs`); avulsos não são afetados.
- Relatório/histórico: cards com `delivery_id = <entrega>` no momento da consulta.

## AgentRun (`agent_runs`) / AgentRunLog (`agent_run_logs`) — inalterados

- `AgentRun` de card tem `card_id` e `delivery_id = NULL` (já é assim; restrição `card_xor_delivery`), então não há impacto.
- Excluir card: `DELETE agent_runs WHERE card_id = :id` explícito + cascade ORM de `AgentRunLog` (R6).

## Mensagens (WebSocket) — alteradas

| Mensagem | Direção | Mudança |
|---|---|---|
| `JOB_DISPATCH` | cloud → runner | `delivery_id: UUID \| null` (era obrigatório) |
| `CARD_UPDATED` | cloud → browser | sem mudança de forma; `card.delivery_id` pode ser `null` |
| `CARD_DELETED` | cloud → browser | **novo**: `{card_id, delivery_id \| null}` |

## Tipos do frontend (`types/api.ts`)

- `TaskCard.delivery_id: string | null`.
- `ServerEvent` ganha `{ type: 'CARD_DELETED'; card_id: string; delivery_id: string | null }`.
- `CardInput = { title: string; description: string; delivery_id: string | null }` (form de criação/edição).
