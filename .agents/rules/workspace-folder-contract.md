---
trigger: always_on
description: Paridade entre a regra de pasta de workspace do backend e do runner, travada por fixture compartilhado.
---

# Contrato de pasta de workspace

O backend decide a pasta de cada repositório no workspace de planejamento e o runner a valida antes de montar o
worktree. As duas pontas precisam concordar:

- Backend: `_safe_folder`, `_FOLDER_MAX_LENGTH` e `workspace_folders` em `backend/app/services/project_repositories.py`.
- Runner: `safe_folder`, `FOLDER_MAX_LENGTH`, `FOLDER_PATTERN` e `valid_folder` em
  `runner/agentic_runner/discover_worktree.py`, e o fallback legado de `discover_repositories` em
  `runner/agentic_runner/executor.py`.

## Gate de contrato
- `contracts/workspace-folder-cases.json` é o fixture único: `max_length`, `pattern`, `reserved`,
  `sanitize_cases`, `validity_cases`, `workspace_folders_cases` (lido só pelo backend) e `legacy_fallback_cases`
  (lido só pelo runner).
- `backend/tests/test_workspace_folder_contract.py` e `runner/tests/test_workspace_folder_contract.py` rodam o
  mesmo fixture contra o código de cada lado.
- Não copie o pattern nem os casos para outros testes: adicione ao fixture. O backend trava a cópia do pattern em
  `backend/tests/`.
- Em divergência, corrija o código, ou o fixture se o `expected` estiver errado. Nunca ajuste só um lado.
- `contracts/workspace-folder-cases.json` está nos filtros de paths de backend e runner em
  `.github/workflows/tests.yml`.

## Quando atualizar
- Qualquer alteração nas funções e constantes acima exige revisar o fixture e rodar as duas suítes:
  `uv run pytest tests/test_workspace_folder_contract.py` em `backend/` e em `runner/`.
- Regra nova de pasta entra no fixture com pelo menos um caso válido e um inválido.
- Um fixture novo em `contracts/` lido pelo runner precisa entrar no filtro `runner:` do CI.
