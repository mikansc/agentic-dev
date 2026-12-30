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
  (ou `str | None`) com `min_length>=1` sem `strip_whitespace` nem `@field_validator` que rejeite `"   "` (o gate valida o comportamento, não só a
  existência do validador). A `ALLOWLIST` do gate (formato `modulo.Model.campo`, ex.: `epic.EpicCreate.title`) começa
  vazia; qualquer entrada exige justificativa no próprio arquivo e entrada obsoleta falha o gate.
- Ao corrigir um campo, cubra o 422 para `"   "` e `"\n\t "` em `backend/tests/test_blank_required_strings.py`.

# Schemas de resposta (`backend/app/schemas/`)

- Response model NÃO pode usar modelo ligado a `contracts/context-limits.json` (`ContextManifest`, `ContextRead`,
  `ContextProduce`, `ContextExtra`, ou qualquer módulo que importe `app.core.context_limits`): ler JSON persistido
  o revalidaria com os limites de hoje e um registro antigo viraria 500. Tipar como `dict[str, Any] | None`
  (ex.: `AgentRead.context_manifest`); a validação com limites fica na escrita.
- **(gate)** `backend/tests/test_schema_conventions.py` percorre os response models das rotas reais
  (`app.main.app`) e falha para campo que alcance um desses modelos. A `RESPONSE_ALLOWLIST` (`modulo.Model.campo`
  -> justificativa) começa vazia; entrada sem justificativa ou obsoleta falha o gate.
