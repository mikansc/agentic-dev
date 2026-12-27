---
trigger: always_on
description: Schemas Pydantic de entrada (backend/app/schemas) não podem aceitar texto obrigatório em branco.
---

# Schemas de entrada (`backend/app/schemas/`)

- Campo `str` obrigatório de entrada NÃO pode usar só `Field(min_length=1)`: `"   "` passa (o tamanho é checado
  antes de qualquer strip) e vira dado inválido persistido.
- Use `Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=N)]` (ex.: `NonEmptyStr` em
  `handoff.py`) ou um `@field_validator` que rejeite valor em branco (ex.: `_clean_title` em `task_card.py`,
  `validate_default_branch` em `project.py`). Campos opcionais devem deixar `None` passar.
- **(gate)** `backend/tests/test_schema_conventions.py` varre os schemas de entrada e falha para todo campo `str`
  (ou `str | None`) com `min_length>=1` sem `strip_whitespace` nem `@field_validator`. A `ALLOWLIST` do gate começa
  vazia; qualquer entrada exige justificativa no próprio arquivo.
- Ao corrigir um campo, cubra o 422 para `"   "` e `"\n\t "` em `backend/tests/test_blank_required_strings.py`.
