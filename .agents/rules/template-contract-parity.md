---
trigger: always_on
description: Paridade entre o parser JSON do editor de templates e os schemas Pydantic do backend, travada por fixture compartilhado.
---

# Contrato JSON de templates

`parseTemplateJson` e `parseParameterJson` em `frontend/src/components/templates/templateDraft.ts` espelham os
schemas Pydantic `RepoTemplateCreate`, `TemplateDefinition` e `TemplateParameterSpec` (e `TemplateProjectDefaults`)
em `backend/app/schemas/repo_template.py`. O backend é a fonte de verdade das regras de validação.

## Gate de contrato
- `contracts/repo-template-cases.json` é o fixture único de casos de aceitação, no formato
  `{ "id": "...", "payload": { ... }, "valid": true | false }`.
- `backend/tests/test_repo_template_contract.py` valida cada `payload` com `RepoTemplateCreate.model_validate`
  e `frontend/src/components/templates/templateDraft.contract.test.ts` passa o mesmo `payload` por
  `parseTemplateJson`; ambos comparam o resultado com `valid`.
- Não duplique payloads nos testes: adicione casos ao fixture.
- `contracts/**` está nos filtros de paths de backend e frontend em `.github/workflows/tests.yml`, então
  alterações no fixture rodam as duas suítes no CI.

## Quando atualizar
- Qualquer alteração nas regras de `RepoTemplateCreate`, `TemplateDefinition`, `TemplateParameterSpec`,
  `TemplateProjectDefaults` ou nos validadores usados por eles exige revisar o fixture e o parser do frontend.
- Qualquer alteração em `parseTemplateJson`/`parseParameterJson` exige rodar as duas suítes de contrato:
  `uv run pytest tests/test_repo_template_contract.py` em `backend/` e
  `npm test -- src/components/templates/templateDraft.contract.test.ts` em `frontend/`.
- Regra nova no backend deve entrar no fixture com pelo menos um caso válido e um inválido.
- Campos gerenciados pelo servidor na raiz (`id`, `is_builtin`, `created_at`, `updated_at`) continuam fora do
  fixture: o frontend os aceita e descarta de propósito, enquanto o backend tem `extra="forbid"`.
