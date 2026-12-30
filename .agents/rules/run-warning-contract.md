---
trigger: always_on
description: Todo código de RunWarning emitido pelo runner ou pela plataforma deve estar em contracts/run-warning-codes.json, no Literal do backend e em WARNING_TEXT (pt-BR) no frontend.
---

# Contrato dos códigos de RunWarning

`contracts/run-warning-codes.json` é a lista única dos códigos de `RunWarning` aceitos pelo produto. Três
lados são travados contra ela:

- **Runner** (emissor): `runner/tests/test_run_warning_contract.py` varre o código de `runner/agentic_runner/`
  com `ast` (dicts com a chave `"code"` e o código passado a `_handoff_warning`, resolvendo constantes de
  módulo) e exige que todo código emitido esteja no fixture.
- **Backend**: `backend/tests/test_run_warning_contract.py` exige que o `Literal` de `RunWarning.code` em
  `backend/app/schemas/agents.py` seja igual ao fixture e que os emissores da plataforma (`orchestrator.py`,
  `handoffs.py`, `epic_execution.py`) emitam só códigos do fixture. O `| str` do campo continua, para
  avisos históricos.
- **Frontend**: `frontend/src/components/runs/AgentRunList.contract.test.ts` exige que
  `Object.keys(WARNING_TEXT)` seja igual ao fixture; `RunWarningCode` em `frontend/src/types/api.ts` e
  `WARNING_TEXT` em `AgentRunList.tsx` listam os mesmos códigos. Use `warningText(code)`, nunca
  `WARNING_TEXT[code]` com string solta.

## Quando atualizar
- Novo código de aviso: adicione-o ao fixture, ao `Literal` do backend, a `RunWarningCode`, e escreva o
  texto pt-BR em `WARNING_TEXT`; depois rode as três suítes:
  `uv run pytest tests/test_run_warning_contract.py` em `runner/` e em `backend/`, e
  `npm test -- src/components/runs/AgentRunList.contract.test.ts` em `frontend/`.
- O scan só enxerga códigos literais ou constantes de módulo; um código montado dinamicamente não é
  detectado, então use sempre uma constante ou literal.
- O fixture está nos filtros de paths do runner, backend e frontend em `.github/workflows/tests.yml`; um
  fixture novo lido pelo runner precisa entrar no filtro `runner`.
