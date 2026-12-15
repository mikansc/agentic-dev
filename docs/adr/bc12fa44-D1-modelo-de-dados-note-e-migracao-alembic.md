# ADR: Modelo de dados Note e migração 0039_notes

## Contexto

O PRD exige um bloco de notas pessoal por usuário com modelo minimalista — texto livre, vínculo opcional com projeto, ciclo de vida restrito a `active` e `archived` (sem exclusão definitiva, título, tags ou lembretes) e timestamps de criação, atualização e arquivamento. O projeto usa SQLAlchemy 2.x com `UUIDPrimaryKey`, `Timestamps`, `str_enum` e migrações Alembic compatíveis com SQLite e PostgreSQL (última revisão: `0038`).

## Decisão

Criar o enum `NoteStatus(StrEnum)` (`ACTIVE = "active"`, `ARCHIVED = "archived"`) em `backend/app/models/enums.py`, o modelo `Note(UUIDPrimaryKey, Timestamps, Base)` mapeado para a tabela `notes` em `backend/app/models/note.py` e a migração `backend/alembic/versions/0039_notes.py` (`down_revision = "0038"`):

- `id`: UUID PK (`UUIDPrimaryKey`)
- `user_id`: `ForeignKey("users.id")`, `nullable=False`
- `project_id`: `ForeignKey("projects.id", ondelete="SET NULL")`, `nullable=True`
- `text`: `Text`, `nullable=False`
- `status`: `str_enum(NoteStatus)`, `default=NoteStatus.ACTIVE`, `server_default="active"`
- `created_at`, `updated_at`: `DateTime(timezone=True)` via `Timestamps`
- `archived_at`: `DateTime(timezone=True)`, `nullable=True`
- Índices: `ix_notes_user_status_updated (user_id, status, updated_at)` e `ix_notes_user_project_updated (user_id, project_id, updated_at)`.

## Consequências

- Consultas filtradas por usuário, status e projeto ordenadas por `updated_at` usam índice diretamente em SQLite e PostgreSQL.
- A invariante entre `status` e `archived_at` (`active` ⇒ `archived_at IS NULL`; `archived` ⇒ `archived_at IS NOT NULL`) é mantida centralmente em `backend/app/services/notes.py`.
- `downgrade()` remove índices e a tabela `notes` de forma limpa.

## Alternativas

- **Sem coluna `status` (apenas `archived_at IS NULL`)**: mais enxuto, porém menos expressivo para filtros REST/MCP e fora do padrão `StrEnum` adotado em `models/enums.py`.
- **`ON DELETE CASCADE` em `project_id`**: poderia destruir anotações pessoais se a exclusão de projetos for introduzida no futuro; `SET NULL` preserva a nota como global.