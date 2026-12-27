---
trigger: always_on
description: Convenções das migrações Alembic (backend/alembic/versions) para colunas JSON/JSONB.
---

# Migrações Alembic (`backend/alembic/versions/`)

- **(gate)** Não faça bind de `json.dumps(...)` em `sa.text(...)` sem tipar o parâmetro: no PostgreSQL o valor chega
  como texto e falha contra coluna JSONB (issue #450), enquanto o SQLite (CI) esconde o erro. Use
  `sa.text(...).bindparams(sa.bindparam("nome", type_=JSON_TYPE))` com `JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")`
  e passe o objeto Python, sem `json.dumps` (exemplo: `0052_tech_decision_repositories.py`, `0016_epics.py`).
- Exceção (coluna `TEXT`, por exemplo): comente a linha do `json.dumps` ou do `execute` com
  `# json-dumps-text-column: <motivo>`; motivo vazio não vale.
- O gate é `backend/tests/test_migration_conventions.py` (heurística AST por função; parâmetros montados fora da
  função não são vistos). Valide com `uv run pytest tests/test_migration_conventions.py`.
