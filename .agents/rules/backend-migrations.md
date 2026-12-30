---
trigger: always_on
description: Convenções das migrações Alembic (backend/alembic/versions): bind de JSON/JSONB e cadeia linear de revisões (revision única, 1 head, 1 raiz).
---

# Migrações Alembic (`backend/alembic/versions/`)

- **(gate)** Não faça bind de `json.dumps(...)` em `sa.text(...)` sem tipar o parâmetro: no PostgreSQL o valor chega
  como texto e falha contra coluna JSONB (issue #450), enquanto o SQLite (CI) esconde o erro. Use
  `sa.text(...).bindparams(sa.bindparam("nome", type_=JSON_TYPE))` com `JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")`
  e passe o objeto Python, sem `json.dumps` (exemplo: `0052_tech_decision_repositories.py`, `0016_epics.py`).
- Exceção (coluna `TEXT`, por exemplo): comente a linha do `json.dumps` ou do `execute` com
  `# json-dumps-text-column: <motivo>`; motivo vazio não vale.
- O gate é `backend/tests/test_revision_conventions.py` (heurística AST por função; parâmetros montados fora da
  função não são vistos). Valide com `uv run pytest tests/test_revision_conventions.py`.
- **(gate)** A cadeia de revisões é linear: `revision` literal, única e igual ao prefixo do arquivo (`0068_x.py` →
  `"0068"`); `down_revision` literal (`None`, string ou tupla em merge) apontando para revisão existente; exatamente
  1 raiz e 1 head, todas alcançáveis do head. Duas branches que pegam o mesmo número (colisão do PR #629, issue #632)
  falham em `test_migrations_form_a_single_linear_chain`: renumere a sua revisão após rebase em cima da `main`.
