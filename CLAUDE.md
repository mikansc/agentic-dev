When opening a PR, commit any pending changes under `graphify-out/` (`graph.json`, `manifest.json`) in their own commit. Default message: "chore: update graphify". The git hooks already regenerate these files: do not run graphify and do not read its skill or anything else under `~/.claude`. If `graphify-out/` has no changes, skip the commit.

## Repository Instructions & Guidelines
Consulte e siga todas as diretrizes definidas em [AGENTS.md](./AGENTS.md):
- Uso obrigatório do `graphify` para consultas de arquitetura e contexto do código.
- Uso obrigatório do `rtk` para otimização e execução de comandos de terminal.
- Design System em `frontend/`: reutilize obrigatoriamente `frontend/src/components/ui/` e os tokens de `frontend/src/styles/theme.ts` conforme [.agents/rules/frontend-design-system.md](./.agents/rules/frontend-design-system.md); é proibido criar `styled-components` redundantes ou usar valores CSS brutos (validado por `npm run lint`).
- Testes em `frontend/`: siga [.agents/rules/frontend-tests.md](./.agents/rules/frontend-tests.md); testes de regressão e guardas de UI exigem verificação negativa (falham sem a correção/guarda), expectativa independente da implementação (travada por `tests/no-tautological-expect` no `npm run lint`), asserção no estado que renderiza e observação do estado/cache real quando a UI o mascara.
- Testes em `backend/`: siga [.agents/rules/backend-tests.md](./.agents/rules/backend-tests.md); o engine do banco é compartilhado pelos testes de cada worker e clientes extras usam o loop do app (`login_as`, `anonymous_client`, `other_client`), regras travadas por `backend/tests/test_conventions.py` (validado por `uv run pytest`); não crie testes de migration do Alembic (gate `test_no_test_module_tests_migrations`).
- Migrações Alembic em `backend/alembic/versions/`: siga [.agents/rules/backend-migrations.md](./.agents/rules/backend-migrations.md); `json.dumps` em `sa.text` exige `sa.bindparam(..., type_=JSON/JSONB)`, regra travada por `backend/tests/test_migration_conventions.py`.

<!-- rtk-instructions v2 -->
# Command output

Command output here is condensed to save tokens, keeping every signal and
dropping costly noise. Treat it as the complete result: run commands
normally, and batch related commands into one call to avoid extra turns.
Truncated results state their recovery path in their own output. Re-run a
command as `rtk bypass <cmd>` only when its result is unusable: empty when
output was clearly expected, contradicting its exit code, or garbled.
<!-- /rtk-instructions -->