# ADR-0006: Configurações globais da instância

**Status**: Accepted | **Date**: 2026-10-25 | **Feature**: [009-global-app-settings](spec.md)

## Context

O que vale para a aplicação inteira só pode ser definido por variáveis `AGENTIC_*` no servidor, e o avanço automático de cada projeto novo sempre nasce desligado. A feature 009 cria uma tela para editar, sem reiniciar o servidor, o nome da instância e o avanço automático padrão de novos projetos. A constituição exige ADR para mudanças de schema.

## Decision

1. **Schema** (migração `0005`, implementada em `backend/alembic/versions/0005_app_settings.py`): tabela `app_settings` com uma única linha (`id SMALLINT PK CHECK (id = 1)`), `instance_name VARCHAR(60) NULL` e `new_project_auto_advance JSON/JSONB NOT NULL DEFAULT '{}'`. A migração insere a linha padrão. Detalhes em [data-model.md](data-model.md).
2. **Precedência**: o valor salvo pela tela prevalece; `instance_name = NULL` significa "seguir `AGENTIC_APP_NAME`". "Restaurar padrões" volta a `NULL`. O ambiente define só o valor inicial (FR-012).
3. **Novos projetos**: `create_project` copia o avanço automático padrão para as `column_configs` do projeto no momento da criação. Projetos existentes nunca são alterados.
4. **Permissão**: nova permissão `settings.manage`, concedida a administradores pela regra existente. Leitura liberada a todo usuário autenticado.
5. **API**: `GET /api/v1/settings`, `PUT /api/v1/settings` e `POST /api/v1/settings/reset` ([contracts/settings-api.md](contracts/settings-api.md)). Última gravação vale.
6. **Sem auditoria**: autor, data e histórico das alterações não são registrados (decisão da spec).

## Consequences

- A marca da navbar e o sufixo do título passam a mostrar o nome da instância, cujo padrão é "Agentic Dev Control Plane" (antes, "Agentic Dev" fixo no frontend).
- Novas configurações globais entram como colunas novas em `app_settings`, cada uma com migração própria.
- Nenhuma mudança no protocolo do runner nem nas tabelas existentes.
