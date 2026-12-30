---
trigger: always_on
description: Paridade entre o classificador de fallback, a redação de segredos e o sumário do runner e do backend, travada por fixtures compartilhadas.
---

# Contrato do classificador de fallback

`runner/agentic_runner/fallback.py` (com `redact_secret_like` em `runner/agentic_runner/verdict.py`) é a fonte de
verdade; `backend/app/services/fallback_errors.py` o espelha. Qualquer alteração em um lado exige atualizar o
outro e a fixture.

## Gate de contrato
- `contracts/fallback-cases.json`: casos de `classify_failure_text` (`error_text`... → `expected`), lidos pelos
  `test_shared_fallback_cases` das duas suítes.
- `contracts/fallback-mirror-cases.json`: casos `redact` (`redact_text`), `strip_untrusted`
  (`strip_untrusted_agent_output` + `expected_classification` via `classify_failure` no runner e
  `classify_pre_v17_failure` no backend) e `summary` (`_sanitize_summary`).
- Os dois lados leem as fixtures em `runner/tests/test_fallback_contract_coverage.py` e
  `backend/tests/test_fallback_contract_coverage.py`; ambos exigem pelo menos um caso de cada `kind`.
- Não duplique casos nos testes locais: adicione-os à fixture. Escreva o `expected` à mão ou por fórmula
  (comprimento/sufixo), nunca copiado da saída da implementação.

## Sem literais de credencial
- Valores com formato de credencial entram como `{{NOME}}`, definidos em `placeholders` como listas de partes
  concatenadas pelo loader. Nenhum literal de token, JWT ou URL com credencial pode existir no repositório
  (scanners como o GitGuardian os sinalizam).
- `runner/tests/test_no_literal_credential_fixtures.py` varre `contracts/fallback*.json`.

## Quando atualizar
- Alterou regex de `_SECRET_LIKE`, `_AUTH_HEADER_RE`, `_QUERY_SECRET_RE` ou `_URL_CRED_RE`: adicione casos `redact`.
- Alterou `strip_untrusted_agent_output` ou seus padrões: adicione casos `strip_untrusted`.
- Alterou `_sanitize_summary`, rótulos ou `MAX_SUMMARY_CHARS`: adicione casos `summary`.
- Rode `uv run pytest tests/test_fallback_contract_coverage.py` em `runner/` e em `backend/`.
- Divergência real entre os lados: marque `xfail(strict=True)` no lado divergente e abra follow-up; não relaxe o `expected`.

## Regex sobre saída não confiável
- Todo `re.Pattern` de `runner/agentic_runner/fallback.py`, `runner/agentic_runner/verdict.py` e
  `backend/app/services/fallback_errors.py` roda sobre saída de agente/CLI e precisa ser linear (sem ReDoS).
- Gate: `runner/tests/test_fallback_regex_pumping.py` e `backend/tests/test_fallback_regex_pumping.py` coletam os
  padrões dinamicamente (qualquer coleção de nível de módulo) e bombeiam entradas de 5 mil e 20 mil caracteres;
  exigem `t(4n)/t(n) < 8` e no máximo 100 ms. Padrão novo é coberto sem editar o teste.
- Evite quantificadores sobrepostos: `\s*[:=]?\s*` (use `(?:\s*[:=])?\s*`), `\s*[-\s]?\s*`, grupos
  `([^/\s:@]+:[^/\s@]+)` sem limite. Prefira classes disjuntas e limites `{0,N}`.
- Se o gate falhar, corrija a regex nos dois lados no mesmo commit e adicione um caso à fixture; não suba o limite.
- Rode `uv run pytest tests/test_fallback_regex_pumping.py` em `runner/` e em `backend/`.
