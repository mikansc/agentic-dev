# Data Model: Handoff entre colunas do Kanban

Migração Alembic: `backend/alembic/versions/0014_card_handoffs.py`, sobre a `0013` da 026 (ver [research.md R14](research.md#r14--migração)). Decisão registrada no [ADR-0017](adr-0017-kanban-column-handoff.md).

## `card_handoffs` (nova)

Uma versão imutável do handoff que uma coluna deixou para um card.

| Coluna | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | `UUIDPrimaryKey` |
| `project_id` | UUID FK `projects.id` `ON DELETE CASCADE` | indexado; filtra por projeto, como `agent_runs` |
| `card_id` | UUID FK `task_cards.id` `ON DELETE CASCADE` | |
| `board_id` | UUID FK `kanban_boards.id` `ON DELETE CASCADE` | quadro do card no momento da gravação |
| `column_key` | `String(COLUMN_KEY_MAX)` | chave imutável da coluna de origem |
| `version` | INTEGER | ≥ 1, sequencial por `(card_id, column_key)` |
| `content` | JSON (`JSONType`) | `{summary, decisions, pending, risks}` validado por `HandoffContent` |
| `origin` | `str_enum(HandoffOrigin)` | `agent` \| `human` |
| `agent_run_id` | UUID FK `agent_runs.id` `ON DELETE SET NULL` NULL | preenchido quando `origin = agent` |
| `edited_by` | UUID FK `users.id` `ON DELETE SET NULL` NULL | preenchido quando `origin = human` |
| `created_at`, `updated_at` | TIMESTAMPTZ | `Timestamps`; `updated_at` nunca muda, porque as versões são imutáveis |

Constraints e índices:

- `UniqueConstraint(card_id, column_key, version, name="uq_card_handoffs_card_column_version")`
- Sem `CHECK` entre `origin` e `agent_run_id`: o `ON DELETE SET NULL` poderia violá-lo. O serviço garante que uma versão de agente nasce com `agent_run_id`.
- `Index("ix_card_handoffs_card_created", card_id, created_at)`, usado na consulta de consumo (R5).

### `HandoffContent` (Pydantic, `app/schemas/handoff.py`)

```python
class HandoffContent(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    summary: str = Field(min_length=1)
    decisions: list[NonEmptyStr]
    pending: list[NonEmptyStr]
    risks: list[NonEmptyStr]
```

As quatro chaves são obrigatórias. As listas podem vir vazias, mas não podem conter strings vazias.

### `HandoffOrigin` (enum, `app/models/enums.py`)

`AGENT = "agent"`, `HUMAN = "human"`.

## `board_columns` (alterada)

| Coluna | Tipo | Regras |
|---|---|---|
| `handoff_produces` | BOOLEAN NOT NULL `server_default false` | exige ≥ 1 passo no pipeline da coluna; proibido em `role = initial` |
| `handoff_consumes` | BOOLEAN NOT NULL `server_default false` | proibido em `role = initial` |

A migração não liga nada em quadros existentes. `_new_columns` (quadro novo) cria tudo desligado.

## `agent_runs` (alterada)

| Coluna | Tipo | Regras |
|---|---|---|
| `produced_handoff` | JSON NULL | handoff validado que o último passo de uma coluna produtora trouxe em `AGENT_RUN_FINISHED`; vira versão só se o job terminar `success` |
| `consumed_handoff_id` | UUID NULL, sem FK | só no run do passo 0 de um job que recebeu handoff. Sem FK porque `card_handoffs.agent_run_id` já aponta para `agent_runs` (evita o ciclo de FKs), e os dois só somem junto com o card |

`RunWarning.code` ganha `handoff_truncated`. O detalhe tem o formato "Handoff da coluna X truncado de N para M caracteres".

## Regras de estado

```
JOB_DISPATCH (coluna consome)
  └─ R5 encontra versão? ── não ─▶ card FAILED, last_error "Handoff indisponível…", nenhum job
                         └─ sim ─▶ job enviado com handoff; run[0].consumed_handoff_id = versão

AGENT_RUN_FINISHED (último passo, coluna produz)
  ├─ runner: bloco inválido ─▶ run FAILED ("Invalid handoff: …") ─▶ JOB_FINISHED failed ─▶ card FAILED
  └─ runner: válido ─▶ backend revalida
       ├─ inválido ─▶ run FAILED; JOB_FINISHED success é tratado como falha (card FAILED)
       └─ válido ─▶ run.produced_handoff = content

JOB_FINISHED success ─▶ cria card_handoffs(version+1, origin=agent, agent_run_id) ─▶ CARD_HANDOFF ─▶ auto-avanço
JOB_FINISHED failed | cancelled ─▶ nada é gravado nem apagado
POST /cards/{id}/handoffs (card não RUNNING) ─▶ cria versão origin=human ─▶ CARD_HANDOFF
```

## Mapa de validação → erro

| Situação | HTTP | `code` (errors.py) |
|---|---|---|
| Flag de handoff na coluna inicial | 422 | `columns_invalid` (`msg: column_handoff_initial`) |
| `handoff_produces` em coluna sem agentes (colunas ou pipeline) | 422 | `columns_invalid` ou `validation_error` (`msg: column_handoff_requires_agents`) |
| `POST handoffs` com card em execução | 409 | `card_running` |
| `POST handoffs` para coluna inativa ou sem `handoff_produces` | 422 | `handoff_column_not_producer` |
| `POST handoffs` com conteúdo inválido | 422 | validação Pydantic padrão |
| `GET handoffs?column_key=&version=` inexistente | 404 | `handoff_not_found` |
