# Data Model: Arquivamento e Exclusão de Entregas

**Feature**: [spec.md](spec.md) | **Migração**: `backend/alembic/versions/0003_delivery_archive.py` (down_revision `0002`)

## Mudanças

### `deliveries` (alterada)

| Campo | Tipo | Regra |
|---|---|---|
| `archived_at` | `timestamptz NULL`, indexado | `NULL` = ativa. Preenchido no arquivamento e limpo no desarquivamento. |
| `archived_by` | `varchar(200) NULL` | Nome do usuário atual (R5). Preenchido junto com `archived_at`. |
| `archive_reason` | `text NULL` | 1 a 1.000 caracteres depois de `strip()`. Preenchido junto com `archived_at`. |

**Invariante**: os três campos são todos nulos ou todos preenchidos. Há um `CheckConstraint` (`archive_fields_together`) que garante isso.

`phase` **não** muda ao arquivar (R2).

Relacionamento novo: `archive_events: list[DeliveryArchiveEvent]`, com `cascade="all, delete-orphan"` e ordenado por `created_at`.

### `delivery_archive_events` (nova)

| Campo | Tipo | Regra |
|---|---|---|
| `id` | `uuid` PK | `UUIDPrimaryKey` |
| `delivery_id` | `uuid` FK → `deliveries.id` `ON DELETE CASCADE`, indexado | |
| `action` | enum `DeliveryArchiveAction`: `archive`, `unarchive` | |
| `reason` | `text NULL` | Obrigatório quando `action = archive`; nulo em `unarchive` |
| `actor` | `varchar(200)` | Nome do usuário atual |
| `phase` | enum `DeliveryPhase` | Fase da entrega no momento |
| `created_at` | `timestamptz` | `utcnow()` |

Só aceita inserções: nada atualiza ou apaga eventos, a não ser o cascade da exclusão da entrega.

### `delivery_deletions` (nova)

| Campo | Tipo | Regra |
|---|---|---|
| `id` | `uuid` PK | |
| `delivery_id` | `uuid`, **sem FK** | Identificador da entrega removida |
| `project_id` | `uuid` FK → `projects.id` `ON DELETE CASCADE`, indexado | O rastro some se o projeto inteiro for apagado |
| `title` | `varchar(300)` | Título no momento da exclusão |
| `deleted_by` | `varchar(200)` | |
| `deleted_at` | `timestamptz` | `utcnow()` |

Não há endpoint de leitura nesta versão: o registro serve para auditoria direta no banco (FR-022).

### Enums (`app/models/enums.py`)

- `DeliveryArchiveAction(StrEnum)`: `ARCHIVE = "archive"`, `UNARCHIVE = "unarchive"`.

### Configuração (`app/core/config.py`) — não persistida

| Setting | Env | Padrão | Uso |
|---|---|---|---|
| `admin_users: list[str]` | `AGENTIC_ADMIN_USERS` (JSON) | `[]` | Quem é administrador (FR-023a, FR-024) |
| `local_username: str` | `AGENTIC_LOCAL_USERNAME` | `"local"` | Usuário atual quando a basic auth está desligada (FR-023) |

## Transições de estado da entrega

```text
            arquivar (qualquer usuário; motivo; sem trabalho ativo)
  ATIVA ───────────────────────────────────────────────▶ ARQUIVADA
    ▲                                                        │
    └──────────── desarquivar (permissão delivery.unarchive) ┘

  ATIVA ou ARQUIVADA ── excluir (permissão delivery.delete; sem trabalho ativo) ──▶ (removida + DeliveryDeletion)
```

| De | Ação | Pré-condições | Efeito |
|---|---|---|---|
| Ativa | arquivar | `has_active_work = false` (R4); motivo válido | preenche `archived_*` e cria um evento `archive` |
| Arquivada | arquivar | — | 409 `delivery_archived` |
| Arquivada | desarquivar | permissão `delivery.unarchive` | limpa `archived_*` e cria um evento `unarchive` |
| Ativa | desarquivar | — | 409 `conflict` ("Delivery is not archived") |
| Qualquer | excluir | permissão `delivery.delete`; `has_active_work = false` | cria `DeliveryDeletion` e apaga a entrega com todos os dependentes (R7) |
| Arquivada | qualquer outra mutação | — | 409 `delivery_archived` (R3) |

## Consultas afetadas

- `GET /projects/{pid}/deliveries`: passa a filtrar `archived_at IS NULL`.
- `GET /projects/{pid}/board`: faz join com `deliveries` e filtra `archived_at IS NULL` (FR-007).
- `on_runner_online`: só considera cards `queued` de entregas ativas.

## Modelo de leitura (não persistido): `DeliveryReport`

Ver o formato completo em [contracts/rest-api.md](contracts/rest-api.md#get-report). Regras de cálculo em [research.md](research.md) R8.
